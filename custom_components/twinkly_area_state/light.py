"""Opt-in HTTP virtual lights for a verified local Twinkly group."""
import asyncio
import aiohttp
import time
import logging
import socket
from homeassistant.util import slugify

from homeassistant.components.light import LightEntity, ColorMode, LightEntityFeature
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo, format_mac
from .const import DOMAIN
from .controller_auth import authenticate_controller
from .discovery import observed_group_uid
from .parallel import ControllerBatch, communication_error
from .panes import DEFAULTS, pane_indices, pane_label, composite
from .window_chase import WINDOW_CHASE, HOUSE_CHASE, SLIDE_CHASE, CHASE_EFFECTS, chase_zones, house_zones, chase_frame, slide_geometry, slide_frame
from .realtime import packets, pixel_width, standalone_member, mapped_rainbow, spiral_geometry, spiral_frame, SPIRAL_EFFECTS, MOVING_SPIRALS, combined_bush_map

_LOGGER=logging.getLogger(__name__)
MODE="/xled/v1/led/mode"

class Group:
    class AuthenticationRejected(HomeAssistantError):
        """A direct controller response rejected the request's credentials."""

    class TopologyChanged(HomeAssistantError):
        """Verified hardware or grouping metadata differs from discovery."""

    def __init__(self,hass,members,lock,query,batch=None):
        self.hass=hass
        self.members=members
        self.lock=lock
        self.query=query
        self.maintenance=None
        self._batch=batch if batch is not None else ControllerBatch()
        self.session=async_get_clientsession(hass)
        self.tokens={}
        self._udp_sockets={}
        self._last_frame_start=None
        self.entities=[]
        self.task=None
        self.active=False
        self.hold_idle=False
        self.error=False
        self.previous=None
        self.movies={}
        self.native_effect=None
        self.last_movie=None
        self.native_brightness=255
        self._native_level_pct=None
        self.movie_paths={}
        self.chase_zones=[]
        self.house_zones=[]
        self.slide_zones=[]
        self.chase_started=0.0
        self.expiry={}
        self.effects={m["mac"]:"Solid" for m in members}
        self.geometry={}
        self.pane_maps={}
        self.pane_states={}
        self.pane_effects={}
        self.pane_patterns={}
        self.pane_geometry={}
        self.pane_overrides=set()
        self.combined_geometry={}
        self.combined_selected=set()
        self.patterns={m["mac"]:{} for m in members}
        self.master=next(m for m in members if m["role"] in ("master","none"))
        self.state={m["mac"]:(False,255,(255,255,255,0)) for m in members}

    def guard(self):
        self.guard_topology()
        if getattr(self, "ctx", {}).get("unloading"):
            raise HomeAssistantError("Twinkly is unloading; retry after reload")
        if getattr(self, "ctx", {}).get("recovery_reloading"):
            raise HomeAssistantError("Twinkly recovery in progress")
        if getattr(self, "maintenance", None) is not None:
            self.maintenance.guard()

    def guard_topology(self):
        if getattr(self,"_stream_topology_changed",None):
            raise self.TopologyChanged("Controller topology changed; rescan controllers")

    def guard_wire(self):
        self.guard_topology()
        if getattr(self, "maintenance", None) is not None:
            self.maintenance.guard_wire()

    @staticmethod
    def _transient_transport(error):
        # Authentication, device identity and malformed payloads are not
        # interchangeable with a transient transport failure.
        return any(part in str(error) for part in (
            "TimeoutError", "ClientConnectionError", "ClientConnectorError",
            "ClientOSError", "ServerDisconnectedError", "ConnectionResetError",
            "ClientPayloadError", "ServerTimeoutError", "SocketTimeoutError",
            "ConnectionTimeoutError", "Cannot connect", "Connection refused",
            "HTTP 502", "HTTP 503", "HTTP 504", "timed out",
        ))

    def record_controller_health(self, member, elapsed, ok, error=None):
        """Record transport observations, not unsupported endpoint probes or auth errors."""
        if not ok and not self._transient_transport(error):
            return
        if not hasattr(self, "_controller_health"):
            self._controller_health = {}
        record = self._controller_health.setdefault(member["mac"], {
            "successful_requests": 0, "transport_failures": 0,
            "consecutive_failures": 0, "last_success": None,
            "last_failure": None, "last_response_ms": None,
            "average_response_ms": None})
        stamp = time.time()
        if ok:
            latency = round(elapsed * 1000)
            previous = record["average_response_ms"]
            record.update(successful_requests=record["successful_requests"]+1,
                          consecutive_failures=0, last_success=stamp,
                          last_response_ms=latency,
                          average_response_ms=latency if previous is None else round(.8*previous+.2*latency))
        else:
            record.update(transport_failures=record["transport_failures"]+1,
                          consecutive_failures=record["consecutive_failures"]+1,
                          last_failure=stamp)

    def controller_health(self):
        """Return detached, bounded snapshots; no new network requests."""
        records = getattr(self, "_controller_health", {})
        return [{
            "name": m["name"], "mac": m["mac"],
            "status": ("unobserved" if m["mac"] not in records else
                       "degraded" if records[m["mac"]]["consecutive_failures"] else "responsive"),
            **records.get(m["mac"], {})
        } for m in self.members]

    async def call(self,m,path,**kw):
        method=kw.get("method","GET")
        attempts=(3 if getattr(self,"_prepare_resilience",False) else
                  2 if (getattr(self,"_scheduled_read_resilience",False) or getattr(self,"_flourish_resilience",False)) else 1) if method=="GET" else 1
        for attempt in range(1,attempts+1):
            self.guard_wire()
            started=time.monotonic()
            r=await self.query(self.session,m["ip"],path,**kw)
            self.record_controller_health(m,time.monotonic()-started,r["ok"],r.get("error"))
            if r["ok"]:
                if attempt>1:
                    _LOGGER.warning("%s: %s %s recovered on attempt %s/%s",
                                    m["name"],method,path,attempt,attempts)
                return r["data"]
            error=r.get("error")
            if communication_error(error) or self._transient_transport(error):
                self._batch.fallback()
            if error in ("HTTP 401", "HTTP 403", "Device code 1101"):
                # Invalidate only the credential actually rejected, never a
                # newer session. Cached brightness/catalogues may be stale.
                mac=m["mac"]
                token=kw.get("token")
                if token is not None and self.tokens.get(mac)==token:
                    self.tokens.pop(mac,None)
                    self.expiry.pop(mac,None)
                    self._native_level_pct=None
                    self._movie_catalogue_cache=None
                raise self.AuthenticationRejected(f"{m['name']}: {path}: {error}")
            if attempt<attempts and self._transient_transport(error):
                _LOGGER.warning("%s: %s %s attempt %s/%s failed after %.1fs: %s; retrying",
                                m["name"],method,path,attempt,attempts,
                                time.monotonic()-started,error)
                await asyncio.sleep(.5*attempt)
                continue
            raise HomeAssistantError(f"{m['name']}: {path}: {error}")

    async def _absolute_write(self,m,path,payload):
        """During Prepare or a flourish transition, reconcile a lost absolute write.

        Read back the state before repeating an idempotent mode/brightness
        command. Never repeat authentication or movie selection here.
        """
        async def write():
            return await self.call(m,path,method="POST",token=self.tokens[m["mac"]],payload=payload)

        if not (getattr(self,"_prepare_resilience",False) or getattr(self,"_flourish_resilience",False)):
            return await write()
        for attempt in range(2):
            try:
                return await write()
            except HomeAssistantError as exc:
                if not self._transient_transport(exc):
                    raise
                _LOGGER.warning("%s: %s write response uncertain: %s; verifying state",
                                m["name"],path,exc)
                await asyncio.sleep(.5)
                try:
                    state=await self.call(m,path,token=self.tokens[m["mac"]])
                except HomeAssistantError as verify_error:
                    raise HomeAssistantError(
                        f"{m['name']}: {path}: write uncertain; readback failed: {verify_error}") from exc
                if not isinstance(state,dict):
                    raise HomeAssistantError(f"{m['name']}: {path}: unrecognised write readback") from exc
                if path==MODE:
                    known=state.get("mode") in ("off","movie","playlist","color","effect","rt")
                    matched=state.get("mode")==payload["mode"]
                else:
                    known=(state.get("mode") in ("enabled","disabled") and
                           type(state.get("value")) is int and 0<=state["value"]<=100 and
                           state.get("type","A")=="A")
                    matched=(state.get("mode")==payload["mode"] and
                             state.get("value")==payload["value"])
                if known and matched:
                    _LOGGER.warning("%s: %s write recovered by verified readback",m["name"],path)
                    return state
                if not known or attempt==1:
                    raise HomeAssistantError(
                        f"{m['name']}: {path}: requested state not verified after write timeout") from exc
                _LOGGER.warning("%s: %s readback confirms different state; repeating absolute command once",
                                m["name"],path)

    async def login(self,m):
        mac=m["mac"]
        self.tokens.pop(mac,None)
        self.expiry.pop(mac,None)
        for attempt in range(3):
            try:
                token,expiry=await authenticate_controller(
                    lambda path,**kw:self.call(m,path,**kw),clock=time.monotonic)
                self.tokens[mac]=token
                self.expiry[mac]=expiry
                return
            except ValueError as exc:
                raise HomeAssistantError(str(exc)) from exc
            except HomeAssistantError as exc:
                if attempt==2 or not self._transient_transport(exc):
                    raise
                _LOGGER.warning("%s: authentication attempt %s failed; retrying",m["name"],attempt+1)
                await asyncio.sleep(.5*(attempt+1))

    async def ensure_login(self,m):
        if m["mac"] not in self.tokens or time.monotonic()>=self.expiry.get(m["mac"],0):
            await self.login(m)

    async def authenticated_read(self,m,path):
        """Retry a rejected read once with a fresh authentication session."""
        await self.ensure_login(m)
        try:
            return await self.call(m,path,token=self.tokens[m["mac"]])
        except self.AuthenticationRejected:
            await self.login(m)
            return await self.call(m,path,token=self.tokens[m["mac"]])

    async def authenticated_absolute_write(self,m,path,payload):
        """Retry only a definite rejection, not an uncertain write/readback."""
        await self.ensure_login(m)
        try:
            return await self._absolute_write(m,path,payload)
        except self.AuthenticationRejected:
            await self.login(m)
            return await self._absolute_write(m,path,payload)

    async def validate_member(self,m):
        g=await self.call(m,"/xled/v1/gestalt")
        try:
            identity=standalone_member(m,g,{"mode":"none"})
        except (ValueError,TypeError,AttributeError) as exc:
            raise HomeAssistantError("Invalid controller identity or pixel format") from exc
        if any(identity[key]!=m[key] for key in ("mac","led_count","width")):
            raise self.TopologyChanged(f"{m['name']}: controller identity or pixel format changed")
        d=await self.authenticated_read(m,"/xled/v1/application/group")
        group=d.get("group") if isinstance(d,dict) else None
        role=group.get("mode") if isinstance(group,dict) else None
        if role=="none":
            if m["role"]!="none":
                raise self.TopologyChanged(f"{m['name']}: controller left its group")
            return
        uid=observed_group_uid(group)
        if uid is None:
            raise HomeAssistantError("Invalid controller group response")
        offset=group.get("offset")
        if offset is None and role=="master":
            offset=0
        size=group.get("size")
        if (type(offset) is not int or offset<0 or type(size) is not int
                or size<=0 or offset+m["led_count"]>size):
            raise HomeAssistantError("Invalid controller group size or offset")
        if (uid!=m["uid"] or role!=m["role"]
                or size!=sum(x["led_count"] for x in self.members) or offset!=m["offset"]):
            raise self.TopologyChanged(f"{m['name']}: controller group changed")

    async def validate(self):
        self._validated_sessions = None
        # Inspect all completed observations: a timeout on one controller
        # must not mask a verified topology change on another.
        results=await self._batch.run(self.members,self.validate_member,return_exceptions=True)
        changed=next((result for result in results if isinstance(result,self.TopologyChanged)),None)
        if changed is not None:
            self.abandon_stream(str(changed),topology_changed=True)
        for result in results:
            if isinstance(result,asyncio.CancelledError):
                raise result
        if changed is not None:
            raise changed
        for result in results:
            if isinstance(result,BaseException):
                raise result

        # Reuse only the exact sessions that verified the live group. Never
        # persist these or infer ownership from the stored discovery cache.
        self._validated_sessions = self.tokens.copy()

    def _can_start_button_immediately(self):
        if (getattr(self, "_native_reconcile_required", False)
                or getattr(self, "_validated_sessions", None) != self.tokens):
            return False
        now = time.monotonic()
        return all(self.tokens.get(m["mac"]) and self.expiry.get(m["mac"], 0) > now
                   for m in self.members)

    async def batch_members(self, callback, members=None, *, stop_on_error=False):
        selected=self.members if members is None else members
        return await self._batch.run(selected,callback,stop_on_error=stop_on_error)

    async def all_members(self, callback):
        await self.batch_members(callback)

    def load_maps(self, data):
        archives=data.get("_area_manager",{})
        records=archives.get("groups",{})
        originals=archives.get("maps_3d",{})
        self.music = getattr(self, "ctx", {}).get("music_sync")
        self.music_points = {}
        slide_2d={}
        slide_3d={}
        for m in self.members:
            patterns={}
            record=records.get(m["uid"],{})
            saved=next((x for x in record.get("members",[]) if x.get("mac")==m["mac"] and x.get("led_count")==m["led_count"] and x.get("offset")==m["offset"] and x.get("size")==m["size"] and x.get("role")==m["role"]),None)
            if saved:
                slide_2d[m["mac"]]=saved["layout"]
                for name,axis,reverse in (("Static rainbow","y",False),("Static rainbow reversed","y",True),("Horizontal rainbow","x",False)):
                    try:
                        patterns[name]=mapped_rainbow(saved["layout"],m["led_count"],m["width"],axis,reverse)
                    except (ValueError,KeyError,TypeError) as exc:
                        _LOGGER.warning("%s: %s unavailable: %s",m["name"],name,exc)
            mac=m["mac"]
            self.geometry.pop(mac,None)
            original=originals.get(mac,{})
            if original.get("led_count")==m["led_count"]:
                slide_3d[mac]=original["layout"]
                try:
                    self.geometry[mac]=spiral_geometry(original["layout"],m["led_count"])
                    patterns.update({name:None for name in SPIRAL_EFFECTS})
                except (ValueError,KeyError,TypeError) as exc:
                    _LOGGER.warning("%s: spiral unavailable: %s",m["name"],exc)
            name=" ".join(m["name"].casefold().split())
            if name=="landing" and saved:
                from .countdown import countdown_patterns
                try:
                    patterns.update(countdown_patterns(saved["layout"],m["led_count"],m["width"]))
                except (ValueError,KeyError,TypeError) as exc:
                    _LOGGER.warning("Landing countdown unavailable: %s",exc)
            if name in DEFAULTS:
                config=data.get("_virtual_panes",{}).get(mac,{})
                try:
                    self.pane_maps[mac]=pane_indices(name,m["led_count"],config.get("reverse"))
                except (ValueError,KeyError,TypeError) as exc:
                    self.pane_maps.pop(mac,None)
                    _LOGGER.warning("%s: pane map unavailable: %s",m["name"],exc)
            if name in DEFAULTS:
                for i,indices in enumerate(self.pane_maps.get(mac,[])):
                    key=(mac,i)
                    zone={}
                    self.pane_geometry.pop(key,None)
                    if saved:
                        for label,axis,reverse in (("Static rainbow","y",False),("Static rainbow reversed","y",True),("Horizontal rainbow","x",False)):
                            try:
                                layout=dict(saved["layout"],coordinates=[saved["layout"]["coordinates"][j] for j in indices])
                                zone[label]=mapped_rainbow(layout,len(indices),m["width"],axis,reverse)
                            except (ValueError,KeyError,TypeError,IndexError):
                                pass
                    if original.get("led_count")==m["led_count"]:
                        try:
                            layout=dict(original["layout"],coordinates=[original["layout"]["coordinates"][j] for j in indices])
                            self.pane_geometry[key]=spiral_geometry(layout,len(indices))
                            zone.update({label:None for label in SPIRAL_EFFECTS})
                        except (ValueError,KeyError,TypeError,IndexError):
                            pass
                    self.pane_patterns[key]=zone
                    if self.pane_effects.get(key) not in zone:
                        self.pane_effects[key]="Solid"
            if self.music:
                layout = slide_2d.get(mac) or slide_3d.get(mac) or {}
                # The joined 2D projection can mix front and rear tree heights.
                if name in ("conservatory tree", "light tree") and mac in self.geometry:
                    layout = slide_3d[mac]
                self.music_points[mac] = self.music.positions(layout, m["led_count"], m["name"])
                self.music_points[mac] = self.music.front_points(
                    name, self.music_points[mac], self.pane_maps.get(mac))
                patterns.update(dict.fromkeys(self.music.effects))
            self.patterns[mac]=patterns
            if self.effects[m["mac"]] not in patterns:
                self.effects[m["mac"]]="Solid"

        self.chase_zones=chase_zones(self.members,self.pane_maps)
        self.house_zones=house_zones(self.members,self.pane_maps)
        self.slide_zones=[]
        if self.chase_zones:
            try:
                self.slide_zones=slide_geometry(self.members,self.pane_maps,slide_3d,slide_2d)
            except (ValueError,KeyError,TypeError) as exc:
                _LOGGER.warning("%s unavailable: %s",SLIDE_CHASE,exc)

    def chase_geometry(self,effect):
        if effect==HOUSE_CHASE:
            return self.house_zones
        if effect=="Bush and Window Chase V2":
            return getattr(self,"slide_zones",[])
        return self.chase_zones

    def notify(self):
        self.notify_registered()

    def member_on(self, mac):
        if mac in self.pane_overrides:
            return any(self.pane_states[(mac,i)][0]
                       for i in range(len(self.pane_maps.get(mac,[]))))
        return self.state[mac][0]

    def any_on(self):
        return any(self.member_on(m["mac"]) for m in self.members)

    async def idle_or_hold(self):
        """Keep a black frame stream only during a bounded show transition."""
        if getattr(self,"hold_idle",False) and self.active and not self.error:
            await self.send()
            self.notify()
            return
        await self.finish_idle()

    def detach_stream(self):
        """Stop the local frame worker without issuing controller commands."""
        self.active=False
        self.hold_idle=False
        task=self.task
        self.task=None
        if task is not None and task is not asyncio.current_task():
            task.cancel()
        return task

    def clear_stream_state(self):
        """Clear local illumination selections, preserving maps and effects."""
        self.state={k:(False,v[1],v[2]) for k,v in self.state.items()}
        self.pane_overrides.clear()
        self.pane_states.clear()
        self.combined_selected.clear()

    def stream_release_reason(self):
        return (getattr(self,"_stream_topology_changed",None)
                or getattr(self,"_stream_release_reason",None))

    def control_generation(self):
        return getattr(self,"_control_generation",0)

    def claim_control(self):
        """New ownership after preflight; old sessions must never reclaim it."""
        self.guard_topology()
        self._control_generation=self.control_generation()+1
        self._stream_release_reason=None
        self.hold_idle=False
        return self._control_generation

    async def finish_idle(self,value="off"):
        """Commit local stop before attempting physical shutdown, under lock."""
        self.cancel_flourish_recovery()
        self.flourish_render=None
        self.detach_stream()
        self.clear_stream_state()
        if value=="off":
            self.native_effect=None
        try:
            await self.shutdown(value)
            self.error=False
        except BaseException:
            # Cancellation or failed off does not prove physical shutdown.
            # Keep retryable error state, never restart the frame worker.
            self.error=True
            raise
        finally:
            self.notify()

    async def send(self):
        now=time.monotonic()
        results=await asyncio.gather(*(self.send_member(m,now) for m in self.members),return_exceptions=True)
        for result in results:
            if isinstance(result,BaseException):
                raise result
        if self.master["role"]!="none":
            await self.send_waves(zip(self.members,results))

    def close_udp(self):
        for sock in getattr(self,"_udp_sockets",{}).values():
            sock.close()
        self._udp_sockets={}
        self._last_frame_start=None

    async def send_waves(self, frames):
        """Persistent per-controller sockets; v3 fragments sent in group waves."""
        self.guard_wire()
        loop=asyncio.get_running_loop()
        group=[(m, packets(self.tokens[m["mac"]],frame)) for m,frame in frames]
        group.sort(key=lambda item:item[0].get("offset",0))
        if not getattr(self,"_udp_sockets",None):
            self._udp_sockets={}
        try:
            for m,_ in group:
                if m["mac"] not in self._udp_sockets:
                    sock=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
                    try:
                        sock.setblocking(False)
                        sock.bind(("",0))
                    except BaseException:
                        sock.close()
                        raise
                    self._udp_sockets[m["mac"]]=sock
            previous=getattr(self,"_last_frame_start",None)
            if previous is not None:
                await asyncio.sleep(max(0,previous+1/15-time.monotonic()))
            started=time.monotonic()
            self._last_frame_start=started
            for wave in range(max(len(parts) for _,parts in group)):
                if wave:
                    await asyncio.sleep(max(0,started+wave*.0042-time.monotonic()))
                self.guard_wire()
                for m,parts in group:
                    if wave<len(parts):
                        await loop.sock_sendto(self._udp_sockets[m["mac"]],parts[wave],(m["ip"],7777))
        except BaseException:
            self.close_udp()
            raise

    def cancel_flourish_recovery(self):
        """Explicit commands supersede any deferred native-movie restoration."""
        self._flourish_recovery = None

    async def _restore_flourish_locked(self, brightness=None, *, still_requested=None):
        """Restore the unchanged native movie without a group-wide off command.

        Restore the master before brightness writes to the slaves, so one
        unavailable slave cannot prevent native playback from restarting.
        Retain recovery intent until all writes succeed.
        """
        pending = getattr(self, "_flourish_recovery", None)
        if pending is None or (still_requested is not None and not still_requested()):
            return False
        effect, previous_level = pending
        level = previous_level if brightness is None else brightness
        self.guard()
        self.flourish_render = None
        self.detach_stream()
        self.close_udp()
        self.clear_stream_state()
        previous_resilience = getattr(self, "_flourish_resilience", False)
        self._flourish_resilience = True
        try:
            if self.native_effect != effect:
                # Verify the known master, not every slave. The flourish has
                # never changed the selected native movie ID.
                await self.validate_member(self.master)
                if still_requested is not None and not still_requested():
                    # Preserve pending recovery for the next scheduler decision.
                    # No physical playback write has been made.
                    return False
                await self.mode("movie")
                self.native_effect = self.last_movie = effect
                self.error = False
                self._native_reconcile_required = False
                self.notify_registered()
            self._native_level_pct = None
            await self.native_level(round(level*100/255))
            self.native_brightness = level
            self.error = False
            self.cancel_flourish_recovery()
            return True
        except self.TopologyChanged as exc:
            self.abandon_stream(str(exc),topology_changed=True)
            raise
        except BaseException:
            # A lost response does not prove the hardware is off.
            self.error = self.native_effect is None
            self._native_level_pct = None
            raise
        finally:
            self._flourish_resilience = previous_resilience
            self.notify_registered()

    async def recover_flourish(self, brightness=None, *, expected_recovery=None, still_requested=None):
        async with self.lock:
            if (expected_recovery is not None
                    and getattr(self, "_flourish_recovery", None) is not expected_recovery):
                return False
            return await self._restore_flourish_locked(brightness, still_requested=still_requested)

    def acknowledge_flourish(self, token):
        """A second visitor press dips only the current owned stream to black."""
        render = getattr(self, "flourish_render", None)
        if self.active and render and render[0] is token:
            self._button_dip = (token, time.monotonic() + 1)

    async def begin_flourish(self, expected, name, zones, palette, duration, brightness, *,
                             expected_generation=None, still_requested=None, button=False):
        """Own the existing RT stream only while the expected movie is playing."""
        async with self.lock:
            if ((expected_generation is not None and self.control_generation() != expected_generation)
                    or self.native_effect != expected or not expected or self.active or self.error
                    or getattr(self, "_flourish_recovery", None)
                    or (still_requested is not None and not still_requested())):
                return None
            self.guard()
            # The visitor button can use the live sessions established by
            # movie playback. Scheduled transitions retain full preflight.
            previous_resilience = getattr(self, "_flourish_resilience", False)
            self._flourish_resilience = True
            try:
                if not button or not self._can_start_button_immediately():
                    await self.validate()
            except BaseException:
                self._flourish_resilience = previous_resilience
                raise
            if still_requested is not None and not still_requested():
                self._flourish_resilience = previous_resilience
                return None
            self.claim_control()
            token = object()
            previous = (expected, self.native_brightness)
            self._flourish_recovery = previous
            try:
                # For a press the first command is black. Keep brightness-first
                # preflight for scheduled effects so a failed level write there
                # leaves the native movie running.
                if not button:
                    await self.native_level(100)
                self.native_effect = None
                await self.mode("off")
                if button:
                    await self.native_level(100)
                self.state = {k: (True, brightness, (255,255,255,0)) for k in self.state}
                self.effects = {k: "Solid" for k in self.effects}
                self.pane_overrides.clear()
                if button:
                    await self.mode("rt", warmup=1)
                else:
                    await self.mode("rt")
                self.flourish_render = (token, name, zones, palette, time.monotonic(), duration, brightness, previous)
                await self.send()
                self.start_stream_worker("Twinkly flourish frames")
                self.cancel_flourish_recovery()
                self.notify()
                return token
            except BaseException:
                try:
                    await self._restore_flourish_locked()
                except Exception:
                    _LOGGER.exception("Flourish start rollback pending; scheduler will retry")
                raise
            finally:
                self._flourish_resilience = previous_resilience

    async def end_flourish(self, token, brightness, restore=True, *, retry_off=False,
                           still_requested=None, restore_requested=None):
        async with self.lock:
            render = getattr(self, "flourish_render", None)
            if (not render or render[0] is not token
                    or (still_requested is not None and not still_requested())
                    or (restore and restore_requested is not None and not restore_requested())):
                return False
            self.flourish_render = None
            if restore:
                self._flourish_recovery = render[-1]
                return await self._restore_flourish_locked(
                    brightness, still_requested=restore_requested)
            elif self.active or self.error:
                try:
                    await self.finish_idle()
                except BaseException:
                    if retry_off:
                        # The scheduler has committed to off, not to restoring
                        # this movie. Keep the identity for a guarded off retry.
                        self._flourish_recovery = render[-1]
                    raise
            return True

    async def send_member(self,m,now):
        self.guard_wire()
        await self.ensure_login(m)
        dip = getattr(self, "_button_dip", None)
        if dip and m["role"] != "none":
            render = getattr(self, "flourish_render", None)
            if render and render[0] is dip[0] and now < dip[1]:
                return bytes(m["width"] * m["led_count"])
            self._button_dip = None
        on,brightness,rgbw=self.state[m["mac"]]
        r,g,b,w=(round(c*brightness/255) if on else 0 for c in rgbw)
        pixel=bytes((w,r,g,b) if m["width"]==4 else (r,g,b))
        pattern=self.patterns[m["mac"]].get(self.effects[m["mac"]])
        frame=bytes(round(c*brightness/255) if on else 0 for c in pattern) if pattern is not None else pixel*m["led_count"]
        effect=self.effects[m["mac"]]
        if effect in SPIRAL_EFFECTS and m["mac"] in self.geometry:
            geometry=self.combined_geometry.get(m["mac"],self.geometry[m["mac"]]) if m["mac"] in self.combined_selected else self.geometry[m["mac"]]
            frame=spiral_frame(geometry,m["width"],effect,now,rgbw,brightness if on else 0)
        mac=m["mac"]
        if getattr(self, "music", None) and effect in self.music.effects:
            frame = self.music.render(effect, self.music_points[mac], m["width"], now,
                                      brightness if on else 0, m["name"], self.pane_maps.get(mac))
        elif effect==SLIDE_CHASE:
            frame=slide_frame(m,self.slide_zones,now-self.chase_started,brightness if on else 0,rgbw)
        elif effect in CHASE_EFFECTS:
            whole=effect==HOUSE_CHASE
            frame=chase_frame(m,self.house_zones if whole else self.chase_zones,now-self.chase_started,brightness if on else 0,rgbw,loop=whole)
        if mac in self.pane_overrides:
            frame=bytearray(frame)
            for i,indices in enumerate(self.pane_maps.get(mac,[])):
                enabled,level,color=self.pane_states[(mac,i)]
                r,g,b,w=(round(c*level/255) if enabled else 0 for c in color)
                pixel=bytes((w,r,g,b) if m["width"]==4 else (r,g,b))
                key=(mac,i)
                effect=self.pane_effects.get(key,"Solid")
                pattern=self.pane_patterns.get(key,{}).get(effect)
                if effect in SPIRAL_EFFECTS and key in self.pane_geometry:
                    zone=spiral_frame(self.pane_geometry[key],m["width"],effect,now,color,level if enabled else 0)
                elif pattern is not None:
                    zone=bytes(round(c*level/255) if enabled else 0 for c in pattern)
                else:
                    zone=pixel*len(indices)
                for k,j in enumerate(indices):
                    frame[j*m["width"]:(j+1)*m["width"]]=zone[k*m["width"]:(k+1)*m["width"]]
            frame=bytes(frame)
        render = getattr(self, "flourish_render", None)
        if render:
            from .flourish_library import member_frame
            _, name, zones, palette, start, duration, level, _ = render
            frame = member_frame(self, m, zones, name, palette, now-start, duration, level)
        if m["role"] != "none":
            # Return local pixels; send() transmits complete group waves.
            return frame
        for attempt in range(3):
            try:
                async with self.session.post(f"http://{m['ip']}/xled/v1/led/rt/frame",
                        data=frame,headers={"X-Auth-Token":self.tokens[m["mac"]],
                        "Content-Type":"application/octet-stream","Connection":"close"},
                        timeout=aiohttp.ClientTimeout(total=8,connect=4),allow_redirects=False) as resp:
                    from . import parse_twinkly_json
                    status=resp.status
                    data=parse_twinkly_json(await resp.read()) if status==200 else {}
                if status in (401,403) and attempt<2:
                    await self.login(m)
                    continue
                if status!=200 or data.get("code")!=1000:
                    raise HomeAssistantError(f"{m['name']}: frame rejected (HTTP {status}, code {data.get('code')})")
                break
            except (asyncio.TimeoutError,aiohttp.ClientConnectionError) as exc:
                if attempt==2:
                    raise HomeAssistantError(f"{m['name']}: frame connection failed after 3 attempts") from exc
                await asyncio.sleep(.5*(attempt+1))

    async def member_mode(self,m,value):
        await self.authenticated_absolute_write(m,MODE,{"mode":value})

    async def black_frames(self,duration):
        self.guard_wire()
        if self.master["role"]=="none":
            return
        end=time.monotonic()+duration
        frames=[(m,bytes(m["width"]*m["led_count"])) for m in self.members]
        while time.monotonic()<end:
            await self.send_waves(frames)
            await asyncio.sleep(max(0,self._last_frame_start+1/15-time.monotonic()))

    async def mode(self,value, *, warmup=2):
        if value=="movie":
            await self.member_mode(self.master,value)
        else:
            await self.all_members(lambda m:self.member_mode(m,value))
        if value=="rt":
            await self.black_frames(warmup)
        else:
            self.close_udp()

    async def shutdown(self,value):
        try:
            self.guard_wire()
            try:
                if self.master["role"]!="none":
                    await self.all_members(self.ensure_login)
                    await self.black_frames(1)
            finally:
                await self.all_members(lambda m:self.member_mode(m,value))
        finally:
            self.close_udp()

    async def restore(self):
        """Roll back only a claimed stream start; retain uncertainty on failure."""
        worker=self.detach_stream()
        try:
            if self.stream_release_reason():
                self.close_udp()
                return
            # A rolled-back start no longer owns illuminated zones. Keep
            # their preferences/maps but never revive their on selections.
            self.clear_stream_state()
            self._native_level_pct=None
            await self.shutdown(self.previous or "off")
            self.error=False
        except BaseException:
            self.error=True
            raise
        finally:
            if worker is not None and worker is not asyncio.current_task():
                await asyncio.gather(worker,return_exceptions=True)
            self.notify()

    def start_stream_worker(self,name):
        """Start under the wire lock, with a rollback-safe task creation boundary."""
        self.active=True
        coroutine=self.run()
        try:
            self.task=self.hass.async_create_background_task(coroutine,name)
        except BaseException:
            coroutine.close()
            self.active=False
            self.task=None
            raise
        self.error=False

    def prepare(self,members,on,kwargs):
        """Compute all requested changes before sending any frame."""
        changes={}
        for m in members:
            key=m["mac"]
            old=self.state[key]
            effect=kwargs.get("effect", "Solid" if "rgbw_color" in kwargs or "rgb_color" in kwargs else self.effects[key])
            if effect in CHASE_EFFECTS and not (self.chase_geometry(effect) and len(members)==len(self.members)):
                if "effect" in kwargs:
                    raise HomeAssistantError("Window Chase requires the complete Front group")
                effect="Solid"
            if effect not in ["Solid", *self.patterns[key]] and effect not in CHASE_EFFECTS:
                raise HomeAssistantError(f"{m['name']}: effect requires a captured map")
            b=kwargs.get("brightness",old[1])
            c=kwargs.get("rgbw_color",kwargs.get("rgb_color",old[2]))
            c=tuple(c)+(0,) if len(c)==3 else tuple(c)
            changes[key]=((on,b,c),effect)
        return changes

    async def refresh_movies(self):
        """Read only; match group movies by UUID, never by local numeric ID."""
        async def read_catalogue(m):
            data=await self.authenticated_read(m,"/xled/v1/movies")
            catalogue={}
            for movie in data.get("movies",[]):
                uid=movie.get("unique_id")
                ident=movie.get("id")
                if isinstance(uid,str) and uid and type(ident) is int and ident>=0:
                    catalogue[uid]=(ident,movie.get("name") or uid)
            return catalogue
        # Only routine rotation may reuse slave catalogues. Explicit refresh,
        # manual playback and show preparation always read every member.
        signature=tuple((m["mac"],m.get("ip"),m.get("uid"),m.get("role"),m.get("offset"),m.get("led_count"))
                        for m in self.members)
        cached=getattr(self,"_movie_catalogue_cache",None)
        self._movie_catalogue_cache=None
        if (getattr(self,"_scheduled_read_resilience",False) and cached
                and all(m.get("ip") and m.get("role") for m in self.members)
                and cached[0]==signature and time.monotonic()-cached[1]<300):
            master_index=self.members.index(self.master)
            master_catalogue=(await self.batch_members(read_catalogue,[self.master]))[0]
            if master_catalogue==cached[2][master_index]:
                catalogues=cached[2]
                cache_time=cached[1]
            else:
                catalogues=await self.batch_members(read_catalogue)
                cache_time=time.monotonic()
        else:
            catalogues=await self.batch_members(read_catalogue)
            cache_time=time.monotonic()
        common=set.intersection(*(set(c) for c in catalogues))
        # Firmware stores at most 15 characters; use only the verified explicit alias.
        def canonical(name):
            return "Christmas Spirit" if name == "Christmas Spiri" else name
        labels={}
        counts={}
        for c in catalogues:
            for name in {canonical(item[1]) for item in c.values()}:
                counts[name]=counts.get(name,0)+1
        for uid in sorted(common):
            names={canonical(c[uid][1]) for c in catalogues}
            if len(names)==1:
                labels.setdefault("Movie: "+names.pop(),[]).append(uid)
        movies={}
        for label,uids in labels.items():
            for uid in uids:
                key=label if len(uids)==1 else label+" ("+uid+")"
                movies[key]={m["mac"]:c[uid][0] for m,c in zip(self.members,catalogues)}
        self.movies=movies
        self.movie_coverage=counts
        self._movie_catalogue_cache=(signature,cache_time,catalogues)
        self.notify_registered()

    def notify_registered(self):
        for e in self.entities:
            if e.hass is not None and e.entity_id:
                e.async_write_ha_state()

    async def movie_current_path(self,m):
        for path in ("/xled/v1/movies/current","/xled/v1/led/movies/current"):
            try:
                await self.authenticated_read(m,path)
                return path
            except self.AuthenticationRejected:
                raise
            except HomeAssistantError as exc:
                if communication_error(exc) or self._transient_transport(exc):
                    # Preserve the transport error for scheduler backoff/recovery.
                    raise
                continue
        raise HomeAssistantError(m["name"]+": movie selection endpoint unavailable")

    async def native_level(self,value):
        if getattr(self,"_native_level_pct",None)==value:
            return
        self._native_level_pct=None
        async def set_level(m):
            await self.authenticated_absolute_write(m,"/xled/v1/led/out/brightness",
                {"mode":"enabled","type":"A","value":value})
        await self.all_members(set_level)
        self._native_level_pct=value

    async def select_movie(self,paths,selection):
        """Select the master's local ID; verify and retry only a known mismatch."""
        m=self.master
        mac=m["mac"]
        if set(selection)!={member["mac"] for member in self.members} or mac not in paths:
            raise HomeAssistantError("Incomplete movie selection")
        path=paths[mac]
        wanted=selection[mac]
        async def transaction():
            for attempt in range(2):
                try:
                    await asyncio.wait_for(self.call(m,path,method="POST",
                        token=self.tokens[mac],payload={"id":wanted}),1.2)
                except (HomeAssistantError, asyncio.TimeoutError) as exc:
                    if not isinstance(exc,asyncio.TimeoutError) and not self._transient_transport(exc):
                        raise
                    _LOGGER.warning("%s: movie write uncertain; checking current ID",m["name"])
                try:
                    state=await asyncio.wait_for(self.call(m,path,token=self.tokens[mac]),1.2)
                except asyncio.TimeoutError as exc:
                    raise HomeAssistantError(f"{m['name']}: movie verification TimeoutError") from exc
                actual=state.get("id") if isinstance(state,dict) else None
                if type(actual) is not int:
                    raise HomeAssistantError(f"{m['name']}: movie readback unrecognised")
                if actual==wanted:
                    _LOGGER.debug("%s: confirmed movie ID %s on attempt %s",m["name"],wanted,attempt+1)
                    return
                _LOGGER.warning("%s: requested movie ID %s, read back %s (attempt %s)",m["name"],wanted,actual,attempt+1)
            raise HomeAssistantError(f"{m['name']}: movie selection verification failed")
        try:
            await asyncio.wait_for(self.batch_members(lambda _:transaction(),[m],stop_on_error=True),4)
        except asyncio.TimeoutError as exc:
            raise HomeAssistantError(f"{m['name']}: movie selection TimeoutError") from exc

    @staticmethod
    def resolve_movie(effect, movies):
        """Resolve exact names first, then a unique 15-character/UTF-8 prefix."""
        if effect in movies:
            return effect
        if not isinstance(effect, str) or not effect.startswith("Movie: "):
            return None
        name=effect[7:]
        if any(label.startswith(effect+" (") for label in movies):
            return None
        prefixes={name[:15],name.encode("utf-8")[:15].decode("utf-8",errors="ignore")}-{name}
        # Known full name retained for existing dashboards and show definitions.
        if name=="Christmas Spiri":
            prefixes.add("Christmas Spirit")
        candidates={"Movie: "+prefix for prefix in prefixes}
        if any(label.startswith(candidate+" (") for candidate in candidates for label in movies):
            return None
        matches=candidates.intersection(movies)
        return next(iter(matches)) if len(matches)==1 else None

    async def play_movie(self,effect,brightness):
        async with self.lock:
            self.cancel_flourish_recovery()
            await self._play_movie_locked(effect,brightness)

    async def resume_movie(self,effect,brightness,*,expected_generation,still_requested=None):
        """Resume only the unchanged, physically off state left by suspension."""
        async with self.lock:
            if (self.control_generation()!=expected_generation or self.native_effect
                    or self.active or self.error or self.stream_release_reason()
                    or getattr(self,"_flourish_recovery",None)
                    or (still_requested is not None and not still_requested())):
                return False
            return await self._play_movie_locked(effect,brightness,
                                                 still_requested=still_requested,require_off=True)

    async def scheduled_start(self,effect,brightness,*,expected_generation,still_requested):
        """Opt-in startup shares the same physical-off ownership checks."""
        return await self.resume_movie(effect,brightness,
                                       expected_generation=expected_generation,
                                       still_requested=still_requested)

    async def _reconcile_native_locked(self):
        """Read actual playback after an uncertain write; never turn lights on."""
        await self.validate()
        mac=self.master["mac"]
        mode=(await self.call(self.master,MODE,token=self.tokens[mac])).get("mode")
        if mode in ("off","playlist","color","effect","rt"):
            self.native_effect=None
            self._native_level_pct=None
            self.notify_registered()
            return False
        if mode!="movie":
            raise HomeAssistantError("Unknown controller mode during recovery")
        await self.refresh_movies()
        path=await self.movie_current_path(self.master)
        actual=(await self.call(self.master,path,token=self.tokens[mac])).get("id")
        matches=[name for name, ids in self.movies.items() if type(actual) is int and ids.get(mac)==actual]
        if len(matches)!=1:
            raise HomeAssistantError("Cannot identify current native movie during recovery")
        self.native_effect=matches[0]
        self.last_movie=matches[0]
        self._native_level_pct=None
        self.notify_registered()
        return True

    async def scheduled_movie(self,expected,effect,brightness,*,expected_generation=None,still_requested=None):
        """Never revive an off group or overwrite a changed playback mode."""
        async with self.lock:
            if ((expected_generation is not None and self.control_generation()!=expected_generation)
                    or not self.native_effect or self.native_effect!=expected or self.active or self.error
                    or (still_requested is not None and not still_requested())):
                return False
            self.guard()
            self._scheduled_read_resilience=True
            try:
                if getattr(self,"_native_reconcile_required",False):
                    await self._reconcile_native_locked()
                    self._native_reconcile_required=False
                    # Defer rotation until the next tick has the reconciled state.
                    return False
                if effect==expected:
                    if round(brightness*100/255)!=round(self.native_brightness*100/255) or getattr(self,"_native_level_pct",None) is None:
                        await self.native_level(round(brightness*100/255))
                        self.native_brightness=brightness
                        self.notify_registered()
                else:
                    return await self._play_movie_locked(effect,brightness,still_requested=still_requested)
                return True
            except BaseException:
                self._movie_catalogue_cache=None
                self._native_reconcile_required=True
                raise
            finally:
                self._scheduled_read_resilience=False

    async def _play_movie_locked(self,effect,brightness,*,still_requested=None,require_off=False):
        self.guard()
        await self.validate()
        await self.refresh_movies()
        effect=self.resolve_movie(effect,self.movies)
        if effect is None:
            raise HomeAssistantError("Movie not present on every physical group member")
        mac=self.master["mac"]
        paths={mac:await self.movie_current_path(self.master)}
        if require_off:
            response=await self.authenticated_read(self.master,MODE)
            mode=response.get("mode") if isinstance(response,dict) else None
            if mode in ("movie","playlist","color","effect","rt"):
                return False
            if mode!="off":
                raise HomeAssistantError("Cannot confirm controller is off for automatic startup")
        already_movie=bool(self.native_effect) and not self.active and not self.error
        if still_requested is not None and not still_requested():
            # Manual off can cancel the scheduler while read-only preflight waits.
            return False
        self.flourish_render=None
        self.claim_control()
        if self.active or self.error:
            await self.finish_idle()
        try:
            await self.native_level(round(brightness*100/255))
            if not already_movie or self.native_effect!=effect:
                await self.select_movie(paths,self.movies[effect])
            if not already_movie:
                await self.mode("movie")
        except BaseException:
            if already_movie and getattr(self, "_scheduled_read_resilience", False):
                # A failed rotation is not an off request. The native movie may
                # still be running; retry through the scheduler after backoff.
                self._native_level_pct=None
                raise
            self.native_effect=None
            self._native_level_pct=None
            # A failed playback write followed by a failed off is not a
            # confirmed idle controller. Require explicit cleanup instead of
            # allowing the scheduler to assume it can start another movie.
            self.error=True
            try:
                await self.mode("off")
                self.error=False
            finally:
                self.notify_registered()
            raise
        self.native_effect=effect
        self.last_movie=effect
        self.native_brightness=brightness
        self.notify_registered()
        return True

    async def native_off(self, *, expected_recovery=None, expected_generation=None):
        async with self.lock:
            if (expected_generation is not None
                    and (self.control_generation()!=expected_generation or self.active)):
                return False
            return await self._native_off_locked(expected_recovery)

    async def _native_off_locked(self, expected_recovery=None):
        self.guard()
        pending = getattr(self, "_flourish_recovery", None)
        if expected_recovery is not None:
            if pending is not expected_recovery:
                # A manual command superseded the scheduler's retry.
                return False
        else:
            # An explicit off supersedes any automatic restoration.
            self.cancel_flourish_recovery()
        if self.native_effect is None and pending is None:
            return False
        previous_resilience = getattr(self, "_flourish_resilience", False)
        if expected_recovery is not None:
            self._flourish_resilience = True
        try:
            await self.validate()
            await self.mode("off")
            # An uncertain off still needs the existing owner's cleanup.
            self.claim_control()
            self.cancel_flourish_recovery()
            self.error=False
            self.native_effect=None
            self.notify_registered()
            return True
        except BaseException:
            if expected_recovery is None and pending is not None and self.native_effect is None:
                # Explicit Off has cancelled the restoration intent. Retain
                # uncertainty so the next explicit Off can retry physical cleanup.
                self.error=True
                self.notify_registered()
            raise
        finally:
            self._flourish_resilience = previous_resilience

    async def turn_off(self):
        """Choose the shutdown path after queued playback has released the lock."""
        async with self.lock:
            self.guard()
            if self.active:
                self.claim_control()
                await self.finish_idle()
            elif self.native_effect or getattr(self,"_flourish_recovery",None):
                await self._native_off_locked()
            else:
                # Even an already-off command supersedes a queued dusk resume.
                self.claim_control()
                self.cancel_flourish_recovery()
                self.flourish_render=None
                if self.error:
                    await self.finish_idle()

    async def prepare_start(self):
        """Read-only preflight; do not change playback or brightness yet."""
        self.guard()
        await self.validate()
        response=await self.authenticated_read(self.master,MODE)
        previous=response.get("mode") if isinstance(response,dict) else None
        if previous not in ("off","movie","playlist","color","effect"):
            raise HomeAssistantError("Group already in unsupported mode; stop external streaming first")
        return previous

    async def activate_start(self,previous):
        """Apply a successfully prepared start under the common wire lock."""
        self.guard()
        self.claim_control()
        self.cancel_flourish_recovery()
        self.flourish_render=None
        self.previous=previous
        if self.native_effect is not None:
            self.previous="off"
            self.native_effect=None
            await self.mode("off")
        if getattr(self,"_native_level_pct",None)!=100:
            await self.native_level(100)

    async def update(self,m,on,kwargs):
        await update_together([(self,[m])],on,kwargs)

    async def update_pane(self,m,index,on,kwargs):
        mac=m["mac"]
        async with self.lock:
            self.guard()
            if mac not in self.pane_maps:
                raise HomeAssistantError("Capture a valid pane map first")
            if type(index) is not int or not 0<=index<len(self.pane_maps[mac]):
                raise HomeAssistantError("Invalid pane index")
            if not on and not self.active:
                self.cancel_flourish_recovery()
                self.flourish_render=None
                if self.error:
                    await self.finish_idle()
                return
            starting=not self.active
            previous=await self.prepare_start() if starting else None
            generation=self.control_generation()
            old_states=self.pane_states.copy()
            old_overrides=self.pane_overrides.copy()
            old_effects=self.pane_effects.copy()
            old_render=getattr(self,"flourish_render",None)
            old_release=self.stream_release_reason()
            try:
                if mac not in self.pane_overrides:
                    for i in range(len(self.pane_maps[mac])):
                        self.pane_states[(mac,i)]=self.state[mac]
                        self.pane_effects[(mac,i)]=self.effects[mac] if self.effects[mac] in self.pane_patterns.get((mac,i),{}) else "Solid"
                self.pane_overrides.add(mac)
                old=self.pane_states[(mac,index)]
                color=tuple(kwargs.get("rgbw_color",kwargs.get("rgb_color",old[2])))
                if len(color)==3:
                    color+=(0,)
                key=(mac,index)
                effect=kwargs.get("effect","Solid" if "rgbw_color" in kwargs or "rgb_color" in kwargs else self.pane_effects.get(key,"Solid"))
                if effect not in ("Solid",*self.pane_patterns.get(key,{})):
                    raise HomeAssistantError("Effect requires a captured pane map")
                self.pane_effects[key]=effect
                self.pane_states[key]=(on,kwargs.get("brightness",old[1]),color)
                if starting:
                    await self.activate_start(previous)
                    await self.mode("rt")
                else:
                    # Render the replacement without destroying the old
                    # flourish token until its first frame has succeeded.
                    self.flourish_render=None
                if self.any_on():
                    await self.send()
                    if starting:
                        self.start_stream_worker("Twinkly virtual pane frames")
            except BaseException:
                reason=self.stream_release_reason()
                # An already released external scene can be explicitly
                # reclaimed. If admission fails before claim, undo local pane
                # staging without ever sending a rollback to that scene.
                if not reason or (reason==old_release and self.control_generation()==generation
                                  and not getattr(self,"_stream_topology_changed",None)):
                    self.pane_states=old_states
                    self.pane_overrides=old_overrides
                    self.pane_effects=old_effects
                    if not starting or self.control_generation()==generation:
                        self.flourish_render=old_render
                    elif starting:
                        await asyncio.gather(self.restore(),return_exceptions=True)
                raise
            if not starting:
                self.claim_control()
                self.cancel_flourish_recovery()
            if not self.any_on():
                await self.idle_or_hold()
                return
            self.notify()

    def frame_delay(self,failures):
        """Keep the established timing without unbounded exponential arithmetic."""
        if failures:
            return min(10,2**min(failures,4))
        if self.master["role"]!="none":
            now=time.monotonic()
            return max(0,(getattr(self,"_last_frame_start",None) or now)+1/15-now)
        if getattr(self, "music", None) and any(
            self.state[k][0] and effect in self.music.effects for k, effect in self.effects.items()
        ):
            return .2
        moving=any(self.state[k][0] and effect in MOVING_SPIRALS
                   for k,effect in self.effects.items()) or any(
            key[0] in self.pane_overrides and state[0]
            and self.pane_effects.get(key) in MOVING_SPIRALS
            for key,state in self.pane_states.items())
        return .2 if moving else .75

    def abandon_stream(self,reason,*,topology_changed=False):
        """Release local ownership only; never send off or restoration commands."""
        if topology_changed:
            self._stream_topology_changed=reason
        self._stream_release_reason=reason
        self.detach_stream()
        self.close_udp()
        self.cancel_flourish_recovery()
        self.flourish_render=None
        self.native_effect=None
        self._native_level_pct=None
        self._movie_catalogue_cache=None
        self.clear_stream_state()
        self.error=topology_changed
        self._stream_recovery={"outcome":"topology_changed" if topology_changed else "external_mode",
                               "reason":reason,"checked_at":time.time()}
        self.notify()

    async def recover_stream_locked(self):
        """Revalidate before resuming; an external mode change wins."""
        await self.validate()
        current=await self.authenticated_read(self.master,MODE)
        mode=current.get("mode") if isinstance(current,dict) else None
        if mode not in ("rt","off","movie","playlist","color","effect"):
            raise HomeAssistantError("Invalid realtime mode readback")
        if mode!="rt":
            self.abandon_stream(f"External mode: {mode}")
            return False
        return True

    async def run(self):
        failures=0
        while self.active:
            await asyncio.sleep(self.frame_delay(failures))
            async with self.lock:
                if not self.active:
                    return
                try:
                    if failures and not await self.recover_stream_locked():
                        return
                    await self.send()
                    recovered=bool(failures)
                    failures=0
                    if recovered:
                        self._stream_recovery={"outcome":"resumed","checked_at":time.time()}
                    if recovered or self.error:
                        self.error=False
                        self.notify()
                except asyncio.CancelledError:
                    raise
                except self.TopologyChanged as exc:
                    if not getattr(self,"_stream_topology_changed",None):
                        self.abandon_stream(str(exc),topology_changed=True)
                    return
                except Exception as exc:
                    failures+=1
                    self._stream_recovery={"outcome":"retrying","failures":failures,
                                           "error_type":type(exc).__name__,"checked_at":time.time()}
                    _LOGGER.warning("Twinkly virtual frame failure %s: %s",failures,exc)
                    if failures>=3 and not self.error:
                        self.error=True
                        self.notify()

    async def close(self):
        """Drain this entry's stream, not a healthy native or external movie."""
        worker = None
        try:
            async with self.lock:
                reason = self.stream_release_reason()
                if reason:
                    worker = getattr(self, "task", None)
                    self.abandon_stream(reason, topology_changed=bool(
                        getattr(self, "_stream_topology_changed", None)))
                    return
                pending = getattr(self, "_flourish_recovery", None)
                if not self.active and not self.error and pending is None:
                    worker = self.detach_stream()
                    self.flourish_render = None
                    self.close_udp()
                    return
                # Cancel local transmission before verifying hardware identity.
                worker = self.detach_stream()
                self.close_udp()
                try:
                    await self.validate()
                    await self.finish_idle()
                except self.TopologyChanged as exc:
                    if not getattr(self, "_stream_topology_changed", None):
                        self.abandon_stream(str(exc), topology_changed=True)
                except BaseException:
                    self.error = True
                    self.notify()
                    raise
        finally:
            if worker is not None and worker is not asyncio.current_task():
                await asyncio.gather(worker, return_exceptions=True)

    async def stop(self,movie=False):
        async with self.lock:
            if getattr(self,"_stream_topology_changed",None):
                # Explicit rediscovery/unload must not send to stale hardware.
                self.abandon_stream(self._stream_topology_changed,topology_changed=True)
                return
            if not self.active and not self.error:
                self.cancel_flourish_recovery()
                self.flourish_render=None
                return
            await self.finish_idle("movie" if movie else "off")

