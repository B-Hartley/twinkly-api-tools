import ast
import importlib.util
import base64
import os
import asyncio
import time
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

source=Path(__file__).resolve().parents[1]/"custom_components/twinkly_area_state/light.py"
spec=importlib.util.spec_from_file_location("shutdown_parallel",source.with_name("parallel.py"))
parallel=importlib.util.module_from_spec(spec)
spec.loader.exec_module(parallel)
auth_spec=importlib.util.spec_from_file_location("shutdown_auth",source.with_name("controller_auth.py"))
auth=importlib.util.module_from_spec(auth_spec)
auth_spec.loader.exec_module(auth)
rt_spec=importlib.util.spec_from_file_location("shutdown_rt",source.with_name("realtime.py"))
rt=importlib.util.module_from_spec(rt_spec)
rt_spec.loader.exec_module(rt)
discovery_spec=importlib.util.spec_from_file_location("shutdown_discovery",source.with_name("discovery.py"))
discovery=importlib.util.module_from_spec(discovery_spec)
discovery_spec.loader.exec_module(discovery)
tree=ast.parse(source.read_text(encoding="utf-8"))
nodes=[n for n in tree.body if getattr(n,"name",None) in ("Group","update_together")]
ns={"asyncio":asyncio,"base64":base64,"os":os,"HomeAssistantError":RuntimeError,"_LOGGER":Mock(),"time":time,"WINDOW_CHASE":"Window Chase","HOUSE_CHASE":"House and Garden Chase","SLIDE_CHASE":"Bush and Window Chase V2","CHASE_EFFECTS":("Window Chase","House and Garden Chase","Bush and Window Chase V2")}
exec(compile(ast.Module(body=nodes,type_ignores=[]),str(source),"exec"),ns)
ns.update({"communication_error":parallel.communication_error,"MODE":"/xled/v1/led/mode",
           "authenticate_controller":auth.authenticate_controller,
           "standalone_member":rt.standalone_member,"observed_group_uid":discovery.observed_group_uid,
           "MOVING_SPIRALS":rt.MOVING_SPIRALS})
Group=ns["Group"]
update=ns["update_together"]

def group(two=False):
    g=Group.__new__(Group)
    g._batch=parallel.ControllerBatch()
    g.members=[{"mac":"a","name":"A","role":"master" if two else "none"}]+([{"mac":"b","name":"B","role":"slave"}] if two else [])
    g.master=g.members[0]
    g.lock=asyncio.Lock()
    g.state={m["mac"]:(True,255,(255,0,0,0)) for m in g.members}
    g.effects={m["mac"]:"Solid" for m in g.members}
    g.patterns={m["mac"]:{} for m in g.members}
    g.pane_maps={"a":[[0],[1]]}
    g.pane_states={}
    g.pane_effects={}
    g.pane_patterns={}
    g.pane_geometry={}
    g.pane_overrides=set()
    g.combined_selected=set()
    g.combined_geometry={}
    g.chase_started=0.0
    g.chase_zones=[]
    g.house_zones=[]
    g.active=True
    g.error=False
    g.task=Mock()
    g.tokens={}
    g.expiry={}
    g.login=AsyncMock()
    g.mode=AsyncMock()
    g.member_mode=AsyncMock()
    g.black_frames=AsyncMock()
    g.send=AsyncMock()
    g.notify=Mock()
    return g

class PrepareResilienceTests(unittest.IsolatedAsyncioTestCase):
    def make_group(self):
        g=group()
        g.master["ip"]="127.0.0.1"
        g.session=object()
        g.tokens={"a":"token"}
        g._prepare_resilience=True
        return g

    async def test_prepare_get_recovers_and_reduces_concurrency(self):
        g=self.make_group()
        g.query=AsyncMock(side_effect=[
            {"ok":False,"error":"TimeoutError (response body):"},
            {"ok":False,"error":"HTTP 503"},
            {"ok":True,"data":{"mode":"off"}}])
        self.assertEqual(await g.call(g.master,"/mode"),{"mode":"off"})
        self.assertEqual(g.query.await_count,3)
        self.assertEqual(g._batch.limit,1)

    async def test_live_get_and_post_are_not_blindly_retried(self):
        g=self.make_group()
        g.query=AsyncMock(return_value={"ok":False,"error":"TimeoutError:"})
        with self.assertRaisesRegex(RuntimeError,"TimeoutError"):
            await g.call(g.master,"/mode",method="POST")
        self.assertEqual(g.query.await_count,1)
        g._prepare_resilience=False
        with self.assertRaisesRegex(RuntimeError,"TimeoutError"):
            await g.call(g.master,"/mode")
        self.assertEqual(g.query.await_count,2)

    async def test_prepare_write_confirmed_by_readback_without_replay(self):
        g=self.make_group()
        g.call=AsyncMock(side_effect=[RuntimeError("TimeoutError:"),{"mode":"off"}])
        await g._absolute_write(g.master,ns["MODE"],{"mode":"off"})
        self.assertEqual(g.call.await_count,2)
        self.assertEqual(g.call.await_args_list[0].kwargs["method"],"POST")
        self.assertNotIn("method",g.call.await_args_list[1].kwargs)

    async def test_prepare_brightness_replays_only_after_confirmed_mismatch(self):
        g=self.make_group()
        g.call=AsyncMock(side_effect=[RuntimeError("TimeoutError:"),
            {"mode":"enabled","type":"A","value":40},{"code":1000}])
        await g._absolute_write(g.master,"/xled/v1/led/out/brightness",
                                {"mode":"enabled","type":"A","value":100})
        self.assertEqual(g.call.await_count,3)
        self.assertEqual(g.call.await_args_list[2].kwargs["method"],"POST")

    async def test_unverified_write_is_not_replayed(self):
        g=self.make_group()
        g.call=AsyncMock(side_effect=[RuntimeError("TimeoutError:"),RuntimeError("TimeoutError:")])
        with self.assertRaisesRegex(RuntimeError,"readback failed"):
            await g._absolute_write(g.master,ns["MODE"],{"mode":"off"})
        self.assertEqual(g.call.await_count,2)


