"""Behavioural tests of prepared scenes without Home Assistant or hardware."""
import ast
import importlib.util
import asyncio
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path
import time
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock

ROOT = Path(__file__).resolve().parents[1] / "custom_components/twinkly_area_state"
spec = importlib.util.spec_from_file_location("show_parallel", ROOT / "parallel.py")
parallel = importlib.util.module_from_spec(spec)
spec.loader.exec_module(parallel)
light_source = ROOT / "light.py"
light_ast = ast.parse(light_source.read_text())
light_ns = {"asyncio": asyncio, "time": time, "HomeAssistantError": RuntimeError, "_LOGGER": Mock(),
            "CHASE_EFFECTS": ("Window Chase", "House and Garden Chase", "Bush and Window Chase V2")}
exec(compile(ast.Module(body=[node for node in light_ast.body if getattr(node, "name", "") in ("Group", "update_together")], type_ignores=[]), str(light_source), "exec"), light_ns)
Group = light_ns["Group"]
update_together = light_ns["update_together"]
show_source = ROOT / "show_lights.py"
show_ast = ast.parse(show_source.read_text())
show_ns = {
    "asyncio": asyncio, "time": time, "HomeAssistantError": RuntimeError,
    "AsyncExitStack": AsyncExitStack, "asynccontextmanager": asynccontextmanager,
    "_LOGGER": Mock(), "_MODE": "/xled/v1/led/mode",
    "_CHASES": ("Window Chase", "House and Garden Chase"),
}
exec(compile(ast.Module(body=[node for node in show_ast.body if isinstance(node, (ast.ClassDef, ast.AsyncFunctionDef))], type_ignores=[]), str(show_source), "exec"), show_ns)
ShowLights = show_ns["ShowLights"]


def make_group(names=("window", "bush"), lock=None):
    group = Group.__new__(Group)
    group._batch = parallel.ControllerBatch()
    group.members = [dict(mac=str(index), name=name, role="master" if index == 0 else "slave", width=3, led_count=4) for index, name in enumerate(names)]
    group.master = group.members[0]
    group.lock = lock or asyncio.Lock()
    group.active = False
    group.error = False
    group.hold_idle = False
    group.task = None
    group.native_effect = None
    group.native_brightness = 255
    group.state = {member["mac"]: (False, 255, (255, 255, 255, 0)) for member in group.members}
    group.effects = {key: "Solid" for key in group.state}
    group.patterns = {key: {} for key in group.state}
    group.pane_maps = {"0": [[0, 1], [2, 3]]}
    group.pane_states = {}
    group.pane_effects = {}
    group.pane_patterns = {("0", 0): {"Static rainbow": b"abcdef"}, ("0", 1): {"Static rainbow": b"abcdef"}}
    group.pane_overrides = set()
    group.combined_selected = set()
    group.combined_geometry = {}
    group.chase_started = 0
    group.chase_zones = []
    group.house_zones = []
    group.tokens = {key: "token" for key in group.state}
    group.expiry = {key: time.monotonic() + 600 for key in group.state}
    group.movies = {
        "Movie: Snow": {key: index + 40 for index, key in enumerate(group.state)},
        "Movie: Stars": {key: index + 80 for index, key in enumerate(group.state)},
    }
    group.validate = AsyncMock()
    async def call(member, path, **kwargs):
        if path.endswith("/current"):
            if kwargs.get("method") == "POST":
                group._selected_movie = kwargs["payload"]["id"]
                return {}
            return {"id": group._selected_movie}
        return {"mode": "off"}
    group.call = AsyncMock(side_effect=call)
    group.refresh_movies = AsyncMock()
    group.movie_current_path = AsyncMock(return_value="/xled/v1/movies/current")
    group.login = AsyncMock()
    group.mode = AsyncMock()
    group.native_level = AsyncMock()
    group.send = AsyncMock()
    group.run = AsyncMock()
    group.shutdown = AsyncMock()
    group.notify = Mock()
    group.guard = Mock()
    return group