async def update_together(targets,on,kwargs,combined=False):
    """Stage all zones under the common lock; start/send concurrently."""
    if not targets:
        return
    async with targets[0][0].lock:
        for group, _ in targets:
            group.guard()
        if not on:
            # A manual off also supersedes recovery on already idle groups.
            for group,_ in targets:
                if not group.active and not group.error:
                    group.cancel_flourish_recovery()
                    group.flourish_render=None
        targets=[(g,members) for g,members in targets if on or g.active or g.error]
        if not targets:
            return
        changes=[(g,g.prepare(members,on,kwargs)) for g,members in targets]
        starting=[g for g,_ in changes if on and not g.active]
        # Validate all new sessions before touching playback mode.
        results=await asyncio.gather(*(g.prepare_start() for g in starting),return_exceptions=True)
        for result in results:
            if isinstance(result,BaseException):
                raise result
        prepared=list(zip(starting,results))
        generations={g:g.control_generation() for g,_ in changes}
        old={g:({k:(g.state[k],g.effects[k],k in g.combined_selected) for k in values},
                g.pane_overrides.copy(),g.chase_started,getattr(g,"flourish_render",None))
             for g,values in changes}
        try:
            results=await asyncio.gather(*(g.activate_start(previous) for g,previous in prepared),return_exceptions=True)
            for result in results:
                if isinstance(result,BaseException):
                    raise result
            # An active UDP worker does not prove that followers left movie mode.
            # Explicit whole-group selections reclaim playback under the wire lock.
            music=[g for g,values in changes if on and len(values)==len(g.members)
                   and kwargs.get("effect") in ("Music spectrum","Music gold pulse")]
            async def take_over(g):
                if g not in starting:
                    await g.validate()
                try:
                    await g.mode("off")
                    await asyncio.sleep(.35)
                    await g.mode("rt")
                    async def verify(member):
                        result=await g.authenticated_read(member,MODE)
                        if not isinstance(result,dict) or result.get("mode")!="rt":
                            raise HomeAssistantError(f"{member['name']}: failed to enter realtime mode")
                    await g.all_members(verify)
                except BaseException:
                    if g not in starting:
                        g.abandon_stream("Music takeover failed")
                    raise
            transitions=[g.mode("rt") for g in starting if g not in music]
            transitions.extend(take_over(g) for g in music)
            results=await asyncio.gather(*transitions,return_exceptions=True)
            for result in results:
                if isinstance(result,BaseException):
                    raise result
            for g,values in changes:
                # Existing streams keep their recovery token until the entire
                # replacement is committed; only the renderer is staged.
                g.flourish_render=None
                if on and any(effect in CHASE_EFFECTS for _,effect in values.values()) and (not g.active or not all(g.effects[k]==effect for k,(_,effect) in values.items())):
                    g.chase_started=time.monotonic()
                for key,(state,effect) in values.items():
                    g.state[key]=state
                    g.effects[key]=effect
                    g.pane_overrides.discard(key)
                    if combined and key in g.combined_geometry:
                        g.combined_selected.add(key)
                    else:
                        g.combined_selected.discard(key)
            results=await asyncio.gather(*(g.send() for g,_ in changes if g.any_on()),return_exceptions=True)
            for result in results:
                if isinstance(result,BaseException):
                    raise result
            # Commit workers before any later idle cleanup can yield. If task
            # creation fails, the same transaction rolls back claimed starts.
            for g in starting:
                if g.any_on():
                    g.start_stream_worker("Twinkly virtual light frames")
        except BaseException:
            rollback=[]
            for g,(values,overrides,started,render) in old.items():
                if g.stream_release_reason():
                    # Quarantined hardware has already relinquished state.
                    continue
                g.pane_overrides=overrides
                g.chase_started=started
                for key,(state,effect,was_combined) in values.items():
                    g.state[key]=state
                    g.effects[key]=effect
                    if was_combined:
                        g.combined_selected.add(key)
                    else:
                        g.combined_selected.discard(key)
                if g in starting and g.control_generation()!=generations[g]:
                    rollback.append(g)
                else:
                    g.flourish_render=render
            # A preflight or guard failure before claim must not cause writes
            # to a group that never actually began its new session.
            await asyncio.gather(*(g.restore() for g in rollback),return_exceptions=True)
            # Active streams resend their previous state on the next tick.
            raise
        for group,_ in changes:
            if group not in starting:
                group.claim_control()
                group.cancel_flourish_recovery()
        # Off operations are committed before hardware shutdown; never roll back
        # to a streaming state if an off command fails.
        idle=[g for g,_ in changes if not g.any_on()]
        results=await asyncio.gather(*(g.idle_or_hold() for g in idle),return_exceptions=True)
        for g,_ in changes:
            g.notify()
        for result in results:
            if isinstance(result,BaseException):
                raise result