class ShutdownTests(unittest.IsolatedAsyncioTestCase):
    async def test_last_pane_stops(self):
        g=group()
        task=g.task
        await g.update_pane(g.master,0,False,{})
        g.member_mode.assert_not_awaited()
        self.assertTrue(g.active)
        await g.update_pane(g.master,1,False,{})
        self.assertEqual(g.member_mode.await_count,len(g.members))
        for m in g.members:
            g.member_mode.assert_any_await(m,"off")
        task.cancel.assert_called_once()
        self.assertFalse(g.active)
        self.assertFalse(g.any_on())
        self.assertEqual(g.send.await_count,1)

    async def test_group_keeps_other_member_running(self):
        g=group(True)
        await update([(g,[g.members[0]])],False,{})
        self.assertTrue(g.active)
        g.member_mode.assert_not_awaited()
        await update([(g,[g.members[1]])],False,{})
        self.assertEqual(g.member_mode.await_count,len(g.members))
        for m in g.members:
            g.member_mode.assert_any_await(m,"off")
        self.assertFalse(g.active)
        g.black_frames.assert_awaited_once_with(1)
        self.assertEqual(g.login.await_count,2)

    async def test_off_failure_does_not_restart(self):
        g=group()
        task=g.task
        g.member_mode.side_effect=RuntimeError("offline")
        with self.assertRaises(RuntimeError):
            await update([(g,g.members)],False,{})
        self.assertFalse(g.active)
        self.assertTrue(g.error)
        task.cancel.assert_called_once()
        g.send.assert_not_awaited()
        g.member_mode.side_effect=None
        await update([(g,g.members)],False,{})
        self.assertFalse(g.error)

    async def test_combined_standalone_halves(self):
        a,b=group(),group()
        b.lock=a.lock
        await update([(a,a.members),(b,b.members)],False,{},combined=True)
        for g in (a,b):
            self.assertFalse(g.active)
            g.member_mode.assert_awaited_once_with(g.master,"off")
            g.black_frames.assert_not_awaited()

    async def test_bush_effects_independent(self):
        g=group()
        g.pane_patterns={("a",0):{"Static rainbow":b"abc"},("a",1):{"Rising spiral":None}}
        await g.update_pane(g.master,0,True,{"effect":"Static rainbow"})
        await g.update_pane(g.master,1,True,{"effect":"Rising spiral"})
        self.assertEqual(g.pane_effects,{("a",0):"Static rainbow",("a",1):"Rising spiral"})
        await g.update_pane(g.master,0,False,{})
        self.assertTrue(g.active)
        self.assertTrue(g.pane_states[("a",1)][0])
        await g.update_pane(g.master,1,False,{})
        self.assertFalse(g.active)

    async def test_music_reclaims_conservatory_and_checks_followers(self):
        for active in (False,True):
            g=group(True)
            g.active=active
            g.prepare_start=AsyncMock(return_value="movie")
            g.activate_start=AsyncMock()
            g.start_stream_worker=Mock()
            g.validate=AsyncMock()
            g.authenticated_read=AsyncMock(return_value={"mode":"rt"})
            for key in g.patterns:
                g.patterns[key]["Music spectrum"]=True
            await update([(g,g.members)],True,{"effect":"Music spectrum"})
            self.assertEqual([c.args[0] for c in g.mode.await_args_list],["off","rt"])
            self.assertEqual(g.authenticated_read.await_count,2)
            g.active=True
            await update([(g,g.members)],True,{"brightness":64})
            self.assertEqual(g.mode.await_count,2)

    async def test_music_rejects_follower_still_playing_movie(self):
        g=group(True)
        g.validate=AsyncMock()
        g.authenticated_read=AsyncMock(side_effect=[{"mode":"rt"},{"mode":"movie"}])
        for key in g.patterns:
            g.patterns[key]["Music spectrum"]=True
        with self.assertRaisesRegex(RuntimeError,"failed to enter realtime"):
            await update([(g,g.members)],True,{"effect":"Music spectrum"})
        self.assertFalse(g.active)
        g.send.assert_not_awaited()

    async def test_window_chase_group_start_and_off(self):
        g=group(True)
        g.chase_zones=[("a",(0,)),("b",(0,))]
        await update([(g,g.members)],True,{"effect":"Window Chase","brightness":32})
        self.assertEqual(set(g.effects.values()),{"Window Chase"})
        self.assertGreater(g.chase_started,0)
        started=g.chase_started
        await update([(g,g.members)],True,{"brightness":64})
        self.assertEqual(g.chase_started,started)
        self.assertEqual({s[1] for s in g.state.values()},{64})
        await update([(g,g.members)],True,{"effect":"Solid"})
        self.assertEqual(set(g.effects.values()),{"Solid"})
        await update([(g,g.members)],False,{})
        self.assertFalse(g.active)

    async def test_authentication_retry_and_reuse(self):
        g=group()
        del g.login
        g.call=AsyncMock(side_effect=[RuntimeError("TimeoutError:"),{"authentication_token":"token","challenge-response":"proof"},{}])
        await g.ensure_login(g.master)
        self.assertEqual(g.tokens["a"],"token")
        self.assertEqual(g.call.await_count,3)
        self.assertNotEqual(g.call.await_args_list[0].kwargs["payload"],g.call.await_args_list[1].kwargs["payload"])
        await g.ensure_login(g.master)
        self.assertEqual(g.call.await_count,3)

    async def test_group_shutdown_reuses_tokens(self):
        g=group(True)
        g.tokens={m["mac"]:"token" for m in g.members}
        g.expiry={m["mac"]:time.monotonic()+600 for m in g.members}
        await update([(g,g.members)],False,{})
        g.login.assert_not_awaited()
        g.black_frames.assert_awaited_once_with(1)

    async def test_hold_black_between_cues(self):
        g=group()
        g.hold_idle=True
        g.clear_stream_state()
        await g.idle_or_hold()
        self.assertTrue(g.active)
        self.assertFalse(g.any_on())
        g.member_mode.assert_not_awaited()
        g.send.assert_awaited_once()
        await update([(g,g.members)],True,{"rgb_color":(0,255,0)})
        self.assertTrue(g.any_on())
        self.assertFalse(g.hold_idle)
        g.login.assert_not_awaited()
        await update([(g,g.members)],False,{})
        self.assertFalse(g.active)


