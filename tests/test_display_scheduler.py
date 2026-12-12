import asyncio
import importlib.util
import pathlib
import sys
import types
import unittest
from datetime import datetime
from unittest.mock import ANY, AsyncMock, Mock, patch

ROOT = pathlib.Path(__file__).resolve().parents[1] / "custom_components/twinkly_area_state"
PACKAGE = "_display_scheduler_test"
package = types.ModuleType(PACKAGE)
package.__path__ = [str(ROOT)]
sys.modules[PACKAGE] = package
from _display_scheduler_test.display_scheduler import DisplayScheduler
from _display_scheduler_test.display_profile import DisplayProfile


def group(key, effect="Movie: A"):
    entity = types.SimpleNamespace(entity_id=key, show_key=key,
                                   _attr_unique_id="physical_group_" + key)
    return types.SimpleNamespace(entities=[entity], members=[1, 2],
                                 native_effect=effect, active=False, error=False,
                                 native_brightness=80, control_generation=Mock(return_value=0),
                                 movies={"Movie: A": 1, "Movie: B": 2},
                                 scheduled_movie=AsyncMock(return_value=True))


class SchedulerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.front = group("light.twinkly_front")
        self.back = group("light.twinkly_conservatory", None)
        self.show = types.SimpleNamespace(status="idle", task=None,
                                          _lifecycle_lock=asyncio.Lock())
        self.maintenance = types.SimpleNamespace(enabled=False)
        self.ctx = {"show": self.show, "maintenance": self.maintenance,
                    "virtual_groups": [self.front, self.back]}
        self.scheduler = DisplayScheduler(None, self.ctx, None)
        self.scheduler.now = lambda: datetime(2026, 12, 3, 18)
        self.key = "light.twinkly_front"

    async def test_only_playing_groups_are_updated(self):
        await self.scheduler.tick()
        self.front.scheduled_movie.assert_awaited_once_with("Movie: A", "Movie: B", 191, expected_generation=0)
        self.back.scheduled_movie.assert_not_awaited()
        self.front.native_effect = None
        self.front.scheduled_movie.reset_mock()
        await self.scheduler.tick()
        self.front.scheduled_movie.assert_not_awaited()

    async def test_show_and_maintenance_suspend(self):
        for status in ("preparing", "ready", "starting", "running", "stopping"):
            self.show.status = status
            await self.scheduler.tick()
            self.assertFalse(await self.scheduler.flourish())
        self.show.status = "idle"
        self.maintenance.enabled = True
        await self.scheduler.tick()
        self.front.scheduled_movie.assert_not_awaited()

    async def test_manual_override_and_off(self):
        self.scheduler.manual(self.key, brightness=True)
        await self.scheduler.tick()
        self.front.scheduled_movie.assert_awaited_once_with("Movie: A", "Movie: B", 80, expected_generation=0)
        self.scheduler.manual(self.key, off=True)
        self.assertEqual(self.scheduler.state(self.key)["override"], 0)
        self.assertEqual(self.scheduler.state(self.key)["until"], 0)

    async def test_flourish_and_return(self):
        with patch(PACKAGE + ".display_scheduler.monotonic", return_value=100):
            self.assertTrue(await self.scheduler.flourish())
            await self.scheduler.tick()
        self.front.scheduled_movie.assert_awaited_once_with("Movie: A", "Movie: B", 255, expected_generation=0, still_requested=ANY)
        self.front.scheduled_movie.reset_mock()
        with patch(PACKAGE + ".display_scheduler.monotonic", return_value=221):
            await self.scheduler.tick()
        self.front.scheduled_movie.assert_awaited_once_with("Movie: A", "Movie: B", 191, expected_generation=0)
        self.back.scheduled_movie.assert_not_awaited()

    async def test_independent_profiles(self):
        self.back.native_effect = "Movie: B"
        self.scheduler.profiles["light.twinkly_conservatory"] = DisplayProfile(
            evening_max=60, evening_min=30, movies=("Movie: B",))
        await self.scheduler.tick()
        self.front.scheduled_movie.assert_awaited_once_with("Movie: A", "Movie: B", 191, expected_generation=0)
        self.back.scheduled_movie.assert_awaited_once_with("Movie: B", "Movie: B", 128, expected_generation=0)

    async def test_daylight_resume_and_manual_off(self):
        async def off(*, expected_generation):
            self.front.native_effect = None
        async def play(movie, level, *, expected_generation, still_requested):
            self.front.native_effect = movie
            return True
        self.front.native_off = AsyncMock(side_effect=off)
        self.front.resume_movie = AsyncMock(side_effect=play)
        with patch.object(self.scheduler, "daylight_blocked", return_value=True):
            await self.scheduler.tick()
        self.front.native_off.assert_awaited_once_with(expected_generation=0)
        self.assertIsNone(self.front.native_effect)
        with patch.object(self.scheduler, "daylight_blocked", return_value=False):
            await self.scheduler.tick()
        self.front.resume_movie.assert_awaited_once_with("Movie: A", 191, expected_generation=0, still_requested=ANY)
        with patch.object(self.scheduler, "daylight_blocked", return_value=True):
            await self.scheduler.tick()
        self.scheduler.manual(self.key, off=True)
        self.front.resume_movie.reset_mock()
        with patch.object(self.scheduler, "daylight_blocked", return_value=False):
            await self.scheduler.tick()
        self.front.resume_movie.assert_not_awaited()

    async def test_daylight_does_not_resume_after_hours(self):
        self.front.native_effect = None
        self.front.resume_movie = AsyncMock()
        self.scheduler.state(self.key)["daylight_resume"] = ("Movie: A", 0)
        self.scheduler.now = lambda: datetime(2026, 12, 3, 23)
        await self.scheduler.tick()
        self.front.resume_movie.assert_not_awaited()
        self.assertNotIn("daylight_resume", self.scheduler.state(self.key))


    async def test_house_cleanup_waits_for_worker_before_releasing_controller(self):
        self.scheduler.house_stop = asyncio.Event()
        restored = []
        async def worker():
            await self.scheduler.house_stop.wait()
            restored.append("worker")
        self.scheduler.house_task = asyncio.create_task(worker())
        self.scheduler.house_controller = types.SimpleNamespace(
            stop=AsyncMock(side_effect=lambda: restored.append("controller")))
        await self.scheduler.stop_house_flourish()
        self.assertEqual(restored, ["worker", "controller"])
        self.assertIsNone(self.scheduler.house_task)
        self.assertIsNone(self.scheduler.house_controller)

    async def test_house_cleanup_failure_retains_controller_for_retry(self):
        controller = types.SimpleNamespace(stop=AsyncMock(side_effect=[RuntimeError("offline"), None]))
        self.scheduler.house_controller = controller
        with self.assertRaisesRegex(RuntimeError, "offline"):
            await self.scheduler.stop_house_flourish()
        self.assertIs(self.scheduler.house_controller, controller)
        await self.scheduler.stop_house_flourish()
        self.assertIsNone(self.scheduler.house_controller)

    async def test_occupied_and_conservatory_do_not_start_house_worker(self):
        from _display_scheduler_test.house_flourish import HOUSEHOLD
        states = {key: types.SimpleNamespace(state="home") for key in HOUSEHOLD}
        states["zone.home"] = types.SimpleNamespace(state="4")
        self.scheduler.hass = types.SimpleNamespace(states=states)
        self.scheduler.start_house_flourish(self.key, self.front, object(), "Grand illumination", "Royal", 30)
        self.assertIsNone(self.scheduler.house_task)
        self.scheduler.start_house_flourish("light.twinkly_conservatory", self.back, object(), "Grand illumination", "Royal", 30)
        self.assertIsNone(self.scheduler.house_task)

    async def test_maintenance_tick_restores_house_worker(self):
        self.scheduler.house_stop = asyncio.Event()
        self.scheduler.house_task = asyncio.create_task(self.scheduler.house_stop.wait())
        controller = types.SimpleNamespace(stop=AsyncMock())
        self.scheduler.house_controller = controller
        self.maintenance.enabled = True
        await self.scheduler.tick()
        controller.stop.assert_awaited_once()
        self.assertIsNone(self.scheduler.house_task)


    async def test_daylight_hysteresis_and_delay(self):
        sensor = types.SimpleNamespace(state="50")
        self.scheduler.hass = types.SimpleNamespace(states={"sensor.drive_illuminance": sensor})
        self.scheduler.profiles[self.key] = DisplayProfile(daylight_lux=25, daylight_off_lux=40, daylight_off_minutes=5, daylight_min_on_minutes=0, daylight_min_off_minutes=0)
        def blocked(lux, clock):
            sensor.state = str(lux)
            with patch(PACKAGE + ".display_scheduler.monotonic", return_value=clock):
                return self.scheduler.daylight_blocked(self.key)
        self.assertTrue(blocked(50, 0))
        self.assertTrue(blocked(30, 300))
        self.assertTrue(blocked(24, 301))
        self.assertTrue(blocked(24, 600))
        self.assertFalse(blocked(24, 601))
        self.assertFalse(blocked(30, 1000))
        self.assertFalse(blocked(39, 1300))
        self.assertFalse(blocked(40, 1301))
        self.assertFalse(blocked(40, 1600))
        self.assertTrue(blocked(40, 1601))

    async def test_invalid_lux_interrupts_debounce(self):
        sensor = types.SimpleNamespace(state="50")
        self.scheduler.hass = types.SimpleNamespace(states={"sensor.drive_illuminance": sensor})
        self.scheduler.profiles[self.key] = DisplayProfile(daylight_lux=25, daylight_off_lux=40, daylight_off_minutes=5, daylight_min_on_minutes=0, daylight_min_off_minutes=0)
        for lux, clock, expected in [(50,0,True),(20,1,True),("unavailable",250,True),
                                     (20,301,True),(20,600,True),(20,601,False)]:
            sensor.state = str(lux)
            with patch(PACKAGE + ".display_scheduler.monotonic", return_value=clock):
                self.assertEqual(self.scheduler.daylight_blocked(self.key), expected)


    async def test_daylight_resume_retries_without_blocking_other_display(self):
        self.front.native_effect = None
        self.back.native_effect = "Movie: A"
        self.front.resume_movie = AsyncMock(side_effect=[RuntimeError("timeout"), True])
        state = self.scheduler.state(self.key)
        state["daylight_resume"] = ("Movie: A", 0)
        with patch(PACKAGE + ".display_scheduler.monotonic", return_value=100):
            with self.assertLogs(level="ERROR"):
                await self.scheduler.tick()
        self.assertEqual(state["daylight_resume"], ("Movie: A", 0))
        self.back.scheduled_movie.assert_awaited()
        with patch(PACKAGE + ".display_scheduler.monotonic", return_value=159):
            await self.scheduler.tick()
        self.assertEqual(self.front.resume_movie.await_count, 1)
        with patch(PACKAGE + ".display_scheduler.monotonic", return_value=160):
            await self.scheduler.tick()
        self.assertEqual(self.front.resume_movie.await_count, 2)
        self.assertNotIn("daylight_resume", state)

    async def test_dusk_dwell_and_asymmetric_confirmation(self):
        sensor = types.SimpleNamespace(state="50")
        self.scheduler.hass = types.SimpleNamespace(states={"sensor.drive_illuminance": sensor})
        self.scheduler.profiles[self.key] = DisplayProfile(daylight_lux=25, daylight_off_lux=45)
        def blocked(lux, clock):
            sensor.state = str(lux)
            with patch(PACKAGE + ".display_scheduler.monotonic", return_value=clock):
                return self.scheduler.daylight_blocked(self.key)
        self.assertTrue(blocked(50, 0))
        self.assertTrue(blocked(20, 1))
        self.assertFalse(blocked(20, 301))
        self.assertFalse(blocked(45, 302))
        self.assertFalse(blocked(45, 902))
        self.assertFalse(blocked("unavailable", 1000))
        self.assertFalse(blocked(45, 1001))
        self.assertFalse(blocked(45, 1501))
        self.assertTrue(blocked(45, 1601))
        self.assertTrue(blocked(20, 1602))
        self.assertTrue(blocked(20, 1902))
        self.assertFalse(blocked(20, 2201))

    async def test_rotation_failure_backoff_does_not_block_other_display(self):
        self.back.native_effect = "Movie: A"
        self.front.scheduled_movie.side_effect = [RuntimeError("offline"), RuntimeError("offline"), True]
        for clock, count in [(100,1),(105,1),(115,2),(140,2),(145,3)]:
            with patch(PACKAGE + ".display_scheduler.monotonic", return_value=clock):
                await self.scheduler.tick()
            self.assertEqual(self.front.scheduled_movie.await_count,count)
        self.assertEqual(self.scheduler.state(self.key)["communication_failures"],0)
        self.assertEqual(self.back.scheduled_movie.await_count,5)


    async def test_failed_flourish_retry_restores_without_native_effect(self):
        self.front.native_effect=None
        pending=self.front._flourish_recovery=("Movie: A",80)
        async def recover(level, *, expected_recovery):
            self.assertIs(expected_recovery, pending)
            self.front._flourish_recovery=None
            self.front.native_effect="Movie: A"
            return True
        self.front.recover_flourish=AsyncMock(side_effect=recover)
        self.scheduler.state(self.key)["retry_at"]=115
        self.back.native_effect="Movie: A"
        with patch(PACKAGE+".display_scheduler.monotonic",return_value=100):
            await self.scheduler.tick()
        self.front.recover_flourish.assert_not_awaited()
        self.back.scheduled_movie.assert_awaited()
        with patch(PACKAGE+".display_scheduler.monotonic",return_value=115):
            await self.scheduler.tick()
        self.front.recover_flourish.assert_awaited_once_with(191, expected_recovery=pending)
        self.assertEqual(self.scheduler.state(self.key)["mode"],"normal")

    async def test_failed_flourish_not_restored_after_hours(self):
        self.front.native_effect=None
        self.front._flourish_recovery=("Movie: A",80)
        self.front.recover_flourish=AsyncMock()
        self.front.native_off=AsyncMock()
        self.scheduler.now=lambda: datetime(2026,12,3,23)
        await self.scheduler.tick()
        self.front.recover_flourish.assert_not_awaited()
        self.front.native_off.assert_awaited_once_with(expected_recovery=self.front._flourish_recovery)


    async def test_daylight_off_failure_does_not_block_other_group(self):
        self.front.native_off=AsyncMock(side_effect=[RuntimeError("TimeoutError"),None])
        self.back.native_effect="Movie: A"
        with patch.object(self.scheduler,"daylight_blocked",side_effect=lambda k:k==self.key):
            for clock,count in [(100,1),(105,1),(115,2)]:
                with patch(PACKAGE+".display_scheduler.monotonic",return_value=clock):
                    await self.scheduler.tick()
                self.assertEqual(self.front.native_off.await_count,count)
        self.assertEqual(self.back.scheduled_movie.await_count,3)
        self.assertEqual(self.scheduler.state(self.key)["communication_failures"],0)

    async def test_stream_error_ends_flourish_early(self):
        token=object()
        self.front.native_effect=None
        self.front.active=True
        self.front.error=True
        self.front.flourish_render=(token,"Grand illumination",[],[],0,30,255,("Movie: A",80))
        self.front.end_flourish=AsyncMock()
        self.scheduler.state(self.key).update(custom=token,custom_end=200,until=200,custom_previous_level=80)
        with patch(PACKAGE+".display_scheduler.monotonic",return_value=100):
            await self.scheduler.tick()
        self.front.end_flourish.assert_awaited_once_with(token,191,restore=True)

    async def test_cancelled_house_worker_does_not_cancel_scheduler(self):
        self.scheduler.house_task = asyncio.create_task(asyncio.sleep(100))
        self.scheduler.house_task.cancel()
        controller = types.SimpleNamespace(stop=AsyncMock())
        self.scheduler.house_controller = controller
        await self.scheduler.stop_house_flourish()
        controller.stop.assert_awaited_once()
        self.assertIsNone(self.scheduler.house_task)
        self.assertIsNone(self.scheduler.house_controller)

    async def test_house_cleanup_failure_does_not_block_either_display(self):
        self.back.native_effect = "Movie: A"
        controller = types.SimpleNamespace(stop=AsyncMock(side_effect=[RuntimeError("offline"), None]))
        self.scheduler.house_controller = controller
        for clock, count in [(100, 1), (105, 1), (115, 2)]:
            with patch(PACKAGE+".display_scheduler.monotonic", return_value=clock):
                await self.scheduler.tick()
            self.assertEqual(controller.stop.await_count, count)
        self.assertIsNone(self.scheduler.house_controller)
        self.assertEqual(self.front.scheduled_movie.await_count, 3)
        self.assertEqual(self.back.scheduled_movie.await_count, 3)

    async def test_failed_house_cleanup_does_not_prevent_front_movie_restore(self):
        token = object()
        self.front.native_effect = None
        self.front.active = True
        self.front.flourish_render = (token, "Grand illumination", [], [], 0, 30, 255, ("Movie: A",80))
        self.front.end_flourish = AsyncMock()
        self.scheduler.state(self.key).update(custom=token, custom_end=100, until=100, custom_previous_level=80)
        self.scheduler.house_controller = types.SimpleNamespace(stop=AsyncMock(side_effect=RuntimeError("offline")))
        self.back.native_effect = "Movie: A"
        with patch(PACKAGE+".display_scheduler.monotonic", return_value=100):
            await self.scheduler.tick()
        self.front.end_flourish.assert_awaited_once_with(token,191,restore=True)
        self.back.scheduled_movie.assert_awaited_once()

    async def test_recovery_shutdown_retries_and_finishes_before_resume(self):
        self.front.native_effect = None
        pending = self.front._flourish_recovery = ("Movie: A",80)
        self.front.recover_flourish = AsyncMock()
        async def off(*, expected_recovery):
            self.assertIs(expected_recovery, pending)
            if self.front.native_off.await_count == 1:
                raise RuntimeError("TimeoutError")
            self.front._flourish_recovery = None
            return True
        self.front.native_off = AsyncMock(side_effect=off)
        self.front.resume_movie = AsyncMock()
        self.back.native_effect = "Movie: A"
        for clock, blocked, count in [(100,True,1),(105,False,1),(115,False,2),(120,False,2)]:
            with patch(PACKAGE+".display_scheduler.monotonic",return_value=clock):
                with patch.object(self.scheduler,"daylight_blocked",side_effect=lambda key: blocked and key == self.key):
                    await self.scheduler.tick()
            self.assertEqual(self.front.native_off.await_count,count)
        self.front.recover_flourish.assert_not_awaited()
        self.front.resume_movie.assert_awaited_once_with("Movie: A",191, expected_generation=0, still_requested=ANY)
        self.assertEqual(self.back.scheduled_movie.await_count,4)
        self.assertNotIn("recovery_shutdown",self.scheduler.state(self.key))

    async def test_overnight_recovery_shutdown_never_resumes_next_morning(self):
        self.front.native_effect = None
        pending = self.front._flourish_recovery = ("Movie: A",80)
        self.front.recover_flourish = AsyncMock()
        async def off(*, expected_recovery):
            if self.front.native_off.await_count == 1:
                raise RuntimeError("TimeoutError")
            self.front._flourish_recovery = None
            return True
        self.front.native_off = AsyncMock(side_effect=off)
        self.front.resume_movie = AsyncMock()
        for clock, hour, blocked in [(100,23,False),(115,6,True),(120,6,False)]:
            self.scheduler.now = lambda: datetime(2026,12,3,hour)
            with patch(PACKAGE+".display_scheduler.monotonic",return_value=clock):
                with patch.object(self.scheduler,"daylight_blocked",side_effect=lambda key: blocked and key==self.key):
                    await self.scheduler.tick()
        self.front.native_off.assert_awaited_with(expected_recovery=pending)
        self.assertEqual(self.front.native_off.await_count,2)
        self.front.recover_flourish.assert_not_awaited()
        self.front.resume_movie.assert_not_awaited()

    async def test_failed_daylight_flourish_end_retains_shutdown_request(self):
        token=object()
        pending=("Movie: A",80)
        self.front.native_effect=None
        self.front.active=True
        self.front.flourish_render=(token,"Grand illumination",[],[],0,30,255,pending)
        async def end(*args, **kwargs):
            self.front._flourish_recovery=pending
            self.front.active=False
            self.front.flourish_render=None
            raise RuntimeError("TimeoutError")
        self.front.end_flourish=AsyncMock(side_effect=end)
        self.front.native_off=AsyncMock(return_value=True)
        self.scheduler.state(self.key).update(custom=token,custom_end=200,until=200,custom_previous_level=80)
        with patch.object(self.scheduler,"daylight_blocked",side_effect=lambda key:key==self.key):
            with patch(PACKAGE+".display_scheduler.monotonic",return_value=100):
                await self.scheduler.tick()
            self.front.end_flourish.assert_awaited_once_with(token,191,restore=False,retry_off=True)
            self.assertTrue(self.scheduler.state(self.key)["recovery_shutdown"])
            with patch(PACKAGE+".display_scheduler.monotonic",return_value=115):
                await self.scheduler.tick()
        self.front.native_off.assert_awaited_once_with(expected_recovery=pending)

    async def test_superseded_flourish_token_does_not_schedule_daylight_resume(self):
        token=object()
        self.front.native_effect=None
        self.front.active=True
        self.front.flourish_render=(token,"Grand illumination",[],[],0,30,255,("Movie: A",80))
        async def end(*args, **kwargs):
            self.scheduler.manual(self.key,off=True)
            self.front.flourish_render=None
            self.front.active=False
            return False
        self.front.end_flourish=AsyncMock(side_effect=end)
        self.front.resume_movie=AsyncMock()
        self.scheduler.state(self.key).update(custom=token,custom_end=200,until=200,custom_previous_level=80)
        with patch.object(self.scheduler,"daylight_blocked",side_effect=lambda key:key==self.key):
            with patch(PACKAGE+".display_scheduler.monotonic",return_value=100):
                await self.scheduler.tick()
        self.assertNotIn("daylight_resume",self.scheduler.state(self.key))
        with patch(PACKAGE+".display_scheduler.monotonic",return_value=115):
            await self.scheduler.tick()
        self.front.resume_movie.assert_not_awaited()

class ClearBrightnessOverrideTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        SchedulerTests.setUp(self)
        self.call=types.SimpleNamespace(data={"entity_id":self.key})
        self.scheduler.store=types.SimpleNamespace(async_save=AsyncMock())
        self.scheduler.status_callback=Mock()
        self.front.native_off=AsyncMock()
        self.front.resume_movie=AsyncMock()

    async def test_clear_is_local_and_only_affects_selected_group(self):
        front=self.scheduler.state(self.key)
        back=self.scheduler.state("light.twinkly_conservatory")
        front.update(override=500,next=200,until=300,mode="normal",retry_at=120,
                     communication_failures=2)
        back.update(override=600,next=250)
        before=dict(front)
        before["override"]=0
        back_before=dict(back)
        await self.scheduler.clear_brightness_override(self.call)
        self.assertEqual(front,before)
        self.assertEqual(back,back_before)
        self.scheduler.store.async_save.assert_not_awaited()
        self.scheduler.status_callback.assert_called_once()
        self.front.scheduled_movie.assert_not_awaited()
        self.front.native_off.assert_not_awaited()
        self.front.resume_movie.assert_not_awaited()

    async def test_next_tick_updates_brightness_without_resetting_rotation(self):
        state=self.scheduler.state(self.key)
        state.update(override=500,next=200,mode="normal")
        with patch(PACKAGE+".display_scheduler.monotonic",return_value=100):
            await self.scheduler.clear_brightness_override(self.call)
            await self.scheduler.tick()
        self.front.scheduled_movie.assert_awaited_once_with("Movie: A","Movie: A",191,expected_generation=0)
        self.assertEqual(state["next"],200)
        self.assertEqual(state["override"],0)
        self.back.scheduled_movie.assert_not_awaited()

    async def test_off_display_is_not_revived(self):
        self.front.native_effect=None
        self.scheduler.state(self.key)["override"]=500
        await self.scheduler.clear_brightness_override(self.call)
        await self.scheduler.tick()
        self.front.scheduled_movie.assert_not_awaited()
        self.front.resume_movie.assert_not_awaited()
        self.front.native_off.assert_not_awaited()
        self.assertEqual(self.scheduler.state(self.key)["override"],0)

    async def test_show_or_maintenance_keeps_exclusive_control(self):
        for status,maintenance in (("running",False),("idle",True)):
            self.show.status=status
            self.maintenance.enabled=maintenance
            self.scheduler.state(self.key)["override"]=500
            await self.scheduler.clear_brightness_override(self.call)
            await self.scheduler.tick()
            self.assertEqual(self.scheduler.state(self.key)["override"],0)
        self.front.scheduled_movie.assert_not_awaited()
        self.front.native_off.assert_not_awaited()

    async def test_active_flourish_and_pending_recovery_unchanged(self):
        state=self.scheduler.state(self.key)
        token=object()
        pending=("Movie: A",80)
        self.front._flourish_recovery=pending
        self.front.flourish_render=(token,"Grand illumination",[],[],0,30,255,pending)
        state.update(override=500,custom=token,custom_end=200,until=300,
                     custom_previous_level=80)
        await self.scheduler.clear_brightness_override(self.call)
        self.assertIs(state["custom"],token)
        self.assertEqual(state["until"],300)
        self.assertIs(self.front._flourish_recovery,pending)
        self.assertIs(self.front.flourish_render[0],token)
        self.front.scheduled_movie.assert_not_awaited()

    async def test_new_manual_override_after_clear_still_wins(self):
        with patch(PACKAGE+".display_scheduler.monotonic",return_value=100):
            await self.scheduler.clear_brightness_override(self.call)
            self.scheduler.manual(self.key,brightness=True)
            await self.scheduler.tick()
        self.front.scheduled_movie.assert_awaited_once_with("Movie: A","Movie: B",80,expected_generation=0)
        self.assertEqual(self.scheduler.state(self.key)["override"],3700)

    async def test_unknown_or_individual_entity_is_rejected_without_changes(self):
        for key in ("light.nonexistent","light.twinkly_lounge"):
            with self.assertRaisesRegex(ValueError,"discovered physical group"):
                await self.scheduler.clear_brightness_override(types.SimpleNamespace(data={"entity_id":key}))
        self.assertEqual(self.scheduler.runtime,{})
        self.scheduler.status_callback.assert_not_called()
        self.scheduler.store.async_save.assert_not_awaited()

    async def test_clear_does_not_enable_disabled_profile_or_modify_duration(self):
        profile=DisplayProfile(enabled=False,override_minutes=45)
        self.scheduler.profiles[self.key]=profile
        self.scheduler.state(self.key)["override"]=500
        await self.scheduler.clear_brightness_override(self.call)
        await self.scheduler.tick()
        self.assertIs(self.scheduler.profile(self.key),profile)
        self.front.scheduled_movie.assert_not_awaited()
        self.assertEqual(self.scheduler.state(self.key)["override"],0)

class DisplayProfilePersistenceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        SchedulerTests.setUp(self)
        self.back_key="light.twinkly_conservatory"
        self.scheduler.store=types.SimpleNamespace(async_load=AsyncMock(return_value={}),
                                                   async_save=AsyncMock())
        self.scheduler.status_callback=Mock()

    def call(self,key=None,**profile):
        return types.SimpleNamespace(data={"entity_id":key or self.key,"profile":profile})

    async def test_concurrent_saves_merge_latest_profiles(self):
        entered=asyncio.Event()
        release=asyncio.Event()
        writes=[]
        async def save(data):
            writes.append(data)
            if len(writes)==1:
                entered.set()
                await release.wait()
        self.scheduler.store.async_save.side_effect=save
        first=asyncio.create_task(self.scheduler.configure(self.call(evening_max=90)))
        await asyncio.wait_for(entered.wait(),1)
        second=asyncio.create_task(self.scheduler.configure(self.call(self.back_key,evening_min=30)))
        third=asyncio.create_task(self.scheduler.configure(self.call(movie_seconds=90)))
        try:
            await asyncio.sleep(0)
            self.assertEqual(len(writes),1)
            self.assertEqual(self.scheduler.profile(self.key).evening_max,100)
        finally:
            release.set()
            await asyncio.gather(first,second,third)
        self.assertEqual(writes[-1][self.key]["evening_max"],90)
        self.assertEqual(writes[-1][self.key]["movie_seconds"],90)
        self.assertEqual(writes[-1][self.back_key]["evening_min"],30)
        self.assertEqual(self.scheduler.profile(self.key).movie_seconds,90)

    async def test_tick_and_profile_save_cannot_overlap(self):
        entered=asyncio.Event()
        release=asyncio.Event()
        async def movie(*args,**kwargs):
            entered.set()
            await release.wait()
            return True
        self.front.scheduled_movie.side_effect=movie
        tick=asyncio.create_task(self.scheduler.tick())
        await asyncio.wait_for(entered.wait(),1)
        save=asyncio.create_task(self.scheduler.configure(self.call(evening_min=30)))
        try:
            await asyncio.sleep(0)
            self.scheduler.store.async_save.assert_not_awaited()
        finally:
            release.set()
            await asyncio.gather(tick,save)
        self.scheduler.store.async_save.assert_awaited_once()
        self.assertEqual(self.scheduler.profile(self.key).evening_min,30)

    async def test_failed_save_does_not_publish_profile_or_reset_runtime(self):
        state=self.scheduler.state(self.key)
        state.update(override=500,next=200,daylight_candidate=True,daylight_since=100)
        before=dict(state)
        self.scheduler.store.async_save.side_effect=OSError("disk offline")
        with self.assertRaisesRegex(OSError,"disk offline"):
            await self.scheduler.configure(self.call(daylight_lux=20))
        self.assertEqual(self.scheduler.profile(self.key).daylight_lux,5)
        self.assertEqual(state,before)
        self.scheduler.status_callback.assert_not_called()

    async def test_brightness_only_save_does_not_reset_rotation_or_debounce(self):
        state=self.scheduler.state(self.key)
        state.update(override=500,next=200,daylight_candidate=True,daylight_since=100)
        before=dict(state)
        await self.scheduler.configure(self.call(evening_min=30))
        self.assertEqual(state,before)
        self.assertEqual(self.scheduler.profile(self.key).evening_min,30)

    async def test_daylight_policy_change_restarts_confirmation_not_dwell(self):
        state=self.scheduler.state(self.key)
        state.update(next=200,daylight_block=False,daylight_changed=25,
                     daylight_candidate=True,daylight_since=100)
        await self.scheduler.configure(self.call(daylight_off_lux=20))
        self.assertNotIn("daylight_candidate",state)
        self.assertNotIn("daylight_since",state)
        self.assertEqual(state["daylight_changed"],25)
        self.assertFalse(state["daylight_block"])
        self.assertEqual(state["next"],200)

    async def test_disable_discards_queued_resume_but_keeps_shutdown_cleanup(self):
        state=self.scheduler.state(self.key)
        state.update(daylight_resume=("Movie: A",0),requested_flourish="Bush chase",
                     recovery_shutdown=True,until=300,override=500)
        await self.scheduler.configure(self.call(enabled=False))
        self.assertNotIn("daylight_resume",state)
        self.assertNotIn("requested_flourish",state)
        self.assertTrue(state["recovery_shutdown"])
        self.assertEqual(state["until"],0)
        self.assertEqual(state["override"],500)

    async def test_unreadable_store_suspends_scheduling_and_prevents_overwrite(self):
        self.scheduler.store.async_load.side_effect=OSError("disk offline")
        with self.assertLogs(level="ERROR"):
            await self.scheduler.load()
        self.assertEqual(self.scheduler.profile_status(self.key),"storage_unreadable")
        self.assertFalse(self.scheduler.profile(self.key).enabled)
        self.assertFalse(self.scheduler.profile(self.key).daylight_enabled)
        self.assertFalse(self.scheduler.daylight_blocked(self.key))
        await self.scheduler.tick()
        self.front.scheduled_movie.assert_not_awaited()
        with self.assertRaisesRegex(ValueError,"storage unreadable"):
            await self.scheduler.configure(self.call(enabled=True))
        self.scheduler.store.async_save.assert_not_awaited()

    async def test_non_mapping_store_is_not_treated_as_empty(self):
        for value in ([],False,0,"",{"bad":None,1:{}}):
            self.scheduler.store.async_load.return_value=value
            with self.assertLogs(level="ERROR"):
                await self.scheduler.load()
            self.assertEqual(self.scheduler.profile_status(self.key),"storage_unreadable")
        self.scheduler.store.async_load.return_value=None
        await self.scheduler.load()
        self.assertEqual(self.scheduler.profile_status(self.key),"ok")
        self.assertTrue(self.scheduler.profile(self.key).enabled)

    async def test_bad_profile_is_isolated_and_preserved_until_explicit_repair(self):
        bad={"movie_seconds":-1,"unrecognized_field":"keep"}
        self.scheduler.store.async_load.return_value={self.key:bad,
                                                       self.back_key:{"evening_max":80}}
        with self.assertLogs(level="WARNING"):
            await self.scheduler.load()
        self.assertEqual(self.scheduler.profile_status(self.key),"invalid")
        self.assertFalse(self.scheduler.profile(self.key).enabled)
        self.assertEqual(self.scheduler.profile(self.back_key).evening_max,80)
        await self.scheduler.configure(self.call(self.back_key,evening_min=30))
        saved=self.scheduler.store.async_save.await_args.args[0]
        self.assertEqual(saved[self.key],bad)
        await self.scheduler.configure(self.call(enabled=True,daylight_enabled=True,movie_seconds=60))
        self.assertEqual(self.scheduler.profile_status(self.key),"ok")
        self.assertEqual(self.scheduler.profile(self.key).movie_seconds,60)
        self.assertNotIn("unrecognized_field",self.scheduler.store.async_save.await_args.args[0][self.key])
        self.assertEqual(self.scheduler.profile(self.back_key).evening_min,30)

    async def test_reloading_integration_refuses_profile_save(self):
        self.ctx["recovery_reloading"]=True
        with self.assertRaisesRegex(ValueError,"reloading"):
            await self.scheduler.configure(self.call(movie_seconds=90))
        self.scheduler.store.async_save.assert_not_awaited()

    async def test_noop_save_does_not_write_or_notify(self):
        await self.scheduler.configure(self.call(movie_seconds=60))
        self.scheduler.store.async_save.assert_not_awaited()
        self.scheduler.status_callback.assert_not_called()

class FlourishIntentTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        SchedulerTests.setUp(self)
        self.call=types.SimpleNamespace(data={"entity_id":self.key})

    async def test_stop_supersedes_waiting_flourish_movie_rotation(self):
        entered,released=asyncio.Event(),asyncio.Event()
        async def rotate(expected,effect,brightness,**kwargs):
            if "still_requested" in kwargs:
                entered.set()
                await released.wait()
                self.assertFalse(kwargs["still_requested"]())
                return False
            return True
        self.front.scheduled_movie.side_effect=rotate
        with patch(PACKAGE+".display_scheduler.monotonic",return_value=100):
            await self.scheduler.flourish(self.call)
            tick=asyncio.create_task(self.scheduler.tick())
            await asyncio.wait_for(entered.wait(),1)
            stop=asyncio.create_task(self.scheduler.stop_flourish(self.call))
            await asyncio.sleep(0)
            released.set()
            await asyncio.gather(tick,stop)
        state=self.scheduler.state(self.key)
        self.assertEqual(state["until"],0)
        self.assertEqual(state["mode"],"normal")
        self.assertNotIn("flourish_intent",state)

    async def test_new_equal_deadline_has_distinct_intent(self):
        with patch(PACKAGE+".display_scheduler.monotonic",return_value=100):
            await self.scheduler.flourish(self.call)
            state=self.scheduler.state(self.key)
            first=state["flourish_intent"]
            deadline=state["until"]
            await self.scheduler.flourish(self.call)
            self.assertEqual(state["until"],deadline)
            self.assertIsNot(state["flourish_intent"],first)

    async def test_manual_off_clears_requested_flourish(self):
        await self.scheduler.flourish(types.SimpleNamespace(data={
            "entity_id":self.key,"flourish":"Bush chase"}))
        self.scheduler.manual(self.key,off=True)
        state=self.scheduler.state(self.key)
        self.assertEqual(state["until"],0)
        self.assertNotIn("requested_flourish",state)
        self.assertNotIn("flourish_intent",state)

    async def test_stop_does_not_restart_hourly_flourish_in_same_minute(self):
        self.scheduler.profiles[self.key]=DisplayProfile(hourly_flourish=True)
        with patch(PACKAGE+".display_scheduler.monotonic",return_value=100):
            await self.scheduler.stop_flourish(self.call)
            await self.scheduler.tick()
        state=self.scheduler.state(self.key)
        self.assertEqual(state["until"],0)
        self.assertEqual(state["mode"],"normal")
        for call in self.front.scheduled_movie.await_args_list:
            self.assertNotIn("still_requested",call.kwargs)

    async def test_hourly_flourish_does_not_replace_active_manual_request(self):
        self.scheduler.profiles[self.key]=DisplayProfile(hourly_flourish=True)
        with patch(PACKAGE+".display_scheduler.monotonic",return_value=100):
            await self.scheduler.flourish(self.call)
            state=self.scheduler.state(self.key)
            intent=state["flourish_intent"]
            deadline=state["until"]
            await self.scheduler.tick()
        self.assertEqual(state["until"],deadline)
        self.assertIs(state["flourish_intent"],intent)

class DisplayHoursTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        SchedulerTests.setUp(self)
        self.front.native_off=AsyncMock(side_effect=self.off)
        self.front.resume_movie=AsyncMock()
        self.back.native_off=AsyncMock()
        self.state=self.scheduler.state(self.key)

    async def off(self, **kwargs):
        self.front.native_effect=None
        return True

    async def test_cutoff_is_inclusive_and_clears_manual_brightness_override(self):
        self.scheduler.now=lambda: datetime(2026,12,3,21,59)
        self.state["override"]=1000
        with patch(PACKAGE+".display_scheduler.monotonic",return_value=100):
            await self.scheduler.tick()
            self.front.native_off.assert_not_awaited()
            self.scheduler.now=lambda: datetime(2026,12,3,22)
            await self.scheduler.tick()
        self.front.native_off.assert_awaited_once_with(expected_generation=0)
        self.assertEqual(self.state["mode"],"off")
        self.assertEqual(self.state["override"],0)
        self.assertNotIn("daylight_resume",self.state)
        self.assertIsNone(self.front.native_effect)

    async def test_startup_after_hours_switches_off_without_rotating(self):
        for hour in (2,23):
            self.front.native_effect="Movie: A"
            self.front.native_off.reset_mock()
            self.scheduler.now=lambda: datetime(2026,12,3,hour)
            await self.scheduler.tick()
            self.front.native_off.assert_awaited_once_with(expected_generation=0)
        self.front.scheduled_movie.assert_not_awaited()

    async def test_independent_end_times_and_disabled_profiles(self):
        self.back.native_effect="Movie: B"
        self.scheduler.profiles["light.twinkly_conservatory"]=DisplayProfile(evening_end="23:00")
        self.scheduler.now=lambda: datetime(2026,12,3,22)
        await self.scheduler.tick()
        self.front.native_off.assert_awaited_once()
        self.back.native_off.assert_not_awaited()
        self.back.scheduled_movie.assert_awaited_once()
        self.front.native_effect="Movie: A"
        self.scheduler.profiles[self.key]=DisplayProfile(enabled=False)
        await self.scheduler.tick()
        self.front.native_off.assert_awaited_once()

    async def test_shutdown_retries_after_backoff_even_when_morning_arrives(self):
        self.front.native_off.side_effect=[RuntimeError("TimeoutError"),True]
        self.scheduler.now=lambda: datetime(2026,12,3,23)
        with patch(PACKAGE+".display_scheduler.monotonic",return_value=100):
            with self.assertLogs(level="ERROR"):
                await self.scheduler.tick()
        self.assertEqual(self.state["window_shutdown_generation"],0)
        self.assertEqual(self.state["mode"],"shutdown_pending")
        self.scheduler.now=lambda: datetime(2026,12,4,6)
        for clock,count in [(114,1),(115,2)]:
            with patch(PACKAGE+".display_scheduler.monotonic",return_value=clock):
                await self.scheduler.tick()
            self.assertEqual(self.front.native_off.await_count,count)
        self.assertNotIn("window_shutdown_generation",self.state)
        self.assertNotIn("daylight_resume",self.state)
        self.front.resume_movie.assert_not_awaited()
        self.front.scheduled_movie.assert_not_awaited()

    async def test_new_generation_supersedes_previous_night_shutdown_retry(self):
        self.scheduler.now=lambda: datetime(2026,12,4,6)
        self.state["window_shutdown_generation"]=0
        self.front.control_generation.return_value=1
        await self.scheduler.tick()
        self.front.native_off.assert_not_awaited()
        self.front.scheduled_movie.assert_awaited_once()
        self.assertNotIn("window_shutdown_generation",self.state)

    async def test_off_or_daylight_suspended_display_stays_off_at_next_start(self):
        self.front.native_effect=None
        self.state["daylight_resume"]=("Movie: A",0)
        self.scheduler.now=lambda: datetime(2026,12,3,22)
        with patch.object(self.scheduler,"daylight_blocked",return_value=True):
            await self.scheduler.tick()
        self.assertNotIn("daylight_resume",self.state)
        self.scheduler.now=lambda: datetime(2026,12,4,6)
        await self.scheduler.tick()
        self.front.resume_movie.assert_not_awaited()
        self.front.native_off.assert_not_awaited()

    async def test_cutoff_stops_custom_flourish_without_restoring_movie(self):
        token=object()
        self.front.active=True
        self.front.native_effect=None
        self.front.flourish_render=(token,"Grand illumination",[],[],0,30,255,("Movie: A",80))
        self.front.end_flourish=AsyncMock(return_value=True)
        self.state.update(custom=token,custom_end=200,until=200,custom_previous_level=80)
        self.scheduler.now=lambda: datetime(2026,12,3,22)
        with patch(PACKAGE+".display_scheduler.monotonic",return_value=100):
            await self.scheduler.tick()
        self.front.end_flourish.assert_awaited_once_with(token,64,restore=False,retry_off=True)
        self.assertEqual(self.state["mode"],"off")
        self.assertNotIn("daylight_resume",self.state)
        self.front.scheduled_movie.assert_not_awaited()

    async def test_cutoff_respects_show_maintenance_and_manual_realtime(self):
        self.scheduler.now=lambda: datetime(2026,12,3,23)
        self.show.status="running"
        await self.scheduler.tick()
        self.show.status="idle"
        self.maintenance.enabled=True
        await self.scheduler.tick()
        self.maintenance.enabled=False
        self.front.native_effect=None
        self.front.active=True
        await self.scheduler.tick()
        self.front.native_off.assert_not_awaited()
        self.front.scheduled_movie.assert_not_awaited()

    async def test_slow_first_display_does_not_use_stale_time_for_second(self):
        current=datetime(2026,12,3,21,59)
        self.scheduler.now=lambda: current
        self.back.native_effect="Movie: B"
        async def slow(*args,**kwargs):
            nonlocal current
            current=datetime(2026,12,3,22)
            return True
        self.front.scheduled_movie.side_effect=slow
        await self.scheduler.tick()
        self.back.native_off.assert_awaited_once_with(expected_generation=0)
        self.back.scheduled_movie.assert_not_awaited()