def controller_slug(name):
    slug=slugify(name)
    return {"front_right":"front_right_bush","backr_bush_top":"back_right_top",
            "backr_bush_bottom":"back_right_bottom","back_bush_top":"back_right_top",
            "back_bush_bottom":"back_right_bottom","backl_bush":"back_left_bush"}.get(slug,slug)


class CombinedBush(LightEntity):
    """One logical bush containing two independently addressable controllers."""
    _attr_should_poll=False
    _attr_supported_features=LightEntityFeature.EFFECT
    _attr_has_entity_name=True

    def __init__(self,name,slug,targets,ordered_parts):
        self.targets=targets
        self.parts=ordered_parts
        self.combined_map=None
        self._attr_unique_id="combined_"+slug
        self.entity_id="light.twinkly_"+slug
        self.show_key=self.entity_id
        self._attr_name=None
        self._attr_device_info=DeviceInfo(identifiers={(DOMAIN,self._attr_unique_id)},name=name,manufacturer="Twinkly",model="Combined bush")
        self._attr_color_mode=ColorMode.RGBW if all(m["width"]==4 for _,m in self.parts) else ColorMode.RGB
        self._attr_supported_color_modes={self._attr_color_mode}

    def load_maps(self,data):
        # Definitions order is top then bottom; derived wire order is bottom first.
        (tg,top),(bg,bottom)=self.parts
        originals=data.get("_area_manager",{}).get("maps_3d",{})
        self.combined_map=None
        for g,m in self.parts:
            g.combined_geometry.pop(m["mac"],None)
        try:
            br,tr=originals[bottom["mac"]],originals[top["mac"]]
            if br["led_count"]!=bottom["led_count"] or tr["led_count"]!=top["led_count"]:
                raise ValueError("Archive LED count differs")
            model=combined_bush_map(br["layout"],tr["layout"],bottom["led_count"],top["led_count"])
            geo=spiral_geometry(model,bottom["led_count"]+top["led_count"])
            bg.combined_geometry[bottom["mac"]]=geo[:bottom["led_count"]]
            tg.combined_geometry[top["mac"]]=geo[bottom["led_count"]:]
            self.combined_map=model
        except (KeyError,ValueError,TypeError) as exc:
            _LOGGER.warning("%s: combined 3D map unavailable: %s",self._attr_unique_id,exc)

    @property
    def extra_state_attributes(self):
        return {"combined_3d_ready":self.combined_map is not None,
                "combined_led_count":sum(m["led_count"] for _,m in self.parts),
                "map_alignment":"estimated equal height, shared Y-up and azimuth"}

    @property
    def available(self):
        return all(not g.error and not getattr(g,"_stream_topology_changed",None)
                   for g,_ in self.parts)

    @property
    def is_on(self):
        return any(g.active and g.state[m["mac"]][0] for g,m in self.parts)

    def selected_states(self):
        states=[g.state[m["mac"]] for g,m in self.parts]
        return [s for s in states if s[0]] or states

    @property
    def brightness(self):
        states=self.selected_states()
        return round(sum(s[1] for s in states)/len(states))

    @property
    def rgbw_color(self):
        states=self.selected_states()
        return tuple(round(sum(s[2][i] for s in states)/len(states)) for i in range(4))

    @property
    def rgb_color(self):
        return self.rgbw_color[:3]

    @property
    def effect_list(self):
        common=set.intersection(*(set(g.patterns[m["mac"]]) for g,m in self.parts))
        if self.combined_map is None:
            common.difference_update(SPIRAL_EFFECTS)
        return ["Solid", *sorted(common)]

    @property
    def effect(self):
        effects={g.effects[m["mac"]] for g,m in self.parts}
        return next(iter(effects)) if len(effects)==1 else None

    async def async_turn_on(self,**kwargs):
        if "effect" in kwargs and kwargs["effect"] not in self.effect_list:
            raise HomeAssistantError("Effect is not available on both bush halves")
        await update_together(self.targets,True,kwargs,combined=True)

    async def async_turn_off(self,**kwargs):
        await update_together(self.targets,False,{},combined=True)