class FlourishRecoveryTests(unittest.IsolatedAsyncioTestCase):
    def make_group(self):
        g=group(True)
        g.active=False
        g.task=None
        g.native_effect=g.last_movie="Movie: Bright Twinkle"
        g.native_brightness=180
        g.validate=AsyncMock()
        g.validate_member=AsyncMock()
        g.native_level=AsyncMock()
        g.notify_registered=Mock()
        g.close_udp=Mock()
        g.finish_idle=AsyncMock()
        return g

    async def start(self, g):
        return await g.begin_flourish(g.native_effect,"Grand illumination",[],[],10,255)

    async def test_preflight_timeout_leaves_movie_running(self):
        g=self.make_group()
        g.validate.side_effect=RuntimeError("TimeoutError")
        with self.assertRaisesRegex(RuntimeError,"TimeoutError"):
            await self.start(g)
        g.mode.assert_not_awaited()
        g.finish_idle.assert_not_awaited()
        self.assertEqual(g.native_effect,"Movie: Bright Twinkle")

    async def test_partial_rt_timeout_restores_master_not_group_off(self):
        g=self.make_group()
        g.mode.side_effect=[None,RuntimeError("Lounge: TimeoutError"),None]
        with self.assertRaisesRegex(RuntimeError,"Lounge"):
            await self.start(g)
        self.assertEqual([c.args for c in g.mode.await_args_list],[("off",),("rt",),("movie",)])
        g.validate_member.assert_awaited_once_with(g.master)
        g.finish_idle.assert_not_awaited()
        self.assertEqual(g.native_effect,"Movie: Bright Twinkle")
        self.assertEqual(g.native_brightness,180)
        self.assertIsNone(g._flourish_recovery)

    async def test_brightness_failure_keeps_master_running_and_retries(self):
        g=self.make_group()
        g.mode.side_effect=[None,RuntimeError("TimeoutError"),None]
        g.native_level.side_effect=[None,RuntimeError("TimeoutError"),None]
        with self.assertRaisesRegex(RuntimeError,"TimeoutError"):
            await self.start(g)
        self.assertEqual(g.native_effect,"Movie: Bright Twinkle")
        self.assertFalse(g.error)
        self.assertIsNotNone(g._flourish_recovery)
        await g.recover_flourish(150)
        self.assertEqual(g.native_brightness,150)
        self.assertIsNone(g._flourish_recovery)
        self.assertEqual(g.mode.await_count,3)

    async def test_master_timeout_recovery_and_explicit_off(self):
        g=self.make_group()
        g.mode.side_effect=[None,RuntimeError("TimeoutError"),RuntimeError("TimeoutError")]
        with self.assertRaisesRegex(RuntimeError,"TimeoutError"):
            await self.start(g)
        self.assertTrue(g.error)
        self.assertIsNotNone(g._flourish_recovery)
        g.mode.side_effect=None
        await g.native_off()
        self.assertFalse(await g.recover_flourish())
        self.assertIsNone(g.native_effect)
        self.assertIsNone(g._flourish_recovery)

    async def test_end_with_stream_error_restores_movie(self):
        g=self.make_group()
        token=object()
        g.native_effect=None
        g.active=True
        g.error=True
        g.flourish_render=(token,"Grand illumination",[],[],0,10,255,("Movie: Bright Twinkle",180))
        self.assertTrue(await g.end_flourish(token,150))
        g.mode.assert_awaited_once_with("movie")
        g.finish_idle.assert_not_awaited()
        self.assertEqual(g.native_effect,"Movie: Bright Twinkle")
        self.assertEqual(g.native_brightness,150)


    async def test_brightness_failure_before_mode_switch_keeps_movie_running(self):
        g=self.make_group()
        g.native_level.side_effect=[RuntimeError("Presents: ServerDisconnectedError"),None]
        with self.assertRaisesRegex(RuntimeError,"Presents"):
            await self.start(g)
        g.mode.assert_not_awaited()
        g.finish_idle.assert_not_awaited()
        self.assertEqual(g.native_effect,"Movie: Bright Twinkle")
        self.assertEqual(g.native_brightness,180)
        self.assertIsNone(g._flourish_recovery)
        self.assertFalse(g._flourish_resilience)

    async def test_flourish_write_lost_response_verified_without_replay(self):
        g=self.make_group()
        g._flourish_resilience=True
        g.tokens={"a":"token"}
        g.call=AsyncMock(side_effect=[RuntimeError("ServerDisconnectedError"),
            {"mode":"enabled","type":"A","value":100}])
        await g._absolute_write(g.master,"/xled/v1/led/out/brightness",
                                {"mode":"enabled","type":"A","value":100})
        self.assertEqual(g.call.await_count,2)
        self.assertNotIn("method",g.call.await_args_list[1].kwargs)

    async def test_end_after_stream_stopped_restores_movie(self):
        g=self.make_group()
        token=object()
        g.native_effect=None
        g.flourish_render=(token,"Grand illumination",[],[],0,10,255,("Movie: Bright Twinkle",180))
        self.assertTrue(await g.end_flourish(token,150))
        g.mode.assert_awaited_once_with("movie")
        self.assertEqual(g.native_effect,"Movie: Bright Twinkle")

    async def test_guarded_recovery_off_failure_retains_intent_until_success(self):
        g=self.make_group()
        g.native_effect=None
        pending=g._flourish_recovery=("Movie: Bright Twinkle",180)
        g.mode.side_effect=[RuntimeError("TimeoutError"),None]
        with self.assertRaisesRegex(RuntimeError,"TimeoutError"):
            await g.native_off(expected_recovery=pending)
        self.assertIs(g._flourish_recovery,pending)
        self.assertFalse(g._flourish_resilience)
        self.assertTrue(await g.native_off(expected_recovery=pending))
        self.assertIsNone(g._flourish_recovery)
        self.assertEqual(g.mode.await_count,2)

    async def test_guarded_recovery_off_ignores_superseded_request(self):
        g=self.make_group()
        pending=("Movie: Bright Twinkle",180)
        g.cancel_flourish_recovery()
        self.assertFalse(await g.native_off(expected_recovery=pending))
        g.mode.assert_not_awaited()
        self.assertEqual(g.native_effect,"Movie: Bright Twinkle")

    async def test_failed_flourish_shutdown_preserves_guarded_off_intent(self):
        g=self.make_group()
        g.native_effect=None
        g.active=True
        token=object()
        pending=("Movie: Bright Twinkle",180)
        g.flourish_render=(token,"Grand illumination",[],[],0,10,255,pending)
        g.finish_idle.side_effect=RuntimeError("TimeoutError")
        with self.assertRaisesRegex(RuntimeError,"TimeoutError"):
            await g.end_flourish(token,150,restore=False,retry_off=True)
        self.assertIs(g._flourish_recovery,pending)
        self.assertIsNone(g.flourish_render)
        self.assertTrue(await g.native_off(expected_recovery=pending))
        g.mode.assert_awaited_once_with("off")
        self.assertIsNone(g._flourish_recovery)

