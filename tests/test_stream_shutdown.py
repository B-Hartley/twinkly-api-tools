import ast
import importlib.util
import base64
import os
import asyncio
import time
from pathlib import Path
import unittest
from unittest.mock import AsyncMock, Mock

source=Path(__file__).resolve().parents[1]/"custom_components/twinkly_area_state/light.py"
spec=importlib.util.spec_from_file_location("shutdown_parallel",source.with_name("parallel.py"))
parallel=importlib.util.module_from_spec(spec)
spec.loader.exec_module(parallel)
tree=ast.parse(source.read_text(encoding="utf-8"))
nodes=[n for n in tree.body if getattr(n,"name",None) in ("Group","update_together")]
ns={"asyncio":asyncio,"base64":base64,"os":os,"HomeAssistantError":RuntimeError,"_LOGGER":Mock(),"time":time,"WINDOW_CHASE":"Window Chase","HOUSE_CHASE":"House and Garden Chase","SLIDE_CHASE":"Bush and Window Chase V2","CHASE_EFFECTS":("Window Chase","House and Garden Chase","Bush and Window Chase V2")}
exec(compile(ast.Module(body=nodes,type_ignores=[]),str(source),"exec"),ns)
ns.update({"communication_error":parallel.communication_error,"MODE":"/xled/v1/led/mode"})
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
        await update([(g,g.members)],False,{})
        self.assertTrue(g.active)
        self.assertFalse(g.any_on())
        g.member_mode.assert_not_awaited()
        g.send.assert_awaited_once()
        await update([(g,g.members)],True,{"rgb_color":(0,255,0)})
        self.assertTrue(g.any_on())
        g.login.assert_not_awaited()
        g.hold_idle=False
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