def entities(group):
    return {
        "light.front": SimpleNamespace(twinkly_group=group, effect_list=["Solid", *group.movies]),
        "light.pane_left": SimpleNamespace(twinkly_group=group, member=group.members[0], index=0, effect_list=["Solid", "Static rainbow"]),
        "light.pane_right": SimpleNamespace(twinkly_group=group, member=group.members[0], index=1, effect_list=["Solid", "Static rainbow"]),
        "light.bush": SimpleNamespace(twinkly_group=group, member=group.members[-1], effect_list=["Solid"]),
    }


def plan(targets, movies=True):
    return {
        "targets": list(targets), "soundtrack": {"duration": 140},
        "requires_stored_movies": movies,
        "sections": [{"duration": 140, "cues": ([{"at": 102, "targets": ["light.front"], "stored_movie": True, "movie_index": 0}] if movies else [])}],
    }


class ShowSceneTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.hass = SimpleNamespace(async_create_background_task=lambda coroutine, name: asyncio.create_task(coroutine))
        self.group = make_group()
        self.entities = entities(self.group)
        self.player = ShowLights(self.hass, {}, self.entities)

    async def asyncTearDown(self):
        self.group.shutdown.side_effect = None
        await self.player.stop()

    async def prepare(self):
        await self.player.prepare(plan(self.entities))
        self.group.send.reset_mock()
        self.group.mode.reset_mock()
        self.group.call.reset_mock()

    async def test_preflight_and_black_warmup_happen_before_any_scene(self):
        await self.prepare()
        self.group.validate.assert_awaited_once()
        self.group.refresh_movies.assert_awaited_once()
        self.assertEqual(self.group.movie_current_path.await_count, 1)
        self.group.native_level.assert_awaited_once_with(100)
        self.assertTrue(self.group.active)
        self.assertTrue(self.group.hold_idle)
        self.assertFalse(self.group.any_on())

    async def test_previous_movie_is_off_before_brightness_restoration(self):
        self.group.native_effect = "Movie: Snow"
        self.group.native_brightness = 5
        self.group.call.side_effect = None
        self.group.call.return_value = {"mode": "movie"}
        actions = []
        async def mode(value):
            actions.append(("mode", value))
        async def level(value):
            actions.append(("brightness", value))
        self.group.mode.side_effect = mode
        self.group.native_level.side_effect = level
        await self.player.prepare(plan(self.entities))
        self.assertEqual(actions, [("mode", "off"), ("brightness", 100), ("mode", "rt")])
        self.assertFalse(self.group.any_on())

    async def test_external_realtime_is_never_taken_over(self):
        self.group.call.side_effect = None
        self.group.call.return_value = {"mode": "rt"}
        with self.assertRaisesRegex(RuntimeError, "external streaming"):
            await self.player.prepare(plan(self.entities))
        self.group.native_level.assert_not_awaited()
        self.group.mode.assert_not_awaited()
        self.group.shutdown.assert_not_awaited()

    async def test_missing_required_movies_fails_before_playback_writes(self):
        self.group.movies = {}
        with self.assertRaisesRegex(RuntimeError, "at least one stored movie"):
            await self.player.prepare(plan(self.entities))
        self.group.native_level.assert_not_awaited()
        self.group.mode.assert_not_awaited()
        self.group.shutdown.assert_not_awaited()

    async def test_missing_pane_map_fails_before_playback_writes(self):
        self.group.pane_maps.clear()
        with self.assertRaisesRegex(RuntimeError, "pane maps"):
            await self.player.prepare(plan(self.entities))
        self.group.native_level.assert_not_awaited()
        self.group.mode.assert_not_awaited()
        self.group.shutdown.assert_not_awaited()

    async def test_late_required_rainbow_is_checked_before_soundtrack(self):
        programme = plan(self.entities)
        programme["sections"][0]["cues"].insert(0, {
            "at": 58, "targets": ["light.pane_left", "light.pane_right"],
            "effect": "Static rainbow", "brightness": 160,
        })
        del self.group.pane_patterns[("0", 1)]["Static rainbow"]
        with self.assertRaisesRegex(RuntimeError, "captured pane map"):
            await self.player.prepare(programme)
        self.group.native_level.assert_not_awaited()
        self.group.mode.assert_not_awaited()
        self.group.shutdown.assert_not_awaited()
        self.assertFalse(self.group.pane_states)
        self.assertFalse(self.group.pane_overrides)

    async def test_mixed_movie_and_realtime_scene_rejected_before_writes(self):
        programme = plan(self.entities)
        programme["sections"][0]["cues"].append({
            "at": 102, "targets": ["light.pane_left"], "rgb": [255, 0, 0],
        })
        with self.assertRaisesRegex(RuntimeError, "cannot mix"):
            await self.player.prepare(programme)
        self.group.native_level.assert_not_awaited()
        self.group.mode.assert_not_awaited()

    async def test_realtime_after_movie_rejected_before_writes(self):
        programme = plan(self.entities)
        programme["sections"][0]["cues"].append({
            "at": 120, "targets": ["light.pane_left"], "rgb": [255, 0, 0],
        })
        with self.assertRaisesRegex(RuntimeError, "must finish the show"):
            await self.player.prepare(programme)
        self.group.native_level.assert_not_awaited()
        self.group.mode.assert_not_awaited()

    async def test_bad_color_level_target_and_movie_index_rejected_before_writes(self):
        for extra, message in [
            ({"rgb": [256, 0, 0]}, "RGB"),
            ({"brightness": -1}, "brightness"),
            ({"targets": ["light.undeclared"]}, "declared"),
            ({"movie_index": -1}, "indices"),
        ]:
            with self.subTest(extra=extra):
                programme = plan(self.entities)
                programme["sections"][0]["cues"].append({
                    "at": 12, "targets": ["light.pane_left"], "rgb": [255, 0, 0], **extra,
                })
                with self.assertRaisesRegex(RuntimeError, message):
                    await self.player.prepare(programme)
        self.group.native_level.assert_not_awaited()
        self.group.mode.assert_not_awaited()
        self.group.validate.assert_not_awaited()

    async def test_failed_warmup_cleans_up_owned_controllers(self):
        self.group.mode.side_effect = RuntimeError("controller failed during warmup")
        with self.assertRaisesRegex(RuntimeError, "warmup"):
            await self.player.prepare(plan(self.entities))
        self.group.shutdown.assert_awaited_once_with("off")
        self.assertFalse(self.group.active)
        self.assertFalse(self.group.hold_idle)
        self.assertFalse(self.player._owned)

    async def test_cancellation_during_warmup_turns_every_owned_group_off(self):
        entered = asyncio.Event()
        async def mode(value):
            entered.set()
            await asyncio.Event().wait()
        self.group.mode.side_effect = mode
        task = asyncio.create_task(self.player.prepare(plan(self.entities)))
        await entered.wait()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.group.shutdown.assert_awaited_once_with("off")
        self.assertFalse(self.group.active)

    async def test_same_time_off_and_two_panes_sends_one_complete_frame(self):
        await self.prepare()
        await self.player.apply([
            {"off": True, "targets": ["light.front"]},
            {"targets": ["light.pane_left"], "brightness": 200, "rgb": [255, 0, 0]},
            {"targets": ["light.pane_right"], "brightness": 100, "rgb": [0, 255, 0]},
        ], 20)
        self.group.send.assert_awaited_once()
        self.group.mode.assert_not_awaited()
        self.group.shutdown.assert_not_awaited()
        self.assertEqual(self.group.pane_states[("0", 0)], (True, 40, (255, 0, 0, 0)))
        self.assertEqual(self.group.pane_states[("0", 1)], (True, 20, (0, 255, 0, 0)))
        self.assertFalse(self.group.member_on("1"))

    async def test_chase_bush_to_window_is_atomic_and_removes_previous_zone(self):
        await self.prepare()
        await self.player.apply([{"targets": ["light.bush"], "rgb": [255, 0, 0]}], 20)
        self.group.send.reset_mock()
        await self.player.apply([
            {"off": True, "targets": ["light.front"]},
            {"targets": ["light.pane_left"], "rgb": [0, 0, 255]},
        ], 20)
        self.assertFalse(self.group.member_on("1"))
        self.assertTrue(self.group.pane_states[("0", 0)][0])
        self.assertFalse(self.group.pane_states[("0", 1)][0])
        self.group.send.assert_awaited_once()
        self.group.mode.assert_not_awaited()

    async def test_combined_bush_halves_share_one_scene(self):
        self.entities["light.combined"] = SimpleNamespace(targets=[(self.group, self.group.members)], effect_list=["Solid"])
        await self.prepare()
        await self.player.apply([{"targets": ["light.combined"], "rgb": [255, 100, 0]}], 10)
        self.assertTrue(all(state[0] for state in self.group.state.values()))
        self.assertEqual({state[2] for state in self.group.state.values()}, {(255, 100, 0, 0)})
        self.group.send.assert_awaited_once()

    async def test_stored_movie_uses_prepared_local_ids_without_slow_reads(self):
        await self.prepare()
        await self.player.apply([{"targets": ["light.front"], "stored_movie": True, "movie_index": 0, "brightness": 255}], 20)
        self.assertFalse(self.group.active)
        self.assertEqual(self.group.native_effect, "Movie: Snow")
        self.group.shutdown.assert_not_awaited()
        self.group.mode.assert_awaited_once_with("movie")
        self.group.validate.assert_awaited_once()
        self.group.refresh_movies.assert_awaited_once()
        self.assertEqual(self.group.call.await_count, 2)
        self.assertEqual(self.group.call.await_args_list[0].kwargs["payload"], {"id": 40})
        self.assertTrue(all(call.args[0] is self.group.master for call in self.group.call.await_args_list))

    async def test_single_movie_does_not_restart_in_second_finale_slot(self):
        self.group.movies.pop("Movie: Stars")
        await self.prepare()
        cue = {"targets": ["light.front"], "stored_movie": True, "movie_index": 0}
        await self.player.apply([cue], 20)
        self.group.mode.reset_mock()
        self.group.call.reset_mock()
        await self.player.apply([{**cue, "movie_index": 1}], 20)
        self.group.mode.assert_not_awaited()
        self.group.call.assert_not_awaited()

    async def test_finished_finale_can_still_be_stopped(self):
        await self.prepare()
        await self.player.apply([{"targets": ["light.front"], "stored_movie": True}], 20)
        await self.player.finish(keep_movie=True)
        await self.player.finish(keep_movie=True)
        self.group.shutdown.assert_not_awaited()
        await self.player.stop()
        await self.player.stop()
        self.group.shutdown.assert_awaited_once_with("off")
        self.assertIsNone(self.group.native_effect)
        self.assertFalse(self.group.active)

    async def test_later_manual_scene_is_not_stopped_with_completed_show(self):
        await self.prepare()
        await self.player.apply([{"targets": ["light.front"], "stored_movie": True}], 20)
        await self.player.finish()
        self.group.native_effect = None
        self.group.active = True
        await self.player.stop()
        self.group.shutdown.assert_not_awaited()

    async def test_off_failure_retains_cleanup_ownership_for_retry(self):
        await self.prepare()
        self.group.shutdown.side_effect = RuntimeError("controller offline")
        with self.assertRaisesRegex(RuntimeError, "offline"):
            await self.player.stop()
        self.assertFalse(self.group.active)
        self.assertFalse(self.group.hold_idle)
        self.assertTrue(self.group.error)
        self.assertIn(self.group, self.player._owned)
        self.group.shutdown.side_effect = None
        await self.player.stop()
        self.assertFalse(self.player._owned)
        self.assertFalse(self.group.error)

    async def test_show_stop_releases_quarantined_group_without_writes(self):
        await self.prepare()
        self.group.abandon_stream("Controller replaced",topology_changed=True)
        await self.player.stop()
        self.assertFalse(self.player._owned)
        self.assertTrue(self.group.error)
        self.group.shutdown.assert_not_awaited()
        self.group.mode.assert_not_awaited()

    async def test_show_stop_respects_external_mode_after_recovery(self):
        await self.prepare()
        self.group.abandon_stream("External mode: movie")
        await self.player.stop()
        self.assertFalse(self.player._owned)
        self.assertFalse(self.group.error)
        self.group.shutdown.assert_not_awaited()
        self.group.mode.assert_not_awaited()

    async def test_symphony_does_not_restore_released_group(self):
        await self.prepare()
        self.player._display_snapshot[self.group]={"kind":"movie","movie":"Movie: Snow","brightness":100}
        self.group.abandon_stream("External mode: movie")
        handover=await self.player.restore_orchestra_display()
        self.assertEqual(handover,{"restored_groups":0,"unrestorable_groups":1})
        self.assertFalse(self.player._owned)
        self.group.shutdown.assert_not_awaited()
        self.group.mode.assert_not_awaited()

    async def test_same_movie_reselected_manually_is_not_stopped_by_old_finale(self):
        await self.prepare()
        await self.player.apply([{"targets":["light.front"],"stored_movie":True}],20)
        await self.player.finish()
        selected=self.group.native_effect
        self.group.claim_control()
        self.group.native_effect=selected
        await self.player.stop()
        self.group.shutdown.assert_not_awaited()
        self.assertEqual(self.group.native_effect,selected)
        self.assertFalse(self.player._owned)
        self.assertFalse(self.player._generations)

    async def test_manual_scene_invalidates_ready_and_cleanup_does_not_touch_new_worker(self):
        await self.prepare()
        task=self.group.task
        await update_together([(self.group, [self.group.members[1]])], True,
                              {"brightness": 99, "rgb_color": (1, 2, 3)})
        with self.assertRaisesRegex(RuntimeError,"stream changed"):
            self.player.check_ready()
        await self.player.stop()
        self.assertIs(self.group.task,task)
        self.assertTrue(self.group.active)
        self.assertEqual(self.group.state["1"],(True,99,(1,2,3,0)))
        self.group.shutdown.assert_not_awaited()
        task.cancel()
        await asyncio.gather(task,return_exceptions=True)
        self.group.task=None

    async def test_failed_manual_scene_preserves_prepared_ownership_and_cleanup(self):
        self.group.run = asyncio.Event().wait
        await self.prepare()
        generation = self.group.control_generation()
        self.group.send.side_effect = RuntimeError("frame timeout")
        with self.assertRaisesRegex(RuntimeError, "frame timeout"):
            await update_together([(self.group, self.group.members)], True,
                                  {"rgb_color": (0, 255, 0)})
        self.assertEqual(self.group.control_generation(), generation)
        self.player.check_ready()
        self.group.send.side_effect = None
        await self.player.stop()
        self.group.shutdown.assert_awaited_once_with("off")
        self.assertFalse(self.group.active)
        self.assertIsNone(self.group.task)

    async def test_failed_manual_pane_preserves_prepared_ownership_and_cleanup(self):
        self.group.run = asyncio.Event().wait
        await self.prepare()
        generation = self.group.control_generation()
        self.group.send.side_effect = RuntimeError("frame timeout")
        with self.assertRaisesRegex(RuntimeError, "frame timeout"):
            await self.group.update_pane(self.group.master, 0, True,
                                         {"rgb_color": (0, 255, 0)})
        self.assertEqual(self.group.control_generation(), generation)
        self.player.check_ready()
        self.assertFalse(self.group.pane_overrides)
        self.group.send.side_effect = None
        await self.player.stop()
        self.group.shutdown.assert_awaited_once_with("off")
        self.assertFalse(self.group.active)

    async def test_cancelled_manual_scene_preserves_prepared_cleanup(self):
        self.group.run = asyncio.Event().wait
        await self.prepare()
        sending = asyncio.Event()
        async def send():
            sending.set()
            await asyncio.Event().wait()
        self.group.send.side_effect = send
        update = asyncio.create_task(update_together(
            [(self.group, self.group.members)], True, {"rgb_color": (0, 255, 0)}))
        await sending.wait()
        update.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await update
        self.player.check_ready()
        self.group.send.side_effect = None
        await self.player.stop()
        self.group.shutdown.assert_awaited_once_with("off")
        self.assertFalse(self.group.active)

    async def test_failed_combined_change_retains_both_show_groups_for_cleanup(self):
        other = make_group(names=("other",), lock=self.group.lock)
        self.entities["light.other"] = SimpleNamespace(twinkly_group=other, effect_list=["Solid"])
        await self.prepare()
        await self.player.apply([{"targets": ["light.front", "light.other"],
                                 "rgb": [255, 0, 0]}], 100)
        old_states = {group: group.state.copy() for group in (self.group, other)}
        for group in old_states:
            group.send.reset_mock()
        other.send.side_effect = RuntimeError("second group timeout")
        with self.assertRaisesRegex(RuntimeError, "second group timeout"):
            await update_together([(group, group.members) for group in old_states],
                                  True, {"rgb_color": (0, 255, 0)})
        for group, state in old_states.items():
            group.send.assert_awaited_once()
            self.assertEqual(group.state, state)
            self.assertTrue(self.player.owns(group))
            self.assertTrue(group.hold_idle)
        other.send.side_effect = None
        await self.player.stop()
        for group in old_states:
            group.shutdown.assert_awaited_once_with("off")
            self.assertFalse(group.active)

    async def test_failed_manual_native_off_preserves_finale_cleanup_ownership(self):
        await self.prepare()
        await self.player.apply([{"targets": ["light.front"], "stored_movie": True}], 20)
        await self.player.finish()
        generation = self.group.control_generation()
        self.group.mode.side_effect = RuntimeError("off timeout")
        with self.assertRaisesRegex(RuntimeError, "off timeout"):
            await self.group.native_off()
        self.assertEqual(self.group.control_generation(), generation)
        self.assertTrue(self.player.owns(self.group))
        self.group.mode.side_effect = None
        await self.player.stop()
        self.group.shutdown.assert_awaited_once_with("off")
        self.assertIsNone(self.group.native_effect)

    async def test_stale_cue_cannot_write_or_stop_new_scene(self):
        await self.prepare()
        task=self.group.task
        self.group.claim_control()
        with self.assertRaisesRegex(RuntimeError,"no longer owns"):
            await self.player.apply([{"targets":["light.front"],"stored_movie":True}],20)
        self.group.send.assert_not_awaited()
        self.group.mode.assert_not_awaited()
        self.group.shutdown.assert_not_awaited()
        self.assertIs(self.group.task,task)
        task.cancel()
        await asyncio.gather(task,return_exceptions=True)
        self.group.task=None

    async def test_old_symphony_does_not_restore_over_new_owner(self):
        await self.prepare()
        task=self.group.task
        self.player._display_snapshot[self.group]={"kind":"movie","movie":"Movie: Snow","brightness":100}
        self.group.claim_control()
        result=await self.player.restore_orchestra_display()
        self.assertEqual(result,{"restored_groups":0,"unrestorable_groups":1})
        self.assertIs(self.group.task,task)
        self.group.shutdown.assert_not_awaited()
        self.group.mode.assert_not_awaited()
        task.cancel()
        await asyncio.gather(task,return_exceptions=True)
        self.group.task=None

    async def test_finish_partial_failure_only_retains_failed_group(self):
        await self.prepare()
        other=make_group(names=("other",),lock=self.group.lock)
        self.player.groups.append(other)
        self.player._owned.add(other)
        self.player._generations[other]=other.claim_control()
        other.shutdown.side_effect=RuntimeError("offline")
        with self.assertRaisesRegex(RuntimeError,"offline"):
            await self.player.finish(keep_movie=False)
        self.assertEqual(self.player._owned,{other})
        self.assertFalse(self.player._prepared)
        self.group.shutdown.assert_awaited_once_with("off")
        other.shutdown.side_effect=None
        await self.player.stop()
        self.group.shutdown.assert_awaited_once_with("off")
        self.assertFalse(self.player._owned)

    async def test_zero_brightness_does_not_start_movie(self):
        await self.prepare()
        await self.player.apply([{"targets": ["light.front"], "stored_movie": True}], 0)
        self.assertFalse(self.group.any_on())
        self.assertIsNone(self.group.native_effect)
        self.group.mode.assert_not_awaited()


    async def _orchestra_handoff(self, play, *, cleanup_on_error=True):
        """Exercise the real handoff with a controllable transport double."""
        import sys
        from types import ModuleType
        from unittest.mock import patch

        await self.player.prepare({**plan(["light.front"], movies=False), "variant": "symphony"})
        # The ordinary idle loop in this test fixture is an AsyncMock that
        # returns immediately. Use a genuinely pending task for readiness.
        if self.group.task:
            self.group.task.cancel()
            await asyncio.gather(self.group.task, return_exceptions=True)
        self.group.task = asyncio.create_task(asyncio.Event().wait())
        old_task = self.group.task
        module = ModuleType("_show_handoff_tests.orchestra_transport")
        module.OrchestraTransport = lambda *args: SimpleNamespace(
            play=play, sent=1, skipped=0)
        package = ModuleType("_show_handoff_tests")
        package.__path__ = []
        prepared = SimpleNamespace(score=SimpleNamespace(duration_ms=240000))
        with patch.dict(sys.modules, {package.__name__: package, module.__name__: module}):
            with patch.dict(show_ns, {"__package__": package.__name__}):
                try:
                    return await self.player.play_orchestra(
                        prepared, lambda: 0, cleanup_on_error=cleanup_on_error)
                finally:
                    self.assertTrue(old_task.done())

    async def test_orchestra_cancel_releases_group(self):
        entered = asyncio.Event()

        async def play(*args):
            entered.set()
            await asyncio.Event().wait()

        task = asyncio.create_task(self._orchestra_handoff(play))
        try:
            await asyncio.wait_for(entered.wait(), 2)
        finally:
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertFalse(self.group.active)
        self.assertFalse(self.group.hold_idle)
        self.assertIsNone(self.group.task)
        self.assertFalse(self.player._owned)
        self.group.shutdown.assert_awaited_once_with("off")

    async def test_orchestra_shutdown_failure_can_be_retried(self):
        async def play(*args):
            self.group.shutdown.side_effect = RuntimeError("controller offline")

        await self._orchestra_handoff(play)
        with self.assertRaisesRegex(RuntimeError, "controller offline"):
            await self.player.restore_orchestra_display()
        self.assertIn(self.group, self.player._owned)
        self.assertFalse(self.group.active)
        self.assertTrue(self.group.error)
        self.group.shutdown.side_effect = None
        await self.player.stop()
        self.assertFalse(self.player._owned)
        self.assertFalse(self.group.error)

    async def test_orchestra_lifecycle_can_stop_audio_before_failed_transport_cleanup(self):
        async def play(*args):
            raise RuntimeError("transport failed")

        with self.assertRaisesRegex(RuntimeError, "transport failed"):
            await self._orchestra_handoff(play, cleanup_on_error=False)
        # The caller receives the failure immediately, with ownership intact,
        # so it can stop audio and then release the controllers itself.
        self.group.shutdown.assert_not_awaited()
        self.assertIn(self.group, self.player._owned)
        self.assertIsNone(self.group.task)
        self.assertEqual(self.player.orchestra_stats, {"sent": 1, "skipped": 0})
        await self.player.stop()
        self.group.shutdown.assert_awaited_once_with("off")
        self.assertFalse(self.player._owned)

    async def test_orchestra_success_releases_group(self):
        async def play(*args):
            pass

        result = await self._orchestra_handoff(play)
        self.assertEqual(result, {"sent": 1, "skipped": 0})
        self.assertIn(self.group, self.player._owned)
        self.group.shutdown.assert_not_awaited()
        handover = await self.player.restore_orchestra_display()
        self.assertEqual(handover, {"restored_groups": 1, "unrestorable_groups": 0})
        self.assertFalse(self.player._owned)
        self.group.shutdown.assert_awaited_once_with("off")

    async def test_orchestra_unknown_native_scene_is_left_off_without_claiming_restoration(self):
        self.group.call.side_effect = None
        self.group.call.return_value = {"mode": "effect"}

        async def play(*args):
            pass

        await self._orchestra_handoff(play)
        handover = await self.player.restore_orchestra_display()
        self.assertEqual(handover, {"restored_groups": 0, "unrestorable_groups": 1})
        self.assertFalse(self.player._owned)
        self.assertFalse(self.group.active)
        self.assertIsNone(self.group.native_effect)
        self.group.shutdown.assert_awaited_once_with("off")

    async def test_orchestra_known_realtime_scene_is_counted_only_after_restore(self):
        self.group.active = True
        self.group.task = asyncio.create_task(asyncio.Event().wait())
        self.group.state["1"] = (True, 42, (1, 2, 3, 0))
        self.group.call.side_effect = None
        self.group.call.return_value = {"mode": "rt"}

        async def play(*args):
            pass

        await self._orchestra_handoff(play)
        handover = await self.player.restore_orchestra_display()
        self.assertEqual(handover, {"restored_groups": 1, "unrestorable_groups": 0})
        self.assertFalse(self.player._owned)
        self.assertTrue(self.group.active)
        self.assertEqual(self.group.state["1"], (True, 42, (1, 2, 3, 0)))