class VirtualLight(LightEntity):
    _attr_should_poll=False
    _attr_has_entity_name=True
    _attr_supported_features=LightEntityFeature.EFFECT
    def __init__(self,group,m):
        self.twinkly_group=group
        self.member=m
        self._attr_name=None
        self._attr_unique_id=m["mac"]+"_virtual"
        self.entity_id="light.twinkly_"+controller_slug(m["name"])
        self.show_key=self.entity_id
        self._attr_color_mode=ColorMode.RGBW if m["width"]==4 else ColorMode.RGB
        self._attr_supported_color_modes={self._attr_color_mode}
        mac=format_mac(m["mac"])
        connection=(CONNECTION_NETWORK_MAC,mac)
        # Own the device registration even when the native integration is absent.
        # MAC connection merges an existing device without changing entity unique IDs.
        self._attr_device_info=DeviceInfo(
            identifiers={(DOMAIN,m["mac"])},connections={connection},
            name=m["name"],manufacturer="Twinkly")
    @property
    def effect_list(self):
        return ["Solid", *self.twinkly_group.patterns[self.member["mac"]], *(self.twinkly_group.movies if self.member["role"]=="none" else {})]
    @property
    def effect(self):
        return self.twinkly_group.native_effect if self.member["role"]=="none" and self.twinkly_group.native_effect else self.twinkly_group.effects[self.member["mac"]]
    @property
    def available(self):
        return not self.twinkly_group.error and not getattr(self.twinkly_group,"_stream_topology_changed",None)
    @property
    def is_on(self):
        mac=self.member["mac"]
        if self.member["role"]=="none" and self.twinkly_group.native_effect:
            return True
        if mac in self.twinkly_group.pane_overrides:
            return self.twinkly_group.active and any(self.twinkly_group.pane_states[(mac,i)][0] for i in range(len(self.twinkly_group.pane_maps.get(mac,[]))))
        return self.twinkly_group.active and self.twinkly_group.state[mac][0]
    @property
    def brightness(self):
        return self.twinkly_group.native_brightness if self.member["role"]=="none" and self.twinkly_group.native_effect else self.twinkly_group.state[self.member["mac"]][1]
    @property
    def rgbw_color(self):
        return self.twinkly_group.state[self.member["mac"]][2]
    @property
    def rgb_color(self):
        return self.rgbw_color[:3]
    async def async_turn_on(self,**kwargs):
        if self.member["role"]=="none":
            effect=kwargs.get("effect",(self.twinkly_group.native_effect or getattr(self.twinkly_group,"last_movie",None)) if not ("rgb_color" in kwargs or "rgbw_color" in kwargs) and not self.twinkly_group.active else None)
            if effect and effect.startswith("Movie: "):
                await self.twinkly_group.play_movie(effect,kwargs.get("brightness",self.twinkly_group.native_brightness))
                return
        await self.twinkly_group.update(self.member,True,kwargs)
        if self.member["role"]=="none" and any(k in kwargs for k in ("effect","rgb_color","rgbw_color")):
            self.twinkly_group.last_movie=None
    async def async_turn_off(self,**kwargs):
        if self.member["role"]=="none":
            await self.twinkly_group.turn_off()
        elif self.twinkly_group.active or self.twinkly_group.error:
            await self.twinkly_group.update(self.member,False,{})