class RuntimeAuthenticationTests(unittest.IsolatedAsyncioTestCase):
    def make_group(self, two=False):
        g=group(two)
        del g.login
        del g.member_mode
        g.session=object()
        for i, member in enumerate(g.members, 1):
            member["ip"]=f"192.0.2.{i}"
        g.tokens={m["mac"]:"old-"+m["mac"] for m in g.members}
        g.expiry={m["mac"]:time.monotonic()+600 for m in g.members}
        g._native_level_pct=40
        g._movie_catalogue_cache=object()
        g.query=AsyncMock()
        return g

    @staticmethod
    def ok(data=None):
        return {"ok":True,"data":{} if data is None else data}

    @staticmethod
    def fail(error):
        return {"ok":False,"error":error}

    def login_response(self):
        return self.ok({"authentication_token":"fresh","challenge-response":"proof",
                        "authentication_token_expires_in":3600})

    async def test_rejected_authenticated_read_refreshes_only_affected_controller(self):
        g=self.make_group(True)
        g.query.side_effect=[self.fail("HTTP 401"),self.login_response(),self.ok(),
                             self.ok({"mode":"movie"})]
        self.assertEqual(await g.authenticated_read(g.master,ns["MODE"]),{"mode":"movie"})
        self.assertEqual(g.tokens,{"a":"fresh","b":"old-b"})
        self.assertEqual(g.query.await_count,4)
        self.assertEqual(g.query.await_args_list[-1].kwargs["token"],"fresh")
        self.assertIsNone(g._native_level_pct)
        self.assertIsNone(g._movie_catalogue_cache)

    async def test_brightness_write_recovers_definite_device_auth_rejection(self):
        g=self.make_group()
        g.query.side_effect=[self.fail("Device code 1101"),self.login_response(),self.ok(),self.ok()]
        await g.native_level(80)
        self.assertEqual(g._native_level_pct,80)
        self.assertEqual(g.tokens["a"],"fresh")
        writes=[call for call in g.query.await_args_list
                if call.args[2]=="/xled/v1/led/out/brightness"]
        self.assertEqual(len(writes),2)
        self.assertEqual([call.kwargs["token"] for call in writes],["old-a","fresh"])
        self.assertEqual(writes[0].kwargs["payload"],writes[1].kwargs["payload"])

    async def test_mode_write_recovers_definite_http_rejection(self):
        g=self.make_group()
        g.query.side_effect=[self.fail("HTTP 403"),self.login_response(),self.ok(),self.ok()]
        await g.member_mode(g.master,"off")
        self.assertEqual(g.query.await_count,4)
        self.assertEqual(g.query.await_args_list[-1].kwargs["payload"],{"mode":"off"})

    async def test_second_rejection_is_not_retried(self):
        g=self.make_group()
        g.query.side_effect=[self.fail("HTTP 401"),self.login_response(),self.ok(),
                             self.fail("HTTP 401")]
        with self.assertRaises(Group.AuthenticationRejected):
            await g.authenticated_read(g.master,ns["MODE"])
        self.assertEqual(g.query.await_count,4)
        self.assertNotIn("a",g.tokens)
        self.assertNotIn("a",g.expiry)

    async def test_uncertain_write_with_rejected_readback_is_not_replayed(self):
        g=self.make_group()
        g._flourish_resilience=True
        g.query.side_effect=[self.fail("TimeoutError"),self.fail("HTTP 401")]
        with self.assertRaisesRegex(RuntimeError,"write uncertain; readback failed"):
            await g.authenticated_absolute_write(g.master,ns["MODE"],{"mode":"off"})
        self.assertEqual(g.query.await_count,2)
        self.assertEqual(g.query.await_args_list[0].kwargs["method"],"POST")
        self.assertNotIn("method",g.query.await_args_list[1].kwargs)
        self.assertNotIn("a",g.tokens)

    async def test_late_rejection_does_not_invalidate_newer_session(self):
        g=self.make_group()
        async def reply(*args,**kwargs):
            g.tokens["a"]="newer"
            return self.fail("HTTP 401")
        g.query.side_effect=reply
        with self.assertRaises(Group.AuthenticationRejected):
            await g.call(g.master,ns["MODE"],token="old-a")
        self.assertEqual(g.tokens["a"],"newer")
        self.assertEqual(g._native_level_pct,40)

    async def test_invalid_login_metadata_never_verifies_or_caches(self):
        for field,value in (("authentication_token",""),("challenge-response",None),
                            ("authentication_token_expires_in","nan"),
                            ("authentication_token_expires_in",True),
                            ("authentication_token_expires_in",-1),
                            ("authentication_token_expires_in",float("inf"))):
            with self.subTest(field=field,value=value):
                g=self.make_group()
                data=self.login_response()["data"]
                data[field]=value
                g.query.return_value=self.ok(data)
                with self.assertRaisesRegex(RuntimeError,"Invalid authentication"):
                    await g.login(g.master)
                self.assertEqual(g.query.await_count,1)
                self.assertNotIn("a",g.tokens)
                self.assertNotIn("a",g.expiry)

    async def test_movie_endpoint_does_not_hide_transport_failure(self):
        g=self.make_group()
        g.query.return_value=self.fail("HTTP 503")
        with self.assertRaisesRegex(RuntimeError,"HTTP 503"):
            await g.movie_current_path(g.master)
        self.assertEqual(g.query.await_count,1)

    async def test_movie_endpoint_still_supports_legacy_path(self):
        g=self.make_group()
        g.query.side_effect=[self.fail("HTTP 404"),self.ok({"id":1})]
        self.assertEqual(await g.movie_current_path(g.master),"/xled/v1/led/movies/current")
        self.assertEqual(g.query.await_count,2)

    async def test_uncertain_normal_brightness_write_is_not_replayed(self):
        g=self.make_group()
        g.query.return_value=self.fail("TimeoutError")
        with self.assertRaisesRegex(RuntimeError,"TimeoutError"):
            await g.native_level(80)
        self.assertEqual(g.query.await_count,1)
        self.assertIsNone(g._native_level_pct)

