"""Manage native movies without taking ownership of off or realtime groups."""
import asyncio
import logging
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from math import ceil, isfinite
from time import monotonic
from zoneinfo import ZoneInfo

from .display_profile import DisplayProfile
from .parallel import communication_error
from .flourish_library import DURATIONS, PALETTES, choose, zones_for

_LOGGER = logging.getLogger(__name__)
BUSY = {"preparing", "ready", "starting", "running", "stopping"}


@dataclass(frozen=True)
class _DisplayTick:
    """One display's decision context; state and group remain live references."""
    key: str
    group: object
    profile: DisplayProfile
    state: dict
    now: datetime
    clock: float
    generation: int
    revision: int
    blocked: bool
    in_hours: bool
    manual_hold: bool


class DisplayScheduler:
    def __init__(self, hass, ctx, store, *, hold_store=None):
        self.hass, self.ctx, self.store = hass, ctx, store
        self.hold_store = hold_store
        self.manual_holds = {}
        self.saved_holds = {}
        self.hold_storage_status = "ok" if hold_store is not None else "unavailable"
        self._hold_lock = asyncio.Lock()
        self.profiles = {}
        self.invalid_profiles = {}
        self.profile_storage_error = False
        self.runtime = {}
        self.task = None
        self.house_task = None
        self.house_controller = None
        self.house_stop = None
        self.house_retry_at = 0

    async def load(self):
        """Keep manual operation possible without inventing an automatic schedule."""
        self.profiles = {}
        self.invalid_profiles = {}
        self.profile_storage_error = False
        try:
            data = await self.store.async_load()
            if data is None:
                data = {}
            if not isinstance(data, dict) or any(not isinstance(key, str) for key in data):
                raise ValueError("Invalid display profile store")
        except Exception:
            self.profile_storage_error = True
            _LOGGER.exception("Cannot load Twinkly display profiles; automatic scheduling suspended")
            return
        for key, value in data.items():
            try:
                self.profiles[key] = DisplayProfile(**value)
            except (TypeError, ValueError):
                # Preserve the raw record when saving a different display.
                self.invalid_profiles[key] = value
                _LOGGER.warning("Invalid display profile; automatic scheduling suspended: %s", key)

    async def load_manual_holds(self):
        """A missing store on first install is empty; malformed data is not."""
        if self.hold_store is None:
            return
        try:
            data = await self.hold_store.async_load()
            if data is None:
                data = {}
            if not isinstance(data, dict):
                raise ValueError("Invalid manual display holds")
            holds = {}
            for key, value in data.items():
                if not isinstance(key, str) or not isinstance(value, str):
                    raise ValueError("Invalid manual display hold")
                if len(value) == 10 and date.fromisoformat(value).isoformat() == value:
                    # Legacy holds recorded only the date. Keep an active pause
                    # until the next start, without extending it on later reloads.
                    now = self.now()
                    if value >= now.date().isoformat():
                        holds[key] = self._next_display_start(key, now)
                    continue
                expiry = datetime.fromisoformat(value)
                if expiry.tzinfo is not None or expiry.isoformat(timespec="minutes") != value:
                    raise ValueError("Invalid local display hold expiry")
                holds[key] = value
        except Exception:
            self.hold_storage_status = "unreadable"
            _LOGGER.exception("Cannot load manual display holds; automatic startup suspended")
            return
        self.manual_holds = holds
        self.saved_holds = dict(data)
        self.hold_storage_status = "ok"
        if self.manual_holds_dirty:
            await self.save_manual_holds()

    def _next_display_start(self, key, now):
        """Use local wall time, including tomorrow's own weekend settings."""
        profile = self.profile(key)
        schedule = profile.schedule_for(now)
        for start in (schedule.morning_start, schedule.evening_start):
            if now.strftime("%H:%M") < start:
                return f"{now.date()}T{start}"
        tomorrow = now + timedelta(days=1)
        return f"{tomorrow.date()}T{profile.schedule_for(tomorrow).morning_start}"

    @property
    def manual_holds_dirty(self):
        return self.manual_holds != self.saved_holds

    def manual_hold_active(self, key, now=None):
        expiry = self.manual_holds.get(key)
        return bool(expiry and (now or self.now()).strftime("%Y-%m-%dT%H:%M") < expiry)

    async def save_manual_holds(self):
        """Serialize snapshots; never overwrite unreadable storage."""
        if self.hold_store is None:
            return True
        async with self._hold_lock:
            if self.hold_storage_status == "unreadable":
                return False
            # A failed save may have reached disk before raising. Even when
            # the desired state returns to the last acknowledged snapshot,
            # write it again before enabling automatic starts.
            if not self.manual_holds_dirty and self.hold_storage_status == "ok":
                return True
            snapshot = dict(self.manual_holds)
            try:
                await self.hold_store.async_save(snapshot)
            except Exception:
                self.hold_storage_status = "save_failed"
                _LOGGER.exception("Cannot save manual display holds; automatic startup suspended")
                self.notify()
                return False
            self.saved_holds = snapshot
            self.hold_storage_status = "ok"
            self.notify()
            return True

    async def manual_on_completed(self, key, revision):
        # A newer Off must win even if this On finished its physical writes.
        if self.state(key).get("manual_revision") == revision:
            self.manual_holds.pop(key, None)
            profile = self.profile(key)
            now = self.now()
            # Only successful direct On commands may keep a session in daylight.
            if profile.allow_manual_daylight and profile.permits_display(now):
                self.state(key)["manual_daylight_date"] = now.date()
        return await self.save_manual_holds()

    def groups(self):
        for group in self.ctx.get("virtual_groups", []):
            for entity in group.entities:
                if getattr(entity, "entity_id", None) and len(group.members) > 1:
                    # Only the aggregate entity, never individual windows or bushes.
                    if getattr(entity, "_attr_unique_id", "").startswith("physical_group_"):
                        yield entity.entity_id, group

    def profile_status(self, key):
        if self.profile_storage_error:
            return "storage_unreadable"
        if key in self.invalid_profiles:
            return "invalid"
        return "ok"

    def profile(self, key):
        if self.profile_status(key) != "ok":
            # No defaults that could start/stop or rotate lighting after a
            # failed load. Manual commands are still allowed.
            return DisplayProfile(enabled=False, daylight_enabled=False)
        return self.profiles.get(key, DisplayProfile())

    def startup_configuration(self):
        """Report configured policy, independently of playback and startup gates."""
        result = {}
        for key, _ in self.groups():
            status = self.profile_status(key)
            if status != "ok":
                result[key] = status
                continue
            profile = self.profile(key)
            if not profile.enabled:
                result[key] = "scheduling_disabled"
            elif not profile.auto_start:
                result[key] = "manual_start_only"
            else:
                result[key] = "automatic_start"
        return result

    def now(self):
        return datetime.now(ZoneInfo(self.hass.config.time_zone))

    def idle(self):
        show = self.ctx["show"]
        return (not self.ctx.get("unloading") and not self.ctx.get("recovery_reloading") and show.status not in BUSY and not (show.task and not show.task.done())
                and not self.ctx["maintenance"].enabled
                and not getattr(self.ctx.get("mapping"), "enabled", False))

    def state(self, key):
        return self.runtime.setdefault(key, {"next": 0, "until": 0, "override": 0,
                                             "hour": None, "mode": "off"})

    def read_lux(self, profile):
        if self.hass is None:
            return None
        sensor = self.hass.states.get(profile.daylight_sensor)
        try:
            lux = float(sensor.state)
            return lux if isfinite(lux) and lux >= 0 else None
        except (AttributeError, ValueError, TypeError):
            return None

    def startup_dark_ready(self, key, clock, blocked):
        """Require confirmed current darkness below the *on* threshold."""
        p, state = self.profile(key), self.state(key)
        if not p.daylight_enabled:
            state.pop("startup_dark_since", None)
            return True
        lux = self.read_lux(p)
        if lux is None or lux >= p.daylight_lux:
            state.pop("startup_dark_since", None)
            return False
        since = state.setdefault("startup_dark_since", clock)
        return not blocked and clock - since >= p.daylight_minutes * 60

    def daylight_blocked(self, key):
        """Keep sampling real lux even during a manual indoor session."""
        blocked = self._ambient_daylight_blocked(key)
        state = self.state(key)
        if "manual_daylight_date" not in state:
            return blocked
        profile = self.profile(key)
        now = self.now()
        if (profile.allow_manual_daylight and profile.permits_display(now)
                and state["manual_daylight_date"] == now.date()):
            return False
        state.pop("manual_daylight_date", None)
        return blocked

    def _ambient_daylight_blocked(self, key):
        p = self.profile(key)
        if not p.daylight_enabled or self.hass is None:
            self.state(key).pop("daylight_block", None)
            self.state(key).pop("daylight_candidate", None)
            self.state(key).pop("daylight_changed", None)
            return False
        lux = self.read_lux(p)
        if lux is None:
            state = self.state(key)
            state.pop("daylight_candidate", None)
            return state.get("daylight_block", False)
        state = self.state(key)
        threshold = p.daylight_lux if state.get("daylight_block", True) else (p.daylight_off_lux or p.daylight_lux)
        bright = lux >= threshold
        clock = monotonic()
        if "daylight_block" not in state:
            state["daylight_block"] = bright
        if state.get("daylight_candidate") != bright:
            state.update(daylight_candidate=bright, daylight_since=clock)
        delay = (p.daylight_off_minutes if bright else p.daylight_minutes) * 60
        dwell = (p.daylight_min_off_minutes if state["daylight_block"] else p.daylight_min_on_minutes) * 60
        if (bright != state["daylight_block"] and clock - state["daylight_since"] >= delay
                and clock - state.get("daylight_changed", float("-inf")) >= dwell):
            state.update(daylight_block=bright, daylight_changed=clock)
        return state.get("daylight_block", bright)

    def notify(self):
        callback = getattr(self, "status_callback", None)
        if callback:
            callback()

    async def configure(self, call):
        key = call.data["entity_id"]
        # Share the scheduler/show lock: build patches from the latest saved
        # profile, and do not publish new settings during an old-profile tick.
        async with self.ctx["show"]._lifecycle_lock:
            if self.ctx.get("unloading") or self.ctx.get("recovery_reloading"):
                raise ValueError("Integration is reloading or unloading; try again afterwards")
            if key not in dict(self.groups()):
                raise ValueError("Expected a discovered physical group")
            if self.profile_storage_error:
                raise ValueError("Display profile storage unreadable; restore it and reload before saving")
            previous = self.profile(key)
            profile = DisplayProfile(**{**asdict(previous), **call.data["profile"]})
            if profile == previous and key not in self.invalid_profiles:
                return
            updated = {**self.profiles, key: profile}
            invalid = {k: v for k, v in self.invalid_profiles.items() if k != key}
            # Publish only after the store acknowledges the complete update.
            await self.store.async_save({**invalid, **{k: asdict(v) for k, v in updated.items()}})
            self.profiles = updated
            self.invalid_profiles = invalid
            state = self.state(key)
            old, new = asdict(previous), asdict(profile)
            if not profile.allow_manual_daylight:
                state.pop("manual_daylight_date", None)
            if any(old[k] != new[k] for k in old if k.startswith("daylight_")):
                state.pop("daylight_candidate", None)
                state.pop("daylight_since", None)
                state.pop("startup_dark_since", None)
            if old["enabled"] != new["enabled"] or old["auto_start"] != new["auto_start"]:
                state.pop("startup_dark_since", None)
            if any(old[k] != new[k] for k in ("enabled", "auto_start", "movies", "movie_seconds",
                                               "flourish_movies", "flourish_movie_seconds")):
                state["next"] = 0
            if not profile.enabled:
                state.pop("window_shutdown_generation", None)
                state.pop("daylight_shutdown_generation", None)
                state.pop("daylight_resume", None)
                state.pop("requested_flourish", None)
                state.pop("flourish_intent", None)
                state["until"] = 0
            self.notify()

    def manual(self, key, brightness=False, off=False):
        if self.ctx.get("unloading"):
            raise ValueError("Integration is unloading; try again afterwards")
        state = self.state(key)
        revision = state["manual_revision"] = state.get("manual_revision", 0) + 1
        # Any explicit aggregate command supersedes a queued daylight transition.
        state.pop("daylight_resume", None)
        state.pop("daylight_shutdown_generation", None)
        if off:
            state.pop("manual_daylight_date", None)
            if self.hold_store is not None:
                self.manual_holds[key] = self._next_display_start(key, self.now())
            state.pop("window_shutdown_generation", None)
            state.pop("custom", None)
            state.pop("recovery_shutdown", None)
            state.pop("transport_failure_since", None)
            state.pop("requested_flourish", None)
            state.pop("flourish_intent", None)
            state.update(until=0, override=0, next=0, mode="off", communication_failures=0, retry_at=0)
        elif brightness:
            state["override"] = monotonic() + self.profile(key).override_minutes * 60
        return revision

    async def clear_brightness_override(self, call):
        """Return only the selected display's brightness to automatic control.

        This is a local intent update, not a playback command. The next normal
        scheduler tick applies it under the existing generation, lifecycle,
        daylight and communication guards. Do not force rotation, wake an off
        display, end a flourish or change the stored override duration.
        """
        if self.ctx.get("unloading"):
            raise ValueError("Integration is unloading; try again afterwards")
        key = call.data["entity_id"]
        if key not in dict(self.groups()):
            raise ValueError("Expected a discovered physical group")
        self.state(key)["override"] = 0
        self.notify()

    def _queue_flourish(self, key, group, now, requested):
        """Share display eligibility and request ownership across both paths."""
        p, state = self.profile(key), self.state(key)
        generation = group.control_generation()
        # A committed off transition must finish even when darkness
        # returns during retry backoff. Do not acknowledge a flourish
        # that the scheduler is already required to discard.
        shutting_down = (state.get("recovery_shutdown")
                         or state.get("window_shutdown_generation") == generation
                         or state.get("daylight_shutdown_generation") == generation)
        if (p.enabled and p.permits_flourish(now)
                and not shutting_down
                and not getattr(group, "_stream_topology_changed", None)
                and not getattr(group, "_stream_release_reason", None)
                and (group.native_effect or state.get("custom"))
                and not self.daylight_blocked(key)):
            state.update(until=monotonic() + p.flourish_seconds, next=0,
                         flourish_intent=object(), requested_flourish=requested)
            return True
        return False

    async def button_flourish(self, key, permitted):
        """Run only the visitor display immediately, without a full scheduler tick."""
        async with self.ctx["show"]._lifecycle_lock:
            if not self.idle() or not permitted():
                return False
            group = dict(self.groups()).get(key)
            if group is None or group.error or getattr(group, "_flourish_recovery", None):
                return False
            if not self._queue_flourish(key, group, self.now(), None):
                return False
            token = self.state(key).get("custom")
            if token is not None:
                # Keep the active stream and its restoration token. The queued
                # request will follow it through normal scheduler cleanup.
                group.acknowledge_flourish(token)
            else:
                await self._tick_group(key, group, button=True)
            self.notify()
            return True

    async def flourish(self, call=None):
        if not self.idle():
            if call:
                raise ValueError("Flourish unavailable during a show or maintenance")
            return False
        target = call.data.get("entity_id") if call else None
        now = self.now()
        requested = call.data.get("flourish") if call else None
        if requested and requested not in DURATIONS:
            raise ValueError("Unknown custom flourish")
        started = False
        for key, group in self.groups():
            if target is not None and target != key:
                continue
            if self._queue_flourish(key, group, now, requested):
                started = True
        self.notify()
        if call and not started:
            raise ValueError("Flourish unavailable: check operating hours, daylight, enabled setting, movie playback and pending shutdown")
        return started

    async def stop_flourish(self, call):
        target = call.data.get("entity_id")
        for key, group in self.groups():
            if target is None or target == key:
                state = self.state(key)
                now = self.now()
                state.update(until=0, next=0, hour=(now.date(), now.hour))
                state.pop("requested_flourish", None)
                state.pop("flourish_intent", None)
        await self.tick()
        self.notify()

    async def stop_house_flourish(self):
        """Signal the worker, await restoration, and retain failed cleanup for retry."""
        if self.house_stop is not None:
            self.house_stop.set()
        if self.house_task is not None:
            # A cancelled or failed child must not cancel the scheduler or
            # prevent the retained controller from restoring its lights.
            result, = await asyncio.gather(self.house_task, return_exceptions=True)
            self.house_task = None
            if isinstance(result, Exception):
                _LOGGER.error("House flourish worker failed: %s", result)
        if self.house_controller is not None:
            await self.house_controller.stop()
            self.house_controller = None
        self.house_stop = None
        self.house_retry_at = 0

    async def _try_stop_house_flourish(self):
        """Optional room-light cleanup must not prevent outdoor restoration."""
        if monotonic() < self.house_retry_at:
            return
        try:
            await self.stop_house_flourish()
        except Exception:
            self.house_retry_at = monotonic() + 15
            _LOGGER.exception("House flourish cleanup will retry independently")

    def start_house_flourish(self, key, group, token, name, palette, duration):
        from .house_flourish import permitted
        if (key != "light.twinkly_front" or name == "Bush chase"
                or self.house_task is not None or self.house_controller is not None
                or not permitted(self.profile(key).house_participation, self.hass.states)):
            return
        self.house_stop = asyncio.Event()
        self.house_task = self.hass.async_create_background_task(
            self.run_house_flourish(key, group, token, name, palette, duration, self.house_stop),
            "Twinkly house flourish")

    async def run_house_flourish(self, key, group, token, name, palette, duration, stop):
        from .house_flourish import permitted, room_cues, ROOMS
        from .house_lights import HouseLights
        start = monotonic()
        def allowed():
            render = getattr(group, "flourish_render", None)
            p = self.profile(key)
            return (not stop.is_set() and self.idle() and p.enabled
                    and p.permits_flourish(self.now()) and not self.daylight_blocked(key)
                    and render and render[0] is token
                    and self.state(key).get("custom") is token
                    and monotonic() < min(start + duration, self.state(key)["until"])
                    and permitted(p.house_participation, self.hass.states))
        try:
            if not allowed():
                return
            house = self.house_controller = HouseLights(self.hass)
            await house.prepare({"variant": "flourish", "targets": list(ROOMS), "sections": []},
                                brightness_pct=50, dark=False)
            if not allowed():
                return
            await house.blackout()
            previous = None
            while allowed():
                cues = room_cues(name, PALETTES[palette], monotonic()-start, duration)
                if cues != previous:
                    await house.apply(cues, brightness_pct=50)
                    previous = cues
                try:
                    await asyncio.wait_for(stop.wait(), timeout=0.25)
                except asyncio.TimeoutError:
                    pass
        except Exception:
            _LOGGER.exception("Optional house flourish failed")
        finally:
            if self.house_controller is not None:
                try:
                    await self.house_controller.stop()
                    self.house_controller = None
                except Exception:
                    _LOGGER.exception("House flourish restoration needs retry")

    def daylight_resume_ready(self, key, blocked=None):
        """Never wake a suspended display based on a missing or bright reading."""
        if (not self.idle() or self.ctx["show"].status == "error"
                or self.manual_hold_active(key)):
            return False
        p = self.profile(key)
        if not p.daylight_enabled:
            return True
        lux = self.read_lux(p)
        return (lux is not None and lux < p.daylight_lux
                and not (self.daylight_blocked(key) if blocked is None else blocked))

    def playback_diagnostics(self, key, group, clock):
        """Describe tracked playback and pending work; never query hardware."""
        state = self.runtime.get(key, {})
        generation = group.control_generation()
        pending = getattr(group, "_flourish_recovery", None)
        if getattr(group, "_stream_topology_changed", None):
            playback = "rescan_required"
        elif getattr(group, "_stream_release_reason", None):
            playback = "external_control"
        elif group.error or getattr(group, "_native_reconcile_required", False):
            playback = "uncertain"
        elif group.active:
            playback = "flourish" if getattr(group, "flourish_render", None) else "realtime"
        elif group.native_effect:
            playback = "native_movie"
        else:
            playback = "untracked"

        transition = None
        retry_at = state.get("retry_at", 0)
        if playback not in ("rescan_required", "external_control"):
            if pending and state.get("recovery_shutdown"):
                transition = "flourish_shutdown"
            elif pending:
                transition = ("flourish_restore" if self.profile(key).enabled
                              else "flourish_restore_paused")
            elif state.get("window_shutdown_generation") == generation:
                transition = "window_shutdown"
            elif state.get("daylight_shutdown_generation") == generation:
                transition = "daylight_shutdown"
            elif state.get("daylight_resume") and state["daylight_resume"][1] == generation:
                transition = "daylight_resume"
                retry_at = max(retry_at, state.get("next", 0))

        if transition == "flourish_restore_paused" or playback in ("rescan_required", "external_control"):
            retry_at = 0
        return {"tracked_mode": playback, "pending_transition": transition,
                "retry_seconds": max(0, ceil(retry_at-clock))}

    def startup_diagnostics(self, key, group, now, clock):
        """Explain startup eligibility without advancing timers or writing devices."""
        p = self.profile(key)
        state = self.runtime.get(key, {})
        pending = bool(state.get("daylight_resume"))
        source = "daylight_resume" if pending else "automatic" if p.auto_start else None
        lux = self.read_lux(p) if p.daylight_enabled else None
        since = state.get("startup_dark_since")
        remaining = (max(0, ceil(p.daylight_minutes*60 - (clock-since if since is not None else 0)))
                     if p.daylight_enabled and not pending else 0)
        retry_at = state.get("retry_at", 0)
        if pending:
            retry_at = max(retry_at, state.get("next", 0))
        retry = max(0, ceil(retry_at-clock))
        if self.ctx.get("unloading"):
            reason = "unloading"
        elif self.profile_status(key) != "ok":
            reason = "profile_invalid"
        elif not p.enabled or source is None:
            reason = "disabled"
        elif getattr(group, "_stream_topology_changed", None):
            reason = "rescan_required"
        elif getattr(group, "_stream_release_reason", None):
            reason = "external_control"
        elif group.error:
            reason = "uncertain_state"
        elif self.ctx.get("recovery_reloading"):
            reason = "reloading"
        elif self.ctx["maintenance"].enabled:
            reason = "maintenance"
        elif getattr(self.ctx.get("mapping"), "enabled", False):
            reason = "mapping"
        elif self.ctx["show"].status == "error":
            reason = "show_error"
        elif not self.idle():
            reason = "show_busy"
        elif (state.get("window_shutdown_generation") == group.control_generation()
              or state.get("daylight_shutdown_generation") == group.control_generation()
              or state.get("recovery_shutdown")):
            reason = "shutdown_pending"
        elif group.active:
            reason = "realtime_control"
        elif group.native_effect:
            reason = "already_playing"
        elif getattr(group, "_flourish_recovery", None) or state.get("recovery_shutdown"):
            reason = "recovery_pending"
        elif not pending and self.hold_storage_status != "ok":
            reason = "storage_unavailable"
        elif self.manual_hold_active(key, now):
            reason = "manual_off"
        elif not p.permits_display(now):
            reason = "outside_hours"
        elif p.daylight_enabled and lux is None:
            reason = "sensor_unavailable"
        elif p.daylight_enabled and lux >= p.daylight_lux:
            reason = "too_bright"
        elif p.daylight_enabled and state.get("daylight_block", False):
            reason = "daylight_blocked"
        elif remaining:
            reason = "confirming_darkness"
        elif retry:
            reason = "retry_wait"
        elif not pending and not p.next_movie(group.movies, None):
            reason = "no_movies"
        else:
            reason = "ready_for_preflight"
        return {"source": source, "reason": reason, "lux": lux,
                "darkness_remaining_seconds": remaining if reason == "confirming_darkness" else 0,
                "retry_seconds": retry if reason == "retry_wait" else 0,
                "last_automatic_activation": dict(state["last_automatic_activation"])
                if "last_automatic_activation" in state else None}

    def record_automatic_activation(self, state, source, movie):
        """Record a successful scheduler-owned activation for this runtime."""
        state["last_automatic_activation"] = {
            "source": source, "completed_at": self.now().isoformat(), "movie": movie,
        }

    def startup_requested(self, key, revision):
        now = self.now()
        p, state = self.profile(key), self.state(key)
        return (p.enabled and p.auto_start and p.permits_display(now)
                and self.hold_storage_status == "ok"
                and not self.manual_hold_active(key, now)
                and state.get("manual_revision", 0) == revision
                and self.idle() and self.ctx["show"].status != "error"
                and self.startup_dark_ready(key, monotonic(), self.daylight_blocked(key)))

    async def start_if_scheduled(self, key, group, p, state, generation, clock):
        """Only called for an off, non-streaming, healthy managed group."""
        if not p.enabled or not p.auto_start:
            return False
        revision = state.get("manual_revision", 0)
        if not self.startup_requested(key, revision):
            return False
        if clock < state.get("retry_at", 0):
            return True
        movie = p.next_movie(group.movies, None)
        if not movie:
            state.update(mode="waiting_movies", retry_at=clock+60)
            return True
        requested_time = self.now()
        requested_day = requested_time.date()
        level = round(p.brightness(requested_time)*255/100)

        def still_requested():
            current = self.now()
            return (current.date() == requested_day
                    and round(p.brightness(current)*255/100) == level
                    and self.startup_requested(key, revision))
        try:
            applied = await group.scheduled_start(
                movie, level,
                expected_generation=generation,
                still_requested=still_requested)
        except Exception as exc:
            _LOGGER.exception("Scheduled startup failed for %s", key)
            if state.get("manual_revision", 0) == revision:
                state["mode"] = "startup_pending"
                self.record_failure(group, state, exc)
            return True
        if not still_requested():
            return True
        if applied:
            state.pop("transport_failure_since", None)
            state.update(mode="normal", next=monotonic()+p.movie_seconds,
                         retry_at=0, communication_failures=0)
            self.record_automatic_activation(state, "automatic", movie)
        else:
            # External playback or superseded ownership: no writes, and do not
            # query the controller every five seconds.
            state.update(mode="startup_waiting", retry_at=monotonic()+60)
        return True

    async def tick(self):
        show = self.ctx["show"]
        # Serialize with preparation/start/stop, but never hold the lock across sleeps.
        async with show._lifecycle_lock:
            if not self.idle():
                # Do not count time spent without observing darkness while
                # a show, maintenance or mapping session owns the display.
                for key, _ in self.groups():
                    self.state(key).pop("startup_dark_since", None)
                await self.stop_house_flourish()
                return
            if ((self.house_task is not None and self.house_task.done())
                    or (self.house_task is None and self.house_controller is not None)):
                await self._try_stop_house_flourish()
            for key, group in self.groups():
                if await self._tick_group(key, group):
                    return

    async def _tick_group(self, key, group, *, button=False):
        """Handle one display; return True only to stop the complete tick."""
        # A slow preceding display must not carry an outdated wall-clock
        # decision across the next display's end time.
        now, clock = self.now(), monotonic()
        p, state = self.profile(key), self.state(key)
        generation = group.control_generation()
        revision = state.get("manual_revision", 0)
        topology_changed = getattr(group, "_stream_topology_changed", None)
        released = getattr(group, "_stream_release_reason", None)
        if topology_changed or released:
            # Group has relinquished physical ownership. No automatic
            # action, including cleanup, may address stale hardware.
            for field in ("daylight_resume", "window_shutdown_generation",
                          "daylight_shutdown_generation", "recovery_shutdown", "custom", "custom_end",
                          "custom_previous_level", "flourish_intent",
                          "requested_flourish", "transport_failure_since",
                          "startup_dark_since"):
                state.pop(field, None)
            state.update(mode="rescan_required" if topology_changed else "external_control",
                         until=0, next=0, override=0, retry_at=0)
            if key == "light.twinkly_front":
                await self._try_stop_house_flourish()
            return
        in_hours = p.permits_display(now)
        today = now.date()
        if state.get("schedule_date", today) != today:
            # Never carry yesterday's daylight-resume or flourish request
            # into a different day's schedule, even after a paused tick.
            state.pop("daylight_resume", None)
            state.pop("flourish_intent", None)
            state.pop("requested_flourish", None)
            state["until"] = 0
        state["schedule_date"] = today
        if not group.native_effect and not group.active:
            state.pop("manual_daylight_date", None)
        blocked = self.daylight_blocked(key)
        if p.enabled and p.auto_start:
            self.startup_dark_ready(key, clock, blocked)
        else:
            # Do not credit time when automatic startup was disabled.
            state.pop("startup_dark_since", None)
        outside_hours = p.enabled and not in_hours
        shutdown_generation = state.get("window_shutdown_generation")
        if (shutdown_generation is not None
                and (shutdown_generation != generation or not p.enabled
                     or group.active or not group.native_effect)):
            state.pop("window_shutdown_generation", None)
            shutdown_generation = None
        daylight_generation = state.get("daylight_shutdown_generation")
        if (daylight_generation is not None
                and (daylight_generation != generation or not p.enabled
                     or group.active or not group.native_effect)):
            state.pop("daylight_shutdown_generation", None)
            state.pop("daylight_resume", None)
            daylight_generation = None
        manual_hold = self.manual_hold_active(key, now)
        if manual_hold:
            state.pop("daylight_resume", None)
        if not in_hours:
            # A blocked or unavailable display must not retain a
            # daylight resume across the overnight boundary.
            state.pop("daylight_resume", None)
            state.pop("requested_flourish", None)
            state.pop("flourish_intent", None)
            state["until"] = 0
        render = getattr(group, "flourish_render", None)
        pending = getattr(group, "_flourish_recovery", None)
        tick = _DisplayTick(key, group, p, state, now, clock, generation,
                            revision, blocked, in_hours, manual_hold)
        if pending:
            await self._recover_pending_flourish(tick, pending)
            return
        state.pop("recovery_shutdown", None)
        token = state.get("custom")
        if token is not None:
            await self._finish_custom_flourish(tick, token, render)
            return
        if (p.enabled and group.native_effect and not group.active
                and (blocked or outside_hours or shutdown_generation is not None
                     or daylight_generation is not None)):
            await self._shutdown_native(tick, shutdown_generation, daylight_generation)
            return
        if await self._resume_daylight_movie(tick):
            return
        if (not group.native_effect and not group.active and not group.error
                and await self.start_if_scheduled(key, group, p, state, generation, clock)):
            return
        if not p.enabled or not group.native_effect or group.active or group.error:
            state.update(until=0, next=0, mode="daylight" if blocked and in_hours else "off")
            return
        if not self.idle():
            return True
        await self._rotate_native(tick, button=button)

    async def _resume_daylight_movie(self, tick):
        """Return whether a suspended movie owns this display's next decision."""
        key, group, p, state = tick.key, tick.group, tick.profile, tick.state
        now, clock = tick.now, tick.clock
        today = now.date()
        blocked, in_hours = tick.blocked, tick.in_hours
        if not p.enabled or group.active or group.native_effect:
            state.pop("daylight_resume", None)
        if in_hours and state.get("daylight_resume") and (blocked or group.error):
            # The owned resume is still pending. Do not fall through to the
            # generic off branch, which resets the movie/retry deadline.
            state.update(until=0, mode="daylight" if blocked else "off")
            return True
        if (not blocked and p.enabled and not group.native_effect and not group.active
                and not group.error and state.get("daylight_resume")):
            # Only resume a movie that this scheduler suspended, and only
            # within the normal display day. Never revive an overnight shutdown.
            resume = state["daylight_resume"]
            movie, suspended_generation = resume
            if in_hours:
                if (clock < max(state["next"], state.get("retry_at", 0))
                        or not self.daylight_resume_ready(key, blocked)):
                    # Keep ownership of the suspended movie; an invalid
                    # lux sample must neither restart it nor discard it.
                    return True
                level = round(p.brightness(now)*255/100)

                def resume_requested():
                    current = self.now()
                    return (state.get("daylight_resume") is resume
                            and current.date() == today and p.permits_display(current)
                            and round(p.brightness(current)*255/100) == level
                            and self.daylight_resume_ready(key))
                try:
                    applied = await group.resume_movie(movie, level,
                                                       expected_generation=suspended_generation,
                                                       still_requested=resume_requested)
                except Exception as exc:
                    _LOGGER.exception("Daylight movie resume failed for %s", key)
                    if state.get("daylight_resume") is resume:
                        # A failed activation may have claimed control.
                        # Retain only this attempt, never a manual off.
                        state["daylight_resume"] = (movie, group.control_generation())
                        self.record_failure(group, state, exc)
                        # Keep the existing one-minute minimum, then apply the
                        # ordinary bounded backoff to repeated failures.
                        retry = max(state["retry_at"], monotonic()+60)
                        state.update(next=retry, retry_at=retry,
                                     mode="daylight")
                    return True
                if state.get("daylight_resume") is not resume:
                    return True
                if applied is False and not resume_requested():
                    # Conditions may change during read-only preflight.
                    # The next tick re-evaluates this same intent.
                    return True
                state.pop("daylight_resume", None)
                if applied:
                    state.pop("transport_failure_since", None)
                    state.update(mode="normal", next=monotonic()+p.movie_seconds,
                                 retry_at=0, communication_failures=0)
                    self.record_automatic_activation(state, "daylight_resume", movie)
                return True
            state.pop("daylight_resume", None)
        return False

    def _keep_queued_flourish(self, tick):
        """Retain an unconsumed explicit request only while it is still valid."""
        state = tick.state
        # The marker is consumed before begin_flourish. Its presence during
        # cleanup therefore identifies a newer request, including a generic
        # request whose value is None. Recovery never extends its deadline.
        if "requested_flourish" not in state:
            return False
        if (monotonic() < state["until"] and tick.profile.enabled
                and tick.profile.permits_flourish(self.now())
                and not state.get("recovery_shutdown")
                and not self.daylight_blocked(tick.key)):
            return True
        state.pop("requested_flourish", None)
        state.pop("flourish_intent", None)
        state["until"] = 0
        return False

    async def _recover_pending_flourish(self, tick, pending):
        """Resolve the prior stream before any new playback decision."""
        key, group, p, state = tick.key, tick.group, tick.profile, tick.state
        now, clock = tick.now, tick.clock
        generation, revision = tick.generation, tick.revision
        blocked, in_hours, manual_hold = tick.blocked, tick.in_hours, tick.manual_hold
        today = now.date()
        state.update(custom=None, mode="recovering")
        if not self._keep_queued_flourish(tick):
            state["until"] = 0
        if not p.enabled and not state.get("recovery_shutdown"):
            # Disabled means no new physical writes. Keep the
            # exact pending intent until explicitly superseded or
            # scheduling is re-enabled, rather than losing it.
            state["mode"] = "recovery_paused"
            return
        if blocked or not in_hours or state.get("recovery_shutdown"):
            # Once an off transition starts, finish it even if the
            # daylight signal changes while a controller is offline.
            if (not state.get("recovery_shutdown") and blocked and in_hours
                    and p.enabled and not manual_hold):
                state["daylight_resume"] = (pending[0], generation)
            if not in_hours or not p.enabled:
                state.pop("daylight_resume", None)
            state["recovery_shutdown"] = True
            self._keep_queued_flourish(tick)
            if clock < state.get("retry_at", 0):
                return
            try:
                applied = await group.native_off(expected_recovery=pending)
            except Exception as exc:
                _LOGGER.exception("Could not switch off recovering display %s", key)
                if state.get("manual_revision", 0) == revision:
                    self._keep_queued_flourish(tick)
                    self.record_failure(group, state, exc)
                return
            if state.get("manual_revision", 0) != revision:
                return
            self._keep_queued_flourish(tick)
            state.pop("recovery_shutdown", None)
            state.pop("transport_failure_since", None)
            if applied is False:
                state.pop("daylight_resume", None)
            elif state.get("daylight_resume"):
                state["daylight_resume"] = (state["daylight_resume"][0], group.control_generation())
            state.update(mode="daylight" if blocked and in_hours else "off", next=0,
                         communication_failures=0, retry_at=0)
            if not in_hours:
                state["override"] = 0
            return
        if clock < state.get("retry_at", 0):
            return
        override_deadline = state["override"]
        overridden = clock < override_deadline
        level = pending[1] if overridden else round(p.brightness(now)*255/100)

        def recovery_requested():
            current = self.now()
            return (state.get("manual_revision", 0) == revision
                    and getattr(group, "_flourish_recovery", None) is pending
                    and not state.get("recovery_shutdown")
                    and self.idle() and current.date() == today
                    and p.permits_display(current)
                    and not self.daylight_blocked(key)
                    and state["override"] == override_deadline
                    and (monotonic() < override_deadline) == overridden
                    and (overridden or round(p.brightness(current)*255/100) == level))

        try:
            applied = await group.recover_flourish(level, expected_recovery=pending,
                                                   still_requested=recovery_requested)
        except Exception as exc:
            _LOGGER.exception("Native movie recovery failed for %s", key)
            if state.get("manual_revision", 0) == revision:
                self.record_failure(group, state, exc)
        else:
            if applied is False or state.get("manual_revision", 0) != revision:
                return
            state.pop("transport_failure_since", None)
            state.update(mode="normal",
                          next=0 if self._keep_queued_flourish(tick) else monotonic()+p.movie_seconds,
                         communication_failures=0, retry_at=0)
        return

    async def _finish_custom_flourish(self, tick, token, render):
        """End an owned active flourish without losing its cleanup intent."""
        key, group, p, state = tick.key, tick.group, tick.profile, tick.state
        now, clock = tick.now, tick.clock
        generation, revision = tick.generation, tick.revision
        blocked, in_hours = tick.blocked, tick.in_hours
        outside_hours = p.enabled and not in_hours
        if not render or render[0] is not token:
            state.update(custom=None, next=0)
            if not self._keep_queued_flourish(tick):
                state["until"] = 0
            return
        if blocked or outside_hours or not p.enabled or not p.permits_flourish(now) or not group.active or group.error or clock >= min(state["custom_end"], state["until"]):
            def still_owns_flourish():
                return (state.get("manual_revision", 0) == revision
                        and state.get("custom") is token
                        and group.control_generation() == generation
                        and getattr(group, "flourish_render", None) is render)
            if key == "light.twinkly_front":
                await self._try_stop_house_flourish()
            # House restoration can take time. A manual command may
            # have replaced the token, or the display may have closed.
            if not still_owns_flourish():
                return
            now, clock = self.now(), monotonic()
            in_hours = p.permits_display(now)
            blocked = self.daylight_blocked(key)
            outside_hours = p.enabled and not in_hours
            override_deadline = state["override"]
            overridden = clock < override_deadline
            level = state["custom_previous_level"] if overridden else round(p.brightness(now)*255/100)
            restore_day = now.date()

            def restore_requested():
                # The wire method consumes its render token before
                # master validation; do not require that render to
                # remain present during the restoration preflight.
                current = self.now()
                return (state.get("manual_revision", 0) == revision
                        and state.get("custom") is token
                        and group.control_generation() == generation
                        and self.idle() and current.date() == restore_day
                        and (not p.enabled or p.permits_display(current))
                        and not self.daylight_blocked(key)
                        and state["override"] == override_deadline
                        and (monotonic() < override_deadline) == overridden
                        and (overridden or round(p.brightness(current)*255/100) == level))

            shut_down = blocked or outside_hours
            if shut_down:
                state["recovery_shutdown"] = True
                if blocked and in_hours and not self.manual_hold_active(key, now):
                    state["daylight_resume"] = (render[-1][0], generation)
            try:
                if shut_down:
                    ended = await group.end_flourish(token, level, restore=False, retry_off=True,
                                                     still_requested=still_owns_flourish)
                else:
                    ended = await group.end_flourish(token, level, restore=True,
                                                     still_requested=still_owns_flourish,
                                                     restore_requested=restore_requested)
            except Exception as exc:
                _LOGGER.exception("Custom flourish cleanup failed for %s", key)
                if state.get("manual_revision", 0) == revision:
                    state["custom"] = None
                    if not self._keep_queued_flourish(tick):
                        state["until"] = 0
                    self.record_failure(group, state, exc)
                return
            if state.get("manual_revision", 0) != revision:
                return
            queued = self._keep_queued_flourish(tick)
            state.pop("recovery_shutdown", None)
            if ended is False:
                if still_owns_flourish():
                    # The controller has not consumed this token.
                    # Re-evaluate its cleanup on the next tick.
                    return
                state.pop("daylight_resume", None)
                state.update(custom=None, next=0)
                if not queued:
                    state["until"] = 0
                if getattr(group, "_flourish_recovery", None):
                    # The stream was detached but playback was
                    # not restored. The pending recovery branch
                    # now owns the next safe decision.
                    state["mode"] = "recovering"
                return
            state.update(custom=None, next=0 if queued else clock+p.flourish_movie_seconds,
                         mode="daylight" if blocked and in_hours else "off" if shut_down else "normal")
            if shut_down:
                state["until"] = 0
                if not in_hours:
                    state.update(override=0, next=0)
                if state.get("daylight_resume"):
                    state["daylight_resume"] = (state["daylight_resume"][0], group.control_generation())
        else:
            state["mode"] = "flourish"
        return

    async def _shutdown_native(self, tick, shutdown_generation, daylight_generation):
        """Finish the owned native-off transition, even across retry boundaries."""
        key, group, p, state = tick.key, tick.group, tick.profile, tick.state
        clock = tick.clock
        generation, revision = tick.generation, tick.revision
        outside_hours = p.enabled and not tick.in_hours
        manual_hold = tick.manual_hold
        # A failed off write is uncertain. Finish the same owned
        # transition even if the lux signal changes during backoff.
        # A nightly cutoff never grants permission to resume.
        window_shutdown = outside_hours or shutdown_generation is not None
        if window_shutdown:
            state["window_shutdown_generation"] = generation
            state.pop("daylight_shutdown_generation", None)
            state.pop("daylight_resume", None)
        elif daylight_generation is None:
            state["daylight_shutdown_generation"] = generation
            if not manual_hold:
                state["daylight_resume"] = (group.native_effect, generation)
        # Discard the old flourish intent before waiting on controller I/O,
        # including failed or superseded off writes. Admission above rejects
        # new requests until this owned transition is complete.
        state.pop("requested_flourish", None)
        state.pop("flourish_intent", None)
        state["until"] = 0
        if clock < state.get("retry_at", 0):
            state["mode"] = "shutdown_pending"
            return
        try:
            applied = await group.native_off(expected_generation=generation)
        except Exception as exc:
            _LOGGER.exception("Scheduled display shutdown failed for %s", key)
            if state.get("manual_revision", 0) == revision:
                state["mode"] = "shutdown_pending"
                self.record_failure(group, state, exc)
            return
        if state.get("manual_revision", 0) != revision:
            return
        state.pop("window_shutdown_generation", None)
        state.pop("daylight_shutdown_generation", None)
        if applied is False:
            state.pop("daylight_resume", None)
            return
        if state.get("daylight_resume"):
            state["daylight_resume"] = (state["daylight_resume"][0], group.control_generation())
        state.pop("transport_failure_since", None)
        state.update(until=0, next=0, mode="off" if window_shutdown else "daylight",
                     retry_at=0, communication_failures=0)
        if window_shutdown:
            state["override"] = 0
        return

    async def _rotate_native(self, tick, *, button=False):
        """Update normal native playback or begin the requested flourish."""
        key, group, p, state = tick.key, tick.group, tick.profile, tick.state
        now, clock = tick.now, tick.clock
        generation, revision = tick.generation, tick.revision
        today = now.date()
        hour = (now.date(), now.hour)
        if p.hourly_flourish and p.permits_flourish(now) and state["hour"] != hour:
            state["hour"] = hour
            if now.minute == 0 and clock >= state["until"]:
                state.update(until=clock + p.hourly_seconds, next=0,
                             flourish_intent=object())
                state.pop("requested_flourish", None)
        exciting = clock < state["until"] and p.permits_flourish(now)
        deadline = state["until"]
        intent = state.get("flourish_intent")

        def same_intent():
            return (state.get("manual_revision", 0) == revision
                    and state.get("flourish_intent") is intent
                    and state["until"] == deadline)

        def still_flourishing():
            current_time = self.now()
            return (same_intent() and monotonic() < deadline
                    and self.idle() and current_time.date() == today
                    and p.permits_flourish(current_time)
                    and not self.daylight_blocked(key))

        mode = "flourish" if exciting else "normal"
        if exciting and clock >= max(state["next"], state.get("retry_at", 0)) and hasattr(group, "begin_flourish"):
            options = {name: zones_for(group, name) for name in p.custom_flourishes}
            options = {name: zones for name, zones in options.items() if zones}
            requested = state.pop("requested_flourish", None)
            name = requested if requested in options else choose(options, state.get("last_flourish"))
            if name:
                palette = choose(p.palettes or tuple(PALETTES), state.get("last_palette"))
                duration = min(DURATIONS[name], state["until"]-clock)
                previous_level = group.native_brightness
                try:
                    token = await group.begin_flourish(
                        group.native_effect, name, options[name], PALETTES[palette],
                        duration, round(p.flourish_brightness*255/100),
                        expected_generation=generation, still_requested=still_flourishing,
                        button=button,
                    )
                except Exception as exc:
                    _LOGGER.exception("Custom flourish failed for %s", key)
                    # An older failed start must not reintroduce a retry
                    # after a manual command or replacement flourish.
                    if same_intent():
                        state.update(until=0, next=monotonic()+60)
                        self.record_failure(group, state, exc)
                    return
                if token is not None:
                    # If Stop or a replacement arrived during the writes,
                    # retain cleanup ownership but do not start house lights.
                    current_request = still_flourishing()
                    state.update(custom=token,
                                 custom_end=monotonic()+duration if current_request else monotonic(),
                                 custom_previous_level=previous_level,
                                 last_flourish=name, last_palette=palette, mode="flourish")
                    if current_request:
                        self.start_house_flourish(key, group, token, name, palette, duration)
                    return
                if not still_flourishing():
                    return
        if clock < state.get("retry_at", 0):
            return
        changed = mode != state["mode"]
        current = group.native_effect
        effect = current
        if changed or clock >= state["next"]:
            effect = p.next_movie(group.movies, current, exciting) or current
        level = (p.flourish_brightness if exciting else p.brightness(now))
        override_deadline = state["override"]
        overridden = not exciting and clock < override_deadline
        brightness = group.native_brightness if overridden else round(level * 255 / 100)

        def still_normal():
            current_time = self.now()
            current_clock = monotonic()
            return (same_intent() and self.idle() and current_time.date() == today
                    and p.permits_display(current_time)
                    and not self.daylight_blocked(key)
                    and state["override"] == override_deadline
                    and (current_clock < override_deadline) == overridden
                    and (overridden or round(p.brightness(current_time)*255/100) == brightness))

        still_requested = still_flourishing if exciting else still_normal
        try:
            # Recheck after acquiring the controller lock and after
            # read-only movie preflight, including ordinary rotations.
            applied = await group.scheduled_movie(current, effect, brightness,
                                                  expected_generation=generation,
                                                  still_requested=still_requested)
            if not still_requested():
                # A newer command or boundary owns the next decision.
                return
            if applied or not getattr(group, "_native_reconcile_required", False):
                state.pop("transport_failure_since", None)
                state.update(retry_at=0, communication_failures=0)
            if applied:
                if changed or clock >= state["next"]:
                    state["next"] = clock + (p.flourish_movie_seconds if exciting else p.movie_seconds)
                state["mode"] = mode
        except Exception as exc:
            _LOGGER.exception("Display scheduler failed for %s", key)
            if same_intent():
                self.record_failure(group, state, exc)

    @staticmethod
    def record_failure(group, state, exc):
        # Batch fallback also includes authentication and malformed responses.
        # Only the group's transport classification may authorize a reload.
        transport_error = getattr(group, "_transient_transport", communication_error)
        if transport_error(exc):
            state.setdefault("transport_failure_since", monotonic())
        else:
            state.pop("transport_failure_since", None)
        failures = state.get("communication_failures", 0) + 1
        state.update(communication_failures=failures,
                     retry_at=monotonic()+min(300, 15*2**min(failures-1, 5)))

    async def run(self):
        while True:
            try:
                await self.tick()
                if self.ctx.get("recovery"):
                    self.ctx["recovery"].consider()
            except Exception:
                _LOGGER.exception("Display scheduler tick failed")
            self.notify()
            await asyncio.sleep(5)

    def start(self):
        if self.ctx.get("unloading") or (self.task is not None and not self.task.done()):
            return
        self.task = self.hass.async_create_background_task(self.run(), "Twinkly display scheduler")

    async def close(self):
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
            self.task = None
        await self.stop_house_flourish()

    async def flush_manual_holds(self):
        """Wait for any in-flight hold save, and resolve uncertain persistence."""
        if self.manual_holds_dirty or self.hold_storage_status == "save_failed":
            if not await self.save_manual_holds():
                raise RuntimeError("Manual display holds have not been saved")
        else:
            # A save may already be in flight, with the desired state changed
            # back to the last acknowledged snapshot during that write.
            async with self._hold_lock:
                pass
            if self.manual_holds_dirty or self.hold_storage_status == "save_failed":
                if not await self.save_manual_holds():
                    raise RuntimeError("Manual display holds have not been saved")