class UnavailableController(LightEntity):
    """Keep verified entity identities visible without allowing any device writes."""
    _attr_should_poll = False
    _attr_has_entity_name = True
    _attr_available = False

    def __init__(self, member, reason, index=None):
        self._attr_name = None if index is None else pane_label(member["name"], index)
        self._attr_unique_id = member["mac"] + ("_virtual" if index is None else f"_pane_{index+1}")
        stem = controller_slug(member["name"])
        if index is not None:
            if stem == "front_right_bush":
                stem = "front_right"
            stem += "_" + slugify(self._attr_name)
        self.entity_id = "light.twinkly_" + stem
        self._attr_color_mode = ColorMode.RGBW if member["width"] == 4 else ColorMode.RGB
        self._attr_supported_color_modes = {self._attr_color_mode}
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, member["mac"])},
            connections={(CONNECTION_NETWORK_MAC, format_mac(member["mac"]))},
            name=member["name"], manufacturer="Twinkly")
        self._attr_extra_state_attributes = {"discovery_error": reason}

    async def async_turn_on(self, **kwargs):
        raise HomeAssistantError("Controller unavailable; check connectivity and rescan")

    async def async_turn_off(self, **kwargs):
        raise HomeAssistantError("Controller unavailable; check connectivity and rescan")