class StreamRecoveryTests(unittest.IsolatedAsyncioTestCase):
    def make_group(self):
        g=group()
        g.master.update(mac="000000000001",width=4,led_count=100,ip="192.0.2.1",
                        uid="standalone:000000000001",size=100,offset=0)
        g.state={"000000000001":(True,100,(255,0,0,0))}
        g.effects={"000000000001":"Solid"}
        g.tokens={"000000000001":"old"}
        g.expiry={"000000000001":time.monotonic()+600}
        g.session=object()
        g.close_udp=Mock()
        g.shutdown=AsyncMock()
        g.native_effect=None
        g.hold_idle=False
        return g

    def gestalt(self,**kwargs):
        return {"mac":"00:00:00:00:00:01","number_of_led":100,
                "bytes_per_led":4,**kwargs}

    async def test_verified_identity_change_quarantines_group_and_prevents_shutdown(self):
        g=self.make_group()
        g.call=AsyncMock(return_value=self.gestalt(mac="00:00:00:00:00:02"))
        g.authenticated_read=AsyncMock()
        with self.assertRaises(Group.TopologyChanged):
            await g.validate()
        self.assertFalse(g.active)
        self.assertTrue(g.error)
        self.assertEqual(g._stream_recovery["outcome"],"topology_changed")
        g.authenticated_read.assert_not_awaited()
        with self.assertRaises(Group.TopologyChanged):
            g.guard_wire()
        await g.stop()
        g.shutdown.assert_not_awaited()

    async def test_malformed_identity_is_not_treated_as_confirmed_change(self):
        g=self.make_group()
        g.call=AsyncMock(return_value=self.gestalt(mac="invalid"))
        with self.assertRaisesRegex(RuntimeError,"Invalid controller identity"):
            await g.validate()
        self.assertTrue(g.active)
        self.assertFalse(getattr(g,"_stream_topology_changed",None))

    async def test_confirmed_group_change_is_quarantined(self):
        g=self.make_group()
        g.call=AsyncMock(return_value=self.gestalt())
        g.authenticated_read=AsyncMock(return_value={"group":{"mode":"master",
            "uid":"8a32287b-59ef-4edc-8b36-e563c62e79aa","size":200,"offset":0}})
        with self.assertRaises(Group.TopologyChanged):
            await g.validate()
        self.assertTrue(g.error)
        self.assertFalse(g.active)

    async def test_malformed_group_is_retryable_not_quarantined(self):
        g=self.make_group()
        g.call=AsyncMock(return_value=self.gestalt())
        g.authenticated_read=AsyncMock(return_value={"group":{"mode":"master","uid":"invalid"}})
        with self.assertRaisesRegex(RuntimeError,"Invalid controller group"):
            await g.validate()
        self.assertTrue(g.active)
        self.assertFalse(getattr(g,"_stream_topology_changed",None))

    async def test_external_mode_abandons_flourish_without_any_write(self):
        g=self.make_group()
        g.validate=AsyncMock()
        g.authenticated_read=AsyncMock(return_value={"mode":"movie"})
        g.flourish_render=(object(),)
        g._flourish_recovery=("Movie: A",100)
        self.assertFalse(await g.recover_stream_locked())
        self.assertFalse(g.active)
        self.assertFalse(g.error)
        self.assertIsNone(g.flourish_render)
        self.assertIsNone(g._flourish_recovery)
        self.assertIsNone(g.task)
        self.assertEqual(g._stream_recovery["outcome"],"external_mode")
        g.shutdown.assert_not_awaited()
        g.mode.assert_not_awaited()
        g.send.assert_not_awaited()

    async def test_unknown_mode_is_not_safe_to_resume_or_abandon(self):
        g=self.make_group()
        g.validate=AsyncMock()
        for response in ({},None,{"mode":"unknown"}):
            g.authenticated_read=AsyncMock(return_value=response)
            with self.assertRaisesRegex(RuntimeError,"Invalid realtime mode readback"):
                await g.recover_stream_locked()
        self.assertTrue(g.active)
        g.send.assert_not_awaited()
        g.shutdown.assert_not_awaited()

    async def test_recovery_uses_authenticated_mode_read(self):
        g=self.make_group()
        g.validate=AsyncMock()
        g.authenticated_read=AsyncMock(return_value={"mode":"rt"})
        self.assertTrue(await g.recover_stream_locked())
        g.validate.assert_awaited_once()
        g.authenticated_read.assert_awaited_once_with(g.master,ns["MODE"])
        self.assertTrue(g.active)

    async def test_stream_loop_recovers_only_after_revalidation(self):
        g=self.make_group()
        events=[]
        async def send():
            events.append("send")
            if len(events)==1:
                raise RuntimeError("TimeoutError")
            g.active=False
        async def validate():
            events.append("validate")
        async def read(*args):
            events.append("mode")
            return {"mode":"rt"}
        g.send=AsyncMock(side_effect=send)
        g.validate=AsyncMock(side_effect=validate)
        g.authenticated_read=AsyncMock(side_effect=read)
        with patch.object(asyncio,"sleep",new=AsyncMock()):
            await g.run()
        self.assertEqual(events,["send","validate","mode","send"])
        self.assertEqual(g._stream_recovery["outcome"],"resumed")
        g.mode.assert_not_awaited()

    async def test_stream_loop_stops_on_confirmed_topology_change(self):
        g=self.make_group()
        g.send=AsyncMock(side_effect=RuntimeError("TimeoutError"))
        g.validate=AsyncMock(side_effect=Group.TopologyChanged("Group changed"))
        g.authenticated_read=AsyncMock()
        with patch.object(asyncio,"sleep",new=AsyncMock()):
            await g.run()
        g.send.assert_awaited_once()
        g.authenticated_read.assert_not_awaited()
        self.assertFalse(g.active)
        self.assertTrue(g.error)
        g.shutdown.assert_not_awaited()

    async def test_frame_timing_preserves_existing_policy_and_caps_backoff(self):
        g=self.make_group()
        self.assertEqual(g.frame_delay(0),.75)
        g.effects["000000000001"]=next(iter(rt.MOVING_SPIRALS))
        self.assertEqual(g.frame_delay(0),.2)
        self.assertEqual([g.frame_delay(i) for i in (1,2,3,4,10000)],[2,4,8,10,10])
        g.master["role"]="master"
        g._last_frame_start=100
        with patch.object(time,"monotonic",return_value=100.02):
            self.assertAlmostEqual(g.frame_delay(0),1/15-.02)

    async def test_timeout_does_not_mask_another_controller_topology_change(self):
        g=self.make_group()
        other=dict(g.master,mac="000000000002",ip="192.0.2.2",name="Other")
        g.members.append(other)
        g.validate_member=AsyncMock(side_effect=[
            RuntimeError("TimeoutError"),Group.TopologyChanged("Other: group changed")])
        with self.assertRaises(Group.TopologyChanged):
            await g.validate()
        self.assertFalse(g.active)
        self.assertTrue(g.error)
        self.assertEqual(g._stream_recovery["outcome"],"topology_changed")
        g.shutdown.assert_not_awaited()

    async def test_flourish_master_change_discards_pending_restore(self):
        g=self.make_group()
        g._flourish_recovery=("Movie: A",100)
        g.validate_member=AsyncMock(side_effect=Group.TopologyChanged("Master changed"))
        g.notify_registered=Mock()
        with self.assertRaises(Group.TopologyChanged):
            await g.recover_flourish()
        self.assertTrue(g.error)
        self.assertIsNone(g._flourish_recovery)
        self.assertEqual(g._stream_recovery["outcome"],"topology_changed")
        g.mode.assert_not_awaited()
        g.shutdown.assert_not_awaited()