class MovieCatalogueRefreshTests(unittest.IsolatedAsyncioTestCase):
    async def test_truncated_name_and_uuid_local_ids(self):
        group = make_group()
        group.entities = []
        async def read(member, path, **kwargs):
            return {"movies": [{"unique_id": "shared", "id": int(member["mac"])+3,
                                "name": "Christmas Spiri"}]}
        group.call = read
        await Group.refresh_movies(group)
        self.assertEqual(group.movies, {"Movie: Christmas Spirit": {"0": 3, "1": 4}})
        self.assertEqual(group.movie_coverage, {"Christmas Spirit": 2})

    async def test_inconsistent_and_duplicate_movies_not_selectable_by_plain_name(self):
        group = make_group()
        group.entities = []
        async def read(member, path, **kwargs):
            return {"movies": [
                {"unique_id": "one", "id": 1, "name": "Christmas Spiri"},
                {"unique_id": "two", "id": 2, "name": "Christmas Spirit"},
                {"unique_id": "bad", "id": 3, "name": "A" if member["mac"] == "0" else "B"}]}
        group.call = read
        await Group.refresh_movies(group)
        self.assertEqual(set(group.movies), {"Movie: Christmas Spirit (one)", "Movie: Christmas Spirit (two)"})

    async def test_general_name_resolution(self):
        resolve = Group.resolve_movie
        movies = {"Movie: 123456789012345": {"0": 3}}
        self.assertEqual(resolve("Movie: 1234567890123456789", movies), "Movie: 123456789012345")
        self.assertIsNone(resolve("Movie: 12345678901234", movies))
        self.assertIsNone(resolve("Movie: 1234567890123456789", {"Movie: 123456789012345 (a)": {}, "Movie: 123456789012345 (b)": {}}))
        self.assertEqual(resolve("Movie: éééééééééé", {"Movie: ééééééé": {}}), "Movie: ééééééé")
        self.assertEqual(resolve("Movie: 1234567890123456789", {**movies, "Movie: 1234567890123456789": {}}), "Movie: 1234567890123456789")