class UnavailableCombinedBush(LightEntity):
    """Preserve logical bush identity without retaining any playback targets."""
    _attr_has_entity_name = True
    _attr_name = None
    _attr_should_poll = False
    _attr_available = False

    def __init__(self, name, slug, records, unavailable_parts):
        self._attr_unique_id = "combined_" + slug
        self.entity_id = "light.twinkly_" + slug
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, self._attr_unique_id)}, name=name,
            manufacturer="Twinkly", model="Combined bush")
        self._attr_color_mode = ColorMode.RGBW if all(
            record["width"] == 4 for record in records) else ColorMode.RGB
        self._attr_supported_color_modes = {self._attr_color_mode}
        self._attr_extra_state_attributes = {
            "combined_3d_ready": False,
            "discovery_error": "Both bush controllers must belong to verified groups",
            "unverified_controllers": list(unavailable_parts)}

    async def async_turn_on(self, **kwargs):
        raise HomeAssistantError("Combined bush unavailable; check controllers and rescan")

    async def async_turn_off(self, **kwargs):
        raise HomeAssistantError("Combined bush unavailable; check controllers and rescan")


class UnavailablePhysicalGroup(LightEntity):
    """Preserve a verified aggregate entity without constructing a playback group."""
    _attr_has_entity_name = True
    _attr_name = None
    _attr_should_poll = False
    _attr_available = False
    _attr_color_mode = ColorMode.RGB
    _attr_supported_color_modes = {ColorMode.RGB}

    def __init__(self, uid, record):
        self._attr_unique_id = "physical_group_" + uid
        self.entity_id = "light.twinkly_" + slugify(record["name"])
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, self._attr_unique_id)},
            name=record["name"], manufacturer="Twinkly")
        self._attr_extra_state_attributes = {
            "discovery_error": "Previously verified group is not currently complete",
            "expected_controllers": len(record["members"])}

    async def async_turn_on(self, **kwargs):
        raise HomeAssistantError("Physical group unavailable; check controllers and rescan")

    async def async_turn_off(self, **kwargs):
        raise HomeAssistantError("Physical group unavailable; check controllers and rescan")