class PlaybackLifecycleTests(unittest.IsolatedAsyncioTestCase):
    def make_idle_group(self):
        g=group()
        g.active=False
        g.task=None
        g.native_effect="Movie: A"
        g.native_level=AsyncMock()
        g.validate=AsyncMock()
        g.authenticated_read=AsyncMock(return_value={"mode":"movie"})
        g._flourish_recovery=("Movie: A",100)
        return g

    async def test_stop_failure_commits_local_off_and_retains_retry_state(self):
        g=group()
        g.native_effect=None
        g.hold_idle=True
        g.pane_states[("a",0)]=(True,100,(255,0,0,0))
        g.pane_overrides.add("a")
        g.combined_selected.add("a")
        g.flourish_render=(object(),)
        g._flourish_recovery=("Movie: A",100)
        g.shutdown=AsyncMock(side_effect=[RuntimeError("offline"),None])
        old_task=g.task
        with self.assertRaisesRegex(RuntimeError,"offline"):
            await g.stop()
        old_task.cancel.assert_called_once()
        self.assertFalse(g.active)
        self.assertFalse(g.hold_idle)
        self.assertTrue(g.error)
        self.assertFalse(g.any_on())
        self.assertFalse(g.pane_states)
        self.assertFalse(g.combined_selected)
        self.assertIsNone(g.flourish_render)
        self.assertIsNone(g._flourish_recovery)
        self.assertIsNone(g.task)
        g.notify.assert_called_once()
        await g.stop()
        self.assertFalse(g.error)
        self.assertEqual(g.shutdown.await_count,2)

    async def test_cancelled_shutdown_is_not_reported_as_confirmed_off(self):
        g=group()
        g.shutdown=AsyncMock(side_effect=asyncio.CancelledError())
        with self.assertRaises(asyncio.CancelledError):
            await g.stop()
        self.assertTrue(g.error)
        self.assertFalse(g.active)
        self.assertFalse(g.any_on())
        g.notify.assert_called_once()

    async def test_detach_never_cancels_its_current_worker(self):
        g=group()
        g.task=asyncio.current_task()
        self.assertIs(g.detach_stream(),asyncio.current_task())
        self.assertIsNone(g.task)
        self.assertFalse(g.active)
        self.assertFalse(g.hold_idle)

    async def test_shutdown_closes_udp_even_when_wire_guard_rejects(self):
        g=group(True)
        sock=Mock()
        g._udp_sockets={"a":sock}
        g._stream_topology_changed="Controller replaced"
        with self.assertRaises(Group.TopologyChanged):
            await g.shutdown("off")
        sock.close.assert_called_once()
        self.assertFalse(g._udp_sockets)
        g.member_mode.assert_not_awaited()
        g.black_frames.assert_not_awaited()

    async def test_external_realtime_mode_rejected_before_any_write(self):
        g=self.make_idle_group()
        g.authenticated_read.return_value={"mode":"rt"}
        with self.assertRaisesRegex(RuntimeError,"unsupported mode"):
            await g.prepare_start()
        g.mode.assert_not_awaited()
        g.native_level.assert_not_awaited()
        self.assertEqual(g.native_effect,"Movie: A")
        self.assertEqual(g._flourish_recovery,("Movie: A",100))

    async def test_successful_preflight_changes_nothing_until_activation(self):
        g=self.make_idle_group()
        g._stream_release_reason="Previous external mode"
        previous=await g.prepare_start()
        self.assertEqual(previous,"movie")
        g.mode.assert_not_awaited()
        g.native_level.assert_not_awaited()
        await g.activate_start(previous)
        g.mode.assert_awaited_once_with("off")
        g.native_level.assert_awaited_once_with(100)
        self.assertIsNone(g.native_effect)
        self.assertIsNone(g.stream_release_reason())
        self.assertIsNone(g._flourish_recovery)
        self.assertEqual(g.previous,"off")

    async def test_combined_preflight_failure_does_not_touch_healthy_group(self):
        a,b=self.make_idle_group(),self.make_idle_group()
        b.lock=a.lock
        b.validate.side_effect=RuntimeError("offline")
        with self.assertRaisesRegex(RuntimeError,"offline"):
            await update([(a,a.members),(b,b.members)],True,{},combined=True)
        for g in (a,b):
            g.native_level.assert_not_awaited()
            g.mode.assert_not_awaited()
            g.member_mode.assert_not_awaited()
            g.send.assert_not_awaited()
            self.assertEqual(g.native_effect,"Movie: A")
            self.assertEqual(g._flourish_recovery,("Movie: A",100))

    async def test_invalid_pane_effect_does_not_touch_playback(self):
        g=self.make_idle_group()
        with self.assertRaisesRegex(RuntimeError,"captured pane map"):
            await g.update_pane(g.master,0,True,{"effect":"Unknown effect"})
        g.mode.assert_not_awaited()
        g.native_level.assert_not_awaited()
        g.member_mode.assert_not_awaited()
        self.assertFalse(g.pane_states)
        self.assertEqual(g.native_effect,"Movie: A")
        self.assertEqual(g._flourish_recovery,("Movie: A",100))

    async def test_manual_off_cancels_idle_pending_flourish(self):
        g=self.make_idle_group()
        g.native_effect=None
        g.flourish_render=(object(),)
        await update([(g,g.members)],False,{})
        self.assertIsNone(g._flourish_recovery)
        self.assertIsNone(g.flourish_render)
        g.mode.assert_not_awaited()
        g.send.assert_not_awaited()

    async def test_failed_start_rollback_keeps_error_for_explicit_retry(self):
        g=self.make_idle_group()
        g.shutdown=AsyncMock(side_effect=RuntimeError("offline"))
        g.previous="off"
        with self.assertRaisesRegex(RuntimeError,"offline"):
            await g.restore()
        self.assertTrue(g.error)
        self.assertFalse(g.active)
        g.notify.assert_called_once()

    async def test_manual_active_scene_takes_new_ownership(self):
        g=group()
        old=g.claim_control()
        await update([(g,g.members)],True,{"brightness":90})
        self.assertEqual(g.control_generation(),old+1)
        self.assertFalse(g.hold_idle)
        self.assertTrue(g.active)

    async def test_invalid_pane_effect_does_not_change_ownership(self):
        g=group()
        old=g.claim_control()
        with self.assertRaisesRegex(RuntimeError,"captured pane map"):
            await g.update_pane(g.master,0,True,{"effect":"Unknown effect"})
        self.assertEqual(g.control_generation(),old)

    async def test_valid_pane_change_takes_new_ownership(self):
        g=group()
        old=g.claim_control()
        await g.update_pane(g.master,0,True,{"brightness":90})
        self.assertEqual(g.control_generation(),old+1)
        self.assertTrue(g.active)

    async def test_failed_combined_activation_never_rolls_back_unclaimed_group(self):
        a,b=self.make_idle_group(),self.make_idle_group()
        b.lock=a.lock
        a.shutdown=AsyncMock()
        b.shutdown=AsyncMock()
        b.activate_start=AsyncMock(side_effect=RuntimeError("not admitted"))
        with self.assertRaisesRegex(RuntimeError,"not admitted"):
            await update([(a,a.members),(b,b.members)],True,{},combined=True)
        a.shutdown.assert_awaited_once_with("off")
        b.shutdown.assert_not_awaited()
        b.mode.assert_not_awaited()
        self.assertEqual(b.native_effect,"Movie: A")
        self.assertEqual(b._flourish_recovery,("Movie: A",100))
        self.assertEqual(b.control_generation(),0)

    async def test_cancelled_combined_activation_only_rolls_back_claimed_group(self):
        a,b=self.make_idle_group(),self.make_idle_group()
        b.lock=a.lock
        a.shutdown=AsyncMock()
        b.shutdown=AsyncMock()
        entered_a,entered_b=asyncio.Event(),asyncio.Event()
        async def mode(value):
            entered_a.set()
            await asyncio.Event().wait()
        async def not_yet_claimed(previous):
            entered_b.set()
            await asyncio.Event().wait()
        a.mode.side_effect=mode
        b.activate_start=not_yet_claimed
        task=asyncio.create_task(update([(a,a.members),(b,b.members)],True,{}))
        await asyncio.wait_for(asyncio.gather(entered_a.wait(),entered_b.wait()),1)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertGreater(a.control_generation(),0)
        a.shutdown.assert_awaited_once_with("off")
        b.shutdown.assert_not_awaited()
        self.assertEqual(b.native_effect,"Movie: A")
        self.assertEqual(b._flourish_recovery,("Movie: A",100))

    async def test_pane_activation_guard_failure_does_not_write_rollback(self):
        g=self.make_idle_group()
        g.activate_start=AsyncMock(side_effect=RuntimeError("not admitted"))
        g.shutdown=AsyncMock()
        render=g.flourish_render=(object(),)
        with self.assertRaisesRegex(RuntimeError,"not admitted"):
            await g.update_pane(g.master,0,True,{})
        g.shutdown.assert_not_awaited()
        g.mode.assert_not_awaited()
        self.assertIs(g.flourish_render,render)
        self.assertEqual(g._flourish_recovery,("Movie: A",100))
        self.assertFalse(g.pane_overrides)

    async def test_failed_active_scene_restores_flourish_render_and_recovery(self):
        g=group()
        token=object()
        render=g.flourish_render=(token,"Grand illumination",[],[],0,30,255,("Movie: A",100))
        pending=g._flourish_recovery=("Movie: A",100)
        old=g.state.copy()
        generation=g.control_generation()
        g.send.side_effect=RuntimeError("frame timeout")
        with self.assertRaisesRegex(RuntimeError,"frame timeout"):
            await update([(g,g.members)],True,{"brightness":90})
        self.assertEqual(g.state,old)
        self.assertIs(g.flourish_render,render)
        self.assertIs(g._flourish_recovery,pending)
        self.assertEqual(g.control_generation(),generation)
        g.send.side_effect=None
        await update([(g,g.members)],True,{"brightness":90})
        self.assertIsNone(g.flourish_render)
        self.assertIsNone(g._flourish_recovery)
        self.assertEqual(g.control_generation(),generation+1)

    async def test_failed_active_pane_replacement_preserves_flourish(self):
        g=group()
        render=g.flourish_render=(object(),)
        pending=g._flourish_recovery=("Movie: A",100)
        g.send.side_effect=RuntimeError("frame timeout")
        with self.assertRaisesRegex(RuntimeError,"frame timeout"):
            await g.update_pane(g.master,0,True,{"brightness":90})
        self.assertFalse(g.pane_overrides)
        self.assertIs(g.flourish_render,render)
        self.assertIs(g._flourish_recovery,pending)
        g.send.side_effect=None
        await g.update_pane(g.master,0,True,{"brightness":90})
        self.assertIsNone(g.flourish_render)
        self.assertIsNone(g._flourish_recovery)

    async def test_topology_loss_during_send_does_not_repopulate_old_state(self):
        g=group()
        g.native_effect=None
        g.close_udp=Mock()
        g.flourish_render=(object(),)
        g.shutdown=AsyncMock()
        async def changed():
            g.abandon_stream("Controller replaced",topology_changed=True)
            raise Group.TopologyChanged("Controller replaced")
        g.send.side_effect=changed
        with self.assertRaises(Group.TopologyChanged):
            await update([(g,g.members)],True,{"brightness":90})
        self.assertFalse(g.active)
        self.assertFalse(g.any_on())
        self.assertTrue(g.error)
        self.assertIsNone(g.flourish_render)
        g.shutdown.assert_not_awaited()

    async def test_worker_creation_failure_rolls_back_all_claimed_starts(self):
        a,b=self.make_idle_group(),self.make_idle_group()
        b.lock=a.lock
        workers=[]
        def start(coroutine,name):
            worker=asyncio.create_task(coroutine)
            workers.append(worker)
            return worker
        def reject(coroutine,name):
            raise RuntimeError("cannot create worker")
        a.hass=SimpleNamespace(async_create_background_task=start)
        b.hass=SimpleNamespace(async_create_background_task=reject)
        for g in (a,b):
            g.shutdown=AsyncMock()
        with self.assertRaisesRegex(RuntimeError,"cannot create worker"):
            await update([(a,a.members),(b,b.members)],True,{})
        self.assertEqual(len(workers),1)
        self.assertTrue(workers[0].done())
        for g in (a,b):
            self.assertFalse(g.active)
            self.assertIsNone(g.task)
            g.shutdown.assert_awaited_once_with("off")

    async def test_failed_pane_worker_creation_closes_realtime_mode(self):
        g=self.make_idle_group()
        g.hass=SimpleNamespace(async_create_background_task=Mock(side_effect=RuntimeError("cannot create worker")))
        g.shutdown=AsyncMock()
        with self.assertRaisesRegex(RuntimeError,"cannot create worker"):
            await g.update_pane(g.master,0,True,{})
        g.shutdown.assert_awaited_once_with("off")
        self.assertFalse(g.active)
        self.assertIsNone(g.task)
        self.assertFalse(g.pane_overrides)
        self.assertFalse(g.pane_states)

    async def test_rollback_clears_stale_illumination_and_brightness_cache(self):
        g=self.make_idle_group()
        g._native_level_pct=100
        g.pane_overrides.add("a")
        g.pane_states[("a",0)]=(True,100,(255,0,0,0))
        g.pane_states[("a",1)]=(True,100,(255,0,0,0))
        g.combined_selected.add("a")
        g.previous="off"
        g.shutdown=AsyncMock()
        await g.restore()
        self.assertFalse(g.any_on())
        self.assertFalse(g.pane_states)
        self.assertFalse(g.combined_selected)
        self.assertIsNone(g._native_level_pct)
        g.shutdown.assert_awaited_once_with("off")

    async def test_rejected_pane_reclaim_preserves_external_release_without_staging(self):
        g=self.make_idle_group()
        g._stream_release_reason="External mode: movie"
        g.activate_start=AsyncMock(side_effect=RuntimeError("not admitted"))
        g.shutdown=AsyncMock()
        with self.assertRaisesRegex(RuntimeError,"not admitted"):
            await g.update_pane(g.master,0,True,{})
        self.assertEqual(g.stream_release_reason(),"External mode: movie")
        self.assertFalse(g.pane_states)
        self.assertFalse(g.pane_overrides)
        g.shutdown.assert_not_awaited()