class PaneLight(VirtualLight):
    _attr_supported_features=LightEntityFeature(0)

    def __init__(self,group,m,index):
        super().__init__(group,m)
        self.index=index
        self._attr_name=pane_label(m["name"],index)
        self._attr_supported_features=LightEntityFeature.EFFECT
        self._attr_unique_id=f"{m['mac']}_pane_{index+1}"
        stem=controller_slug(m["name"])
        if stem=="front_right_bush":
            stem="front_right"
        self.entity_id="light.twinkly_"+stem+"_"+slugify(self._attr_name)
        self.show_key=self.entity_id

    @property
    def available(self):
        return super().available and self.member["mac"] in self.twinkly_group.pane_maps

    def pane_state(self):
        mac=self.member["mac"]
        if mac in self.twinkly_group.pane_overrides:
            return self.twinkly_group.pane_states[(mac,self.index)]
        return self.twinkly_group.state[mac]

    @property
    def is_on(self):
        return self.twinkly_group.active and self.pane_state()[0]

    @property
    def brightness(self):
        return self.pane_state()[1]

    @property
    def rgbw_color(self):
        return self.pane_state()[2]

    @property
    def effect_list(self):
        if not self._attr_supported_features:
            return None
        return ["Solid",*self.twinkly_group.pane_patterns.get((self.member["mac"],self.index),{})]

    @property
    def effect(self):
        if not self._attr_supported_features:
            return None
        key=(self.member["mac"],self.index)
        return self.twinkly_group.pane_effects.get(key,"Solid") if key[0] in self.twinkly_group.pane_overrides else self.twinkly_group.effects[key[0]]

    @property
    def extra_state_attributes(self):
        maps=self.twinkly_group.pane_maps.get(self.member["mac"])
        return {"pane_led_count":len(maps[self.index]) if maps else 0}

    async def async_turn_on(self,**kwargs):
        await self.twinkly_group.update_pane(self.member,self.index,True,kwargs)

    async def async_turn_off(self,**kwargs):
        await self.twinkly_group.update_pane(self.member,self.index,False,{})

class PhysicalGroupLight(LightEntity):
    _attr_has_entity_name=True
    _attr_name=None
    _attr_should_poll=False
    _attr_supported_features=LightEntityFeature.EFFECT
    _attr_color_mode=ColorMode.RGB
    _attr_supported_color_modes={ColorMode.RGB}

    def __init__(self,group,name):
        self.twinkly_group=group
        self.display_scheduler=None
        self._attr_unique_id="physical_group_"+group.master["uid"]
        self.entity_id="light.twinkly_"+slugify(name)
        self.show_key=self.entity_id
        self._attr_device_info=DeviceInfo(identifiers={(DOMAIN,self._attr_unique_id)},name=name,manufacturer="Twinkly")

    @property
    def is_on(self):
        return bool(self.twinkly_group.native_effect or (self.twinkly_group.active and self.twinkly_group.any_on()))

    @property
    def available(self):
        return not self.twinkly_group.error and not getattr(self.twinkly_group,"_stream_topology_changed",None)

    @property
    def effect_list(self):
        common=set.intersection(*(set(self.twinkly_group.patterns[m["mac"]]) for m in self.twinkly_group.members))
        return ["Solid",*sorted(common),*([WINDOW_CHASE] if self.twinkly_group.chase_zones else []),*([HOUSE_CHASE] if self.twinkly_group.house_zones else []),*([SLIDE_CHASE] if getattr(self.twinkly_group,"slide_zones",[]) else []),*self.twinkly_group.movies]

    @property
    def effect(self):
        if self.twinkly_group.native_effect:
            return self.twinkly_group.native_effect
        effects=set(self.twinkly_group.effects.values())
        return next(iter(effects)) if len(effects)==1 else None

    @property
    def brightness(self):
        return self.twinkly_group.native_brightness if self.twinkly_group.native_effect else round(sum(s[1] for s in self.twinkly_group.state.values())/len(self.twinkly_group.members))

    @property
    def color_mode(self):
        return ColorMode.RGB

    @property
    def rgb_color(self):
        if self.twinkly_group.native_effect:
            return None
        return self.twinkly_group.state[self.twinkly_group.master["mac"]][2][:3]

    async def async_turn_on(self,**kwargs):
        _LOGGER.info("Twinkly command entity=%s context=%s turn_on=%s", self.entity_id, getattr(getattr(self,"_context",None),"id",None), kwargs)
        scheduler=getattr(self,"display_scheduler",None)
        if (scheduler and not self.is_on and scheduler.idle()
                and scheduler.daylight_blocked(self.entity_id)
                and not scheduler.profile(self.entity_id).allow_manual_daylight):
            raise HomeAssistantError("Display blocked by outdoor daylight; adjust Display Settings to override")
        revision = scheduler.manual(self.entity_id,brightness="brightness" in kwargs) if scheduler else None
        effect=kwargs.get("effect",(self.twinkly_group.native_effect or getattr(self.twinkly_group,"last_movie",None)) if not self.twinkly_group.active and not any(k in kwargs for k in ("rgb_color","rgbw_color")) else None)
        if not effect and not kwargs and not self.twinkly_group.active and self.twinkly_group.movies and scheduler and scheduler.profile(self.entity_id).enabled:
            effect=scheduler.profile(self.entity_id).next_movie(self.twinkly_group.movies,None)
        if scheduler and effect and effect.startswith("Movie: ") and not self.twinkly_group.native_effect and "brightness" not in kwargs and scheduler.profile(self.entity_id).enabled:
            kwargs["brightness"]=round(scheduler.profile(self.entity_id).brightness(scheduler.now())*255/100)
        if effect and effect.startswith("Movie: "):
            await self.twinkly_group.play_movie(effect,kwargs.get("brightness",self.twinkly_group.native_brightness))
        else:
            if effect in CHASE_EFFECTS and not self.twinkly_group.chase_geometry(effect):
                raise HomeAssistantError("Window Chase requires all six mapped windows")
            await update_together([(self.twinkly_group,self.twinkly_group.members)],True,kwargs)
            if any(k in kwargs for k in ("effect","rgb_color","rgbw_color")):
                self.twinkly_group.last_movie=None
        if scheduler and not await scheduler.manual_on_completed(self.entity_id,revision):
            raise HomeAssistantError("Lights switched on, but automatic startup hold could not be saved")

    async def async_turn_off(self,**kwargs):
        _LOGGER.info("Twinkly command entity=%s context=%s turn_off", self.entity_id, getattr(getattr(self,"_context",None),"id",None))
        scheduler=getattr(self,"display_scheduler",None)
        if scheduler:
            scheduler.manual(self.entity_id,off=True)
        try:
            await self.twinkly_group.turn_off()
        finally:
            saved = await scheduler.save_manual_holds() if scheduler else True
        if not saved:
            raise HomeAssistantError("Lights switched off, but the hold could not be saved; automatic startup is suspended until storage is recovered")


async def async_setup_entry(hass,entry,async_add_entities):
    from . import query
    from .realtime import basic_group_members
    ctx=entry.runtime_data
    from .realtime import standalone_member
    from .discovery import (identity_record, read_identity_cache, duplicate_live_ips,
                            select_identities, report, observed_group_uid, group_record,
                            read_group_cache, select_group_records, group_report,
                            COMBINED_BUSHES, resolve_combined_bush)
    from homeassistant.helpers.storage import Store
    startup_probes = ctx.pop("startup_probes", {})
    selected=list(ctx["devices"])
    session=async_get_clientsession(hass)
    async def read(m,path,**kw):
        reply=await query(session,m["ip"],path,**kw)
        if not reply["ok"]:
            raise ValueError(f"{m['name']}: {path}: {reply.get('error')}")
        return reply["data"]
    groups=[]
    unavailable=[]
    async with ctx["lock"]:
        observations={}
        auth={}
        live={}
        observed_membership={}
        verified_groups={}
        problems={}
        retryable=set()
        storage_error=False
        identity_store=Store(hass, 1, f"{DOMAIN}.identities.{entry.entry_id}")
        try:
            stored_identities=await identity_store.async_load()
            cached=read_identity_cache(stored_identities, selected)
            cached_groups=read_group_cache(stored_identities)
        except Exception:
            storage_error=True
            cached={}
            cached_groups={}
            _LOGGER.exception("Twinkly identity cache could not be loaded")
        batch=ctx["controller_batch"]
        async def discover(m):
            ip=m["ip"]
            stage="gestalt"
            try:
                probe = startup_probes.get(ip)
                if probe is None:
                    gestalt = await read(m, "/xled/v1/gestalt")
                elif not probe.valid:
                    if probe.error == "invalid_controller":
                        stage = "identity"
                    raise ValueError(probe.reason)
                else:
                    gestalt = probe.gestalt
                stage="identity"
                # The standalone helper validates hardware fields without
                # accepting any claim about actual group membership.
                live[ip]=identity_record(standalone_member(m,gestalt,{"mode":"none"}))
                stage="authentication"
                token,expiry=await authenticate_controller(
                    lambda path,**kw:read(m,path,**kw),clock=time.monotonic)
                stage="group"
                group=(await read(m,"/xled/v1/application/group",token=token))["group"]
                uid=observed_group_uid(group)
                if isinstance(group,dict):
                    observed_membership[ip]=uid
                auth[m["ip"]]=(token,expiry)
                if uid is not None:
                    return uid,(m,gestalt,group)
                if group.get("mode")=="none":
                    member=standalone_member(m,gestalt,group)
                    return "standalone:"+member["mac"],(m,gestalt,group)
                problems[ip]=("group", "Unsupported controller group role")
                _LOGGER.warning("%s: unsupported group role %s",m["name"],group.get("mode"))
            except (ValueError,KeyError,TypeError,AttributeError,OSError,aiohttp.ClientError,asyncio.TimeoutError) as exc:
                if communication_error(exc):
                    batch.fallback()
                if stage=="gestalt" and (Group._transient_transport(exc) or
                        isinstance(exc,(asyncio.TimeoutError,aiohttp.ClientConnectionError,OSError))):
                    retryable.add(ip)
                if stage=="identity":
                    # A responding address with invalid hardware metadata must
                    # not be presented as its former cached controller.
                    cached.pop(ip,None)
                reason={"gestalt":"Controller status request failed",
                        "identity":"Controller identity or LED format invalid",
                        "authentication":"Controller authentication failed",
                        "group":"Controller group query failed"}[stage]
                problems[ip]=(stage,reason)
                _LOGGER.warning("%s: virtual light discovery skipped: %s",m["name"],exc)
        for result in await batch.run(selected,discover):
            if result is not None:
                uid,item=result
                observations.setdefault(uid,[]).append(item)
        duplicates=duplicate_live_ips(live)
        for ip in duplicates:
            problems[ip]=("identity","Duplicate live MAC address")
        identities=select_identities(selected,cached,live)
        data=await ctx["store"].async_load() or {}
        for uid,items in observations.items():
            if any(m["ip"] in duplicates for m,_,_ in items):
                for m,_,_ in items:
                    problems.setdefault(m["ip"],("group","Group contains duplicate controller identity"))
                continue
            try:
                members=[standalone_member(*items[0])] if uid.startswith("standalone:") else basic_group_members(items)
                group=Group(hass,members,ctx["lock"],query,batch)
                group.maintenance=ctx["maintenance"]
                group.ctx=ctx
                for m in members:
                    if m["ip"] in auth:
                        group.tokens[m["mac"]],group.expiry[m["mac"]]=auth[m["ip"]]
                group.load_maps(data)
                group.entities=[VirtualLight(group,m) for m in members]
                group.entities.extend(PaneLight(group,m,i) for m in members for i in range(DEFAULTS.get(" ".join(m["name"].casefold().split()),0)))
                if len(members)>1:
                    name=items[0][2].get("name")
                    if not isinstance(name,str) or not name.strip():
                        name="Front" if len(members)==15 else "Group "+uid[:8]
                    name=name.strip()
                    entity=PhysicalGroupLight(group,name)
                    entity.display_scheduler=ctx.get("display_scheduler")
                    group.entities.append(entity)
                    verified_groups[group.master["uid"]]=group_record(name,members)
                try:
                    await group.refresh_movies()
                    # Discovery is read-only; recover a playing native movie after reload.
                    if len(members)>1 and group.movies:
                        await group._reconcile_native_locked()
                except (HomeAssistantError,ValueError,KeyError,TypeError) as exc:
                    _LOGGER.warning("Movie catalogue unavailable for %s: %s",uid,exc)
                groups.append(group)
            except (ValueError,KeyError,TypeError,StopIteration) as exc:
                for m,_,_ in items:
                    problems.setdefault(m["ip"],("group","Controller group incomplete or invalid"))
                _LOGGER.warning("Virtual group %s not created: %s; discovered %s",uid,exc,[(m["name"],g.get("mode"),g.get("offset"),g.get("size"),hw.get("number_of_led")) for m,hw,g in items])
        managed={m["ip"]:m for group in groups for m in group.members}
        placeholders=set()
        for device in selected:
            ip=device["ip"]
            if ip in managed or ip not in identities:
                continue
            member=identities[ip]
            reason=problems.get(ip,("group","Controller group incomplete or unavailable"))[1]
            unavailable.append(UnavailableController(member,reason))
            unavailable.extend(UnavailableController(member,reason,i) for i in range(
                DEFAULTS.get(" ".join(member["name"].casefold().split()),0)))
            placeholders.add(ip)
        group_records=select_group_records(cached_groups,verified_groups,identities,
                                           observed_membership,name_key=slugify)
        group_placeholders=set(group_records)-set(verified_groups)
        for uid in sorted(group_placeholders):
            unavailable.append(UnavailablePhysicalGroup(uid,group_records[uid]))
        saved={"identities":identities,"groups":group_records}
        if not storage_error and stored_identities != saved:
            try:
                await identity_store.async_save(saved)
            except Exception:
                storage_error=True
                _LOGGER.exception("Twinkly identity cache could not be saved")
        ctx["discovery"]=report(selected,managed,problems,identities,live,placeholders,
                                checked_at=time.time(),storage_error=storage_error,
                                retryable=retryable)
        ctx["discovery_retry_since"]=time.monotonic()
        ctx["discovery"]["groups"]=group_report(group_records,verified_groups,
                                                observed_membership,selected,group_placeholders)
    ctx["virtual_groups"]=groups
    combined=[]
    bush_report=[]
    owners={m["ip"]:(g,m) for g in groups for m in g.members}
    for name,slug,aliases in COMBINED_BUSHES:
        status,parts=resolve_combined_bush(selected,identities,managed,aliases)
        missing=[part["name"] for part in parts if part["ip"] not in managed]
        bush_report.append({"name":name,"entity_id":"light.twinkly_"+slug,
                            "status":status,"unverified_controllers":missing,
                            "placeholder":status=="unavailable"})
        if status=="unavailable":
            unavailable.append(UnavailableCombinedBush(name,slug,
                [identities[part["ip"]] for part in parts],missing))
            continue
        if status!="managed":
            if status!="unconfigured":
                _LOGGER.warning("%s: combined bush discovery %s",name,status)
            continue
        ordered=[owners[part["ip"]] for part in parts]
        targets=[]
        for g,m in ordered:
            existing=next((members for owner,members in targets if owner is g),None)
            if existing is None:
                targets.append((g,[m]))
            else:
                existing.append(m)
        entity=CombinedBush(name,slug,targets,ordered)
        entity.load_maps(data)
        for g,_ in targets:
            # Share notifications, but add the combined entity only once.
            g.entities.append(entity)
        combined.append(entity)
    ctx["combined_bushes"]=combined
    ctx["discovery"]["combined_bushes"]=bush_report
    individual=[e for group in groups for e in group.entities if isinstance(e,(VirtualLight,PhysicalGroupLight))]
    async_add_entities(individual+combined+unavailable)
