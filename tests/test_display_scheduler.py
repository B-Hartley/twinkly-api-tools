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

    def test_startup_configuration_distinguishes_independent_profiles(self):
        back_key = "light.twinkly_conservatory"
        # Defaults are intentional opt-in, even when a group is playing.
        self.assertEqual(self.scheduler.startup_configuration(), {
            self.key: "manual_start_only", back_key: "manual_start_only"})
        self.scheduler.profiles[self.key] = DisplayProfile(auto_start=True)
        self.scheduler.profiles[back_key] = DisplayProfile(enabled=False, auto_start=True)
        self.assertEqual(self.scheduler.startup_configuration(), {
            self.key: "automatic_start", back_key: "scheduling_disabled"})
        self.front.native_effect = None
        self.scheduler.now = lambda: datetime(2026, 12, 3, 23)
        self.maintenance.enabled = True
        self.scheduler.manual_holds[self.key] = "2026-12-04T05:30"
        self.assertEqual(self.scheduler.startup_configuration()[self.key], "automatic_start")
        self.assertEqual(self.scheduler.runtime, {})
        self.front.scheduled_movie.assert_not_awaited()
        self.back.scheduled_movie.assert_not_awaited()

    def test_startup_configuration_distinguishes_invalid_storage_and_missing_groups(self):
        back_key = "light.twinkly_conservatory"
        self.scheduler.profiles[self.key] = DisplayProfile(auto_start=True)
        self.scheduler.invalid_profiles[back_key] = {"invalid": True}
        self.assertEqual(self.scheduler.startup_configuration(), {
            self.key: "automatic_start", back_key: "invalid"})
        self.scheduler.profile_storage_error = True
        self.assertEqual(self.scheduler.startup_configuration(), {
            self.key: "storage_unreadable", back_key: "storage_unreadable"})
        self.ctx["virtual_groups"] = []
        self.assertEqual(self.scheduler.startup_configuration(), {})

    async def test_only_playing_groups_are_updated(self):
        await self.scheduler.tick()
        self.front.scheduled_movie.assert_awaited_once_with("Movie: A", "Movie: B", 191, expected_generation=0, still_requested=ANY)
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
        self.front.scheduled_movie.assert_awaited_once_with("Movie: A", "Movie: B", 80, expected_generation=0, still_requested=ANY)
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
        self.front.scheduled_movie.assert_awaited_once_with("Movie: A", "Movie: B", 191, expected_generation=0, still_requested=ANY)
        self.back.scheduled_movie.assert_not_awaited()

    async def test_independent_profiles(self):
        self.back.native_effect = "Movie: B"
        self.scheduler.profiles["light.twinkly_conservatory"] = DisplayProfile(
            evening_max=60, evening_min=30, movies=("Movie: B",))
        await self.scheduler.tick()
        self.front.scheduled_movie.assert_awaited_once_with("Movie: A", "Movie: B", 191, expected_generation=0, still_requested=ANY)
        self.back.scheduled_movie.assert_awaited_once_with("Movie: B", "Movie: B", 128, expected_generation=0, still_requested=ANY)

    async def test_indoor_manual_daylight_is_scoped_and_expires(self):
        key = "light.twinkly_conservatory"
        self.scheduler.hass = types.SimpleNamespace(states={
            "sensor.drive_illuminance": types.SimpleNamespace(state="122")})
        self.scheduler.profiles[key] = DisplayProfile(auto_start=True, allow_manual_daylight=True)
        self.assertTrue(self.scheduler.daylight_blocked(key))
        self.assertFalse(self.scheduler.startup_requested(key, 0))
        self.front.native_effect = None
        self.back.native_off = AsyncMock()
        self.back.native_effect = "Movie: A"
        rev = self.scheduler.manual(key)
        await self.scheduler.manual_on_completed(key, rev)
        self.assertFalse(self.scheduler.daylight_blocked(key))
        self.assertTrue(self.scheduler.daylight_blocked(self.key))
        await self.scheduler.tick()
        self.back.native_off.assert_not_awaited()
        self.scheduler.manual(key, off=True)
        await self.scheduler.manual_on_completed(key, rev)
        self.assertTrue(self.scheduler.daylight_blocked(key))
        await self.scheduler.manual_on_completed(key, self.scheduler.manual(key))
        self.scheduler.now = lambda: datetime(2026, 12, 3, 22, 1)
        await self.scheduler.tick()
        self.back.native_off.assert_awaited_once()
        self.assertTrue(self.scheduler.daylight_blocked(key))

    async def test_daylight_resume_and_manual_off(self):
        self.scheduler.hass=types.SimpleNamespace(states={"sensor.drive_illuminance":types.SimpleNamespace(state="0")})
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
        self.scheduler.hass=types.SimpleNamespace(states={"sensor.drive_illuminance":types.SimpleNamespace(state="0")})
        self.front.native_effect = None
        self.back.native_effect = "Movie: A"
        self.front.resume_movie = AsyncMock(side_effect=[RuntimeError("timeout"), True])
        state = self.scheduler.state(self.key)
        state["daylight_resume"] = ("Movie: A", 0)
        with patch(PACKAGE + ".display_scheduler.monotonic", return_value=100):
            with self.assertLogs(level="ERROR"):
                await self.scheduler.tick()
        self.assertEqual(state["daylight_resume"], ("Movie: A", 0))
        self.assertEqual(state["communication_failures"], 1)
        self.assertEqual(state["retry_at"], 160)
        self.assertEqual(state["next"], 160)
        self.back.scheduled_movie.assert_awaited()
        with patch(PACKAGE + ".display_scheduler.monotonic", return_value=159):
            await self.scheduler.tick()
        self.assertEqual(self.front.resume_movie.await_count, 1)
        with patch(PACKAGE + ".display_scheduler.monotonic", return_value=160):
            await self.scheduler.tick()
        self.assertEqual(self.front.resume_movie.await_count, 2)
        self.assertNotIn("daylight_resume", state)
        self.assertEqual(state["communication_failures"], 0)
        self.assertEqual(state["retry_at"], 0)
        self.assertNotIn("transport_failure_since", state)

    async def test_daylight_resume_repeated_failures_use_bounded_backoff_and_classification(self):
        self.scheduler.hass = types.SimpleNamespace(states={
            "sensor.drive_illuminance": types.SimpleNamespace(state="0")})
        self.front.native_effect = None
        self.front._transient_transport = lambda exc: isinstance(exc, TimeoutError)
        state = self.scheduler.state(self.key)
        state["daylight_resume"] = ("Movie: A", 0)
        self.front.resume_movie = AsyncMock(side_effect=[
            TimeoutError("timed out"), TimeoutError("timed out"),
            RuntimeError("authentication rejected"), TimeoutError("timed out"),
            TimeoutError("timed out"), TimeoutError("timed out"),
            TimeoutError("timed out"), True])
        cases = ((100, 160, 100), (160, 220, 100), (220, 280, None),
                 (280, 400, 280), (400, 640, 280), (640, 940, 280),
                 (940, 1240, 280))
        for count, (clock, retry, since) in enumerate(cases, 1):
            with self.subTest(clock=clock):
                with patch(PACKAGE+".display_scheduler.monotonic", return_value=clock):
                    with self.assertLogs(level="ERROR"):
                        await self.scheduler.tick()
                    self.assertEqual(state["communication_failures"], count)
                    self.assertEqual(state["retry_at"], retry)
                    self.assertEqual(state["next"], retry)
                    self.assertEqual(state.get("transport_failure_since"), since)
                    self.assertEqual(self.scheduler.playback_diagnostics(
                        self.key, self.front, clock)["retry_seconds"], retry-clock)
                with patch(PACKAGE+".display_scheduler.monotonic", return_value=retry-1):
                    await self.scheduler.tick()
                self.assertEqual(self.front.resume_movie.await_count, count)
        with patch(PACKAGE+".display_scheduler.monotonic", return_value=1240):
            await self.scheduler.tick()
        self.assertNotIn("daylight_resume", state)
        self.assertNotIn("transport_failure_since", state)
        self.assertEqual(state["communication_failures"], 0)
        self.assertEqual(state["retry_at"], 0)

    async def test_daylight_resume_backoff_survives_brightness_change_or_group_error(self):
        self.scheduler.hass = types.SimpleNamespace(states={
            "sensor.drive_illuminance": types.SimpleNamespace(state="0")})
        self.front.native_effect = None
        state = self.scheduler.state(self.key)
        state["daylight_resume"] = ("Movie: A", 0)
        self.front.resume_movie = AsyncMock(side_effect=[TimeoutError("timed out"), True])
        with patch(PACKAGE+".display_scheduler.monotonic", return_value=100):
            with self.assertLogs(level="ERROR"):
                await self.scheduler.tick()
        pending = state["daylight_resume"]
        self.assertEqual(state["next"], 160)
        for clock, blocked, error in ((110, True, False), (120, False, True),
                                       (130, False, False)):
            self.front.error = error
            with patch(PACKAGE+".display_scheduler.monotonic", return_value=clock), \
                    patch.object(self.scheduler, "daylight_blocked", return_value=blocked):
                await self.scheduler.tick()
                self.assertIs(state["daylight_resume"], pending)
                self.assertEqual(state["next"], 160)
                self.assertEqual(state["retry_at"], 160)
                self.assertEqual(self.scheduler.playback_diagnostics(
                    self.key, self.front, clock)["retry_seconds"], 160-clock)
            self.front.resume_movie.assert_awaited_once()
        # Changing saved movie timing can legitimately reset next; it must
        # not bypass the communication backoff.
        state["next"] = 0
        with patch(PACKAGE+".display_scheduler.monotonic", return_value=159):
            await self.scheduler.tick()
            self.front.resume_movie.assert_awaited_once()
            diagnostic = self.scheduler.startup_diagnostics(
                self.key, self.front, self.scheduler.now(), 159)
            self.assertEqual(diagnostic["reason"], "retry_wait")
            self.assertEqual(diagnostic["retry_seconds"], 1)
            self.assertEqual(self.scheduler.playback_diagnostics(
                self.key, self.front, 159)["retry_seconds"], 1)
        with patch(PACKAGE+".display_scheduler.monotonic", return_value=160):
            await self.scheduler.tick()
        self.assertEqual(self.front.resume_movie.await_count, 2)
        self.assertNotIn("daylight_resume", state)
        self.assertEqual(state["retry_at"], 0)

    async def test_manual_off_during_daylight_resume_failure_does_not_reinstate_retry(self):
        self.scheduler.hass = types.SimpleNamespace(states={
            "sensor.drive_illuminance": types.SimpleNamespace(state="0")})
        self.front.native_effect = None
        state = self.scheduler.state(self.key)
        state["daylight_resume"] = ("Movie: A", 0)

        async def resume(*args, **kwargs):
            self.scheduler.manual(self.key, off=True)
            raise TimeoutError("timed out")

        self.front.resume_movie = AsyncMock(side_effect=resume)
        with patch(PACKAGE+".display_scheduler.monotonic", return_value=100):
            with self.assertLogs(level="ERROR"):
                await self.scheduler.tick()
        self.assertNotIn("daylight_resume", state)
        self.assertNotIn("transport_failure_since", state)
        self.assertEqual(state["communication_failures"], 0)
        self.assertEqual(state["retry_at"], 0)
        self.assertEqual(state["mode"], "off")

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
        async def recover(level, *, expected_recovery, still_requested):
            self.assertTrue(still_requested())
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
        self.front.recover_flourish.assert_awaited_once_with(191, expected_recovery=pending, still_requested=ANY)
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
        self.front.end_flourish.assert_awaited_once_with(token,191,restore=True,still_requested=ANY,restore_requested=ANY)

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
        self.front.end_flourish.assert_awaited_once_with(token,191,restore=True,still_requested=ANY,restore_requested=ANY)
        self.back.scheduled_movie.assert_awaited_once()

    async def test_recovery_shutdown_retries_and_finishes_before_resume(self):
        self.scheduler.hass=types.SimpleNamespace(states={"sensor.drive_illuminance":types.SimpleNamespace(state="0")})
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
            self.front.end_flourish.assert_awaited_once_with(token,191,restore=False,retry_off=True,still_requested=ANY)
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
        self.front.scheduled_movie.assert_awaited_once_with("Movie: A","Movie: A",191,expected_generation=0, still_requested=ANY)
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
        self.front.scheduled_movie.assert_awaited_once_with("Movie: A","Movie: B",80,expected_generation=0, still_requested=ANY)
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
            if brightness == 255:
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
            self.assertTrue(callable(call.kwargs["still_requested"]))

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
        self.front.end_flourish.assert_awaited_once_with(token,64,restore=False,retry_off=True,still_requested=ANY)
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

class AutomaticStartupTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        SchedulerTests.setUp(self)
        self.front.native_effect=None
        self.front.scheduled_start=AsyncMock(return_value=True)
        self.back.scheduled_start=AsyncMock(return_value=True)
        self.scheduler.hold_store=types.SimpleNamespace(async_load=AsyncMock(return_value={}),
                                                       async_save=AsyncMock())
        self.scheduler.hold_storage_status="ok"
        self.scheduler.profiles[self.key]=DisplayProfile(auto_start=True,daylight_enabled=False)
        self.state=self.scheduler.state(self.key)

    async def test_old_profiles_do_not_wake_off_displays(self):
        self.scheduler.profiles.clear()
        await self.scheduler.tick()
        self.front.scheduled_start.assert_not_awaited()
        self.back.scheduled_start.assert_not_awaited()

    async def test_only_opted_in_display_starts_at_its_scheduled_level(self):
        with patch(PACKAGE+".display_scheduler.monotonic",return_value=100):
            await self.scheduler.tick()
        self.front.scheduled_start.assert_awaited_once_with("Movie: A",191,
            expected_generation=0,still_requested=ANY)
        self.back.scheduled_start.assert_not_awaited()
        self.assertEqual(self.state["mode"],"normal")
        self.assertEqual(self.state["next"],160)

    async def test_last_automatic_activation_records_completed_start_not_current_playback(self):
        self.scheduler.now = lambda: datetime(2026, 12, 3, 6, 30, 7)
        self.assertIsNone(self.scheduler.startup_diagnostics(
            self.key, self.front, self.scheduler.now(), 100)["last_automatic_activation"])
        await self.scheduler.tick()
        expected = {"source": "automatic", "completed_at": "2026-12-03T06:30:07",
                    "movie": "Movie: A"}
        diagnostic = self.scheduler.startup_diagnostics(
            self.key, self.front, self.scheduler.now(), 100)
        self.assertEqual(diagnostic["last_automatic_activation"], expected)
        diagnostic["last_automatic_activation"]["movie"] = "changed"
        self.scheduler.manual(self.key, off=True)
        self.assertEqual(self.state["last_automatic_activation"], expected)
        self.assertNotIn("last_automatic_activation",
                         self.scheduler.state("light.twinkly_conservatory"))
        fresh = DisplayScheduler(None, self.ctx, None)
        self.assertNotIn("last_automatic_activation", fresh.state(self.key))

    async def test_refused_or_superseded_start_does_not_record_success(self):
        self.front.scheduled_start.return_value = False
        await self.scheduler.tick()
        self.assertNotIn("last_automatic_activation", self.state)
        self.state["retry_at"] = 0

        async def start(*args, **kwargs):
            self.scheduler.manual(self.key, off=True)
            return True

        self.front.scheduled_start.side_effect = start
        await self.scheduler.tick()
        self.assertNotIn("last_automatic_activation", self.state)

    async def test_window_is_start_inclusive_end_exclusive(self):
        self.scheduler.profiles[self.key]=DisplayProfile(auto_start=True,daylight_enabled=False,
            morning_start="06:30",morning_peak="08:00",evening_end="22:00")
        for hour,minute in ((0,0),(6,29),(22,0),(23,59)):
            self.scheduler.now=lambda:datetime(2026,12,3,hour,minute)
            await self.scheduler.tick()
        self.front.scheduled_start.assert_not_awaited()
        self.scheduler.now=lambda:datetime(2026,12,3,6,30)
        await self.scheduler.tick()
        self.front.scheduled_start.assert_awaited_once_with("Movie: A",64,
            expected_generation=0,still_requested=ANY)

    async def test_darkness_requires_full_confirmation_and_invalid_sensor_resets(self):
        sensor=types.SimpleNamespace(state="20")
        self.scheduler.hass=types.SimpleNamespace(states={"sensor.drive_illuminance":sensor})
        self.scheduler.profiles[self.key]=DisplayProfile(auto_start=True,daylight_lux=25,
            daylight_off_lux=40,daylight_minutes=5,daylight_min_off_minutes=0)
        for clock,value,count in ((0,"20",0),(299,"20",0),(300,"unavailable",0),
                                  (301,"20",0),(600,"20",0),(601,"20",1)):
            sensor.state=value
            with patch(PACKAGE+".display_scheduler.monotonic",return_value=clock):
                await self.scheduler.tick()
            self.assertEqual(self.front.scheduled_start.await_count,count)

    async def test_hysteresis_band_does_not_authorize_new_start(self):
        sensor=types.SimpleNamespace(state="20")
        self.scheduler.hass=types.SimpleNamespace(states={"sensor.drive_illuminance":sensor})
        self.scheduler.profiles[self.key]=DisplayProfile(auto_start=True,daylight_lux=25,daylight_off_lux=40)
        for clock,value in ((0,"20"),(301,"30"),(1000,"30")):
            sensor.state=value
            with patch(PACKAGE+".display_scheduler.monotonic",return_value=clock):
                await self.scheduler.tick()
        self.assertFalse(self.scheduler.daylight_blocked(self.key))
        self.front.scheduled_start.assert_not_awaited()

    async def test_darkness_can_be_confirmed_before_morning_start(self):
        self.scheduler.profiles[self.key]=DisplayProfile(auto_start=True,daylight_lux=25)
        self.scheduler.hass=types.SimpleNamespace(states={"sensor.drive_illuminance":types.SimpleNamespace(state="0")})
        self.scheduler.now=lambda:datetime(2026,12,3,5,24)
        with patch(PACKAGE+".display_scheduler.monotonic",return_value=0):
            await self.scheduler.tick()
        self.front.scheduled_start.assert_not_awaited()
        self.scheduler.now=lambda:datetime(2026,12,3,5,30)
        with patch(PACKAGE+".display_scheduler.monotonic",return_value=360):
            await self.scheduler.tick()
        self.front.scheduled_start.assert_awaited_once()

    async def test_bedside_off_expires_at_next_start(self):
        self.scheduler.profiles[self.key] = DisplayProfile(
            auto_start=True, daylight_enabled=False, morning_start="06:30",
            morning_peak="08:00", evening_start="15:30")
        for hour, minute, expiry in (
                (4, 10, "2026-12-03T06:30"), (6, 30, "2026-12-03T15:30"),
                (6, 35, "2026-12-03T15:30"), (15, 30, "2026-12-04T06:30"),
                (20, 0, "2026-12-04T06:30")):
            with self.subTest(hour=hour, minute=minute):
                self.scheduler.now = lambda: datetime(2026, 12, 3, hour, minute)
                self.scheduler.manual(self.key, off=True)
                self.assertEqual(self.scheduler.manual_holds[self.key], expiry)
                self.assertTrue(self.scheduler.manual_hold_active(self.key))
                self.assertFalse(self.scheduler.manual_hold_active(
                    self.key, datetime.fromisoformat(expiry)))

    async def test_early_double_click_allows_scheduled_start(self):
        self.scheduler.now = lambda: datetime(2026, 12, 3, 4, 10)
        self.scheduler.manual(self.key, off=True)
        await self.scheduler.tick()
        self.front.scheduled_start.assert_not_awaited()
        self.scheduler.now = lambda: datetime(2026, 12, 3, 5, 30)
        await self.scheduler.tick()
        self.front.scheduled_start.assert_awaited_once()

    async def test_legacy_hold_migrates_once_and_expires_before_evening_tick(self):
        self.scheduler.now = lambda: datetime(2026, 12, 3, 8, 30)
        store = self.scheduler.hold_store
        store.async_load.return_value = {self.key: "2026-12-03", "old": "2026-12-02"}
        await self.scheduler.load_manual_holds()
        store.async_save.assert_awaited_once_with({self.key: "2026-12-03T16:00"})
        self.scheduler.now = lambda: datetime(2026, 12, 3, 15, 59)
        await self.scheduler.tick()
        self.front.scheduled_start.assert_not_awaited()
        store.async_load.return_value = store.async_save.await_args.args[0]
        self.scheduler.now = lambda: datetime(2026, 12, 3, 16)
        await self.scheduler.load_manual_holds()
        await self.scheduler.tick()
        self.front.scheduled_start.assert_awaited_once()
        store.async_save.assert_awaited_once()

    async def test_friday_off_expires_at_saturday_start(self):
        self.scheduler.profiles[self.key] = DisplayProfile(
            auto_start=True, weekend_enabled=True, weekend_morning_start="07:00")
        self.scheduler.now = lambda: datetime(2026, 12, 4, 20)
        self.scheduler.manual(self.key, off=True)
        self.assertEqual(self.scheduler.manual_holds[self.key], "2026-12-05T07:00")

    async def test_manual_off_survives_reload_and_expires_next_local_day(self):
        self.scheduler.manual(self.key,off=True)
        self.assertTrue(await self.scheduler.save_manual_holds())
        saved=self.scheduler.hold_store.async_save.await_args.args[0]
        self.assertEqual(saved,{self.key:"2026-12-04T05:30"})
        fresh=DisplayScheduler(None,self.ctx,None,hold_store=self.scheduler.hold_store)
        fresh.profiles=dict(self.scheduler.profiles)
        fresh.now=self.scheduler.now
        fresh.hold_store.async_load.return_value=saved
        await fresh.load_manual_holds()
        self.assertTrue(fresh.manual_hold_active(self.key))
        await fresh.tick()
        self.front.scheduled_start.assert_not_awaited()
        fresh.now=lambda:datetime(2026,12,4,6)
        await fresh.tick()
        self.front.scheduled_start.assert_awaited_once()

    async def test_successful_on_clears_hold_but_stale_on_cannot_clear_new_off(self):
        self.scheduler.manual(self.key,off=True)
        old_on=self.scheduler.manual(self.key)
        self.scheduler.manual(self.key,off=True)
        await self.scheduler.manual_on_completed(self.key,old_on)
        self.assertTrue(self.scheduler.manual_hold_active(self.key))
        new_on=self.scheduler.manual(self.key)
        self.assertTrue(await self.scheduler.manual_on_completed(self.key,new_on))
        self.assertFalse(self.scheduler.manual_hold_active(self.key))
        self.assertEqual(self.scheduler.hold_store.async_save.await_args.args[0],{})

    async def test_off_holds_only_the_selected_display(self):
        back_key="light.twinkly_conservatory"
        self.scheduler.profiles[back_key]=DisplayProfile(auto_start=True,daylight_enabled=False)
        self.scheduler.manual(self.key,off=True)
        await self.scheduler.save_manual_holds()
        await self.scheduler.tick()
        self.front.scheduled_start.assert_not_awaited()
        self.back.scheduled_start.assert_awaited_once()

    async def test_invalid_hold_store_prevents_start_and_overwrite(self):
        for data in ([],{"front":"not-a-date"},{"front":20261203},{"front":"20261203"},{"front":"2026-12-03T25:00"},{"front":"2026-12-03T05:30Z"}):
            self.scheduler.hold_store.async_load.return_value=data
            with self.assertLogs(level="ERROR"):
                await self.scheduler.load_manual_holds()
            self.assertEqual(self.scheduler.hold_storage_status,"unreadable")
            await self.scheduler.tick()
        self.scheduler.manual(self.key,off=True)
        self.assertFalse(await self.scheduler.save_manual_holds())
        self.scheduler.hold_store.async_save.assert_not_awaited()
        self.front.scheduled_start.assert_not_awaited()

    async def test_storage_write_failure_suspends_starts_until_saved(self):
        self.scheduler.manual(self.key,off=True)
        self.scheduler.hold_store.async_save.side_effect=OSError("disk")
        with self.assertLogs(level="ERROR"):
            self.assertFalse(await self.scheduler.save_manual_holds())
        self.assertTrue(self.scheduler.manual_holds_dirty)
        self.assertEqual(self.scheduler.hold_storage_status,"save_failed")
        self.scheduler.now=lambda:datetime(2026,12,4,6)
        await self.scheduler.tick()
        self.front.scheduled_start.assert_not_awaited()
        self.scheduler.hold_store.async_save.side_effect=None
        self.assertTrue(await self.scheduler.save_manual_holds())
        self.assertFalse(self.scheduler.manual_holds_dirty)
        await self.scheduler.tick()
        self.front.scheduled_start.assert_awaited_once()

    async def test_concurrent_manual_holds_save_latest_snapshot(self):
        entered,released=asyncio.Event(),asyncio.Event()
        snapshots=[]
        async def save(data):
            snapshots.append(data)
            if len(snapshots)==1:
                entered.set()
                await released.wait()
        self.scheduler.hold_store.async_save.side_effect=save
        self.scheduler.manual(self.key,off=True)
        first=asyncio.create_task(self.scheduler.save_manual_holds())
        await asyncio.wait_for(entered.wait(),1)
        self.scheduler.manual("light.twinkly_conservatory",off=True)
        second=asyncio.create_task(self.scheduler.save_manual_holds())
        released.set()
        await asyncio.gather(first,second)
        self.assertEqual(snapshots[-1],{
            self.key:"2026-12-04T05:30","light.twinkly_conservatory":"2026-12-04T05:30"})
        self.assertFalse(self.scheduler.manual_holds_dirty)

    async def test_startup_preflight_rechecks_manual_off_and_end_time(self):
        for action in ("off","cutoff"):
            self.scheduler.now=lambda:datetime(2026,12,3,18)
            self.scheduler.manual_holds.clear()
            self.state.update(retry_at=0)
            async def start(*args,**kwargs):
                self.assertTrue(kwargs["still_requested"]())
                if action=="off":
                    self.scheduler.manual(self.key,off=True)
                else:
                    self.scheduler.now=lambda:datetime(2026,12,3,22)
                self.assertFalse(kwargs["still_requested"]())
                return False
            self.front.scheduled_start.side_effect=start
            await self.scheduler.tick()
            self.assertNotEqual(self.state["mode"],"normal")

    async def test_startup_failure_backs_off_without_blocking_other_group(self):
        self.back.native_effect="Movie: A"
        self.front.scheduled_start.side_effect=[RuntimeError("TimeoutError"),True]
        with patch(PACKAGE+".display_scheduler.monotonic",return_value=100):
            with self.assertLogs(level="ERROR"):
                await self.scheduler.tick()
        self.assertEqual(self.state["mode"],"startup_pending")
        for clock,count in ((114,1),(115,2)):
            with patch(PACKAGE+".display_scheduler.monotonic",return_value=clock):
                await self.scheduler.tick()
            self.assertEqual(self.front.scheduled_start.await_count,count)
        self.assertEqual(self.back.scheduled_movie.await_count,3)

    async def test_external_playback_refusal_is_throttled(self):
        self.front.scheduled_start.return_value=False
        for clock,count in ((100,1),(159,1),(160,2)):
            with patch(PACKAGE+".display_scheduler.monotonic",return_value=clock):
                await self.scheduler.tick()
            self.assertEqual(self.front.scheduled_start.await_count,count)
        self.assertEqual(self.state["mode"],"startup_waiting")

    async def test_show_maintenance_and_realtime_do_not_auto_start(self):
        for status,maintenance,active,error in (("running",False,False,False),
            ("error",False,False,False),("idle",True,False,False),
            ("idle",False,True,False),("idle",False,False,True)):
            self.show.status=status
            self.maintenance.enabled=maintenance
            self.front.active=active
            self.front.error=error
            await self.scheduler.tick()
        self.front.scheduled_start.assert_not_awaited()

    async def test_failed_save_requires_ack_even_if_hold_returns_to_saved_snapshot(self):
        self.scheduler.manual(self.key,off=True)
        self.scheduler.hold_store.async_save.side_effect=OSError("uncertain write")
        with self.assertLogs(level="ERROR"):
            self.assertFalse(await self.scheduler.save_manual_holds())
        self.scheduler.hold_store.async_save.side_effect=None
        revision=self.scheduler.manual(self.key)
        self.assertTrue(await self.scheduler.manual_on_completed(self.key,revision))
        self.assertEqual(self.scheduler.hold_store.async_save.await_count,2)
        self.assertEqual(self.scheduler.hold_store.async_save.await_args.args[0],{})
        self.assertEqual(self.scheduler.hold_storage_status,"ok")

    async def test_show_pause_restarts_startup_darkness_confirmation(self):
        self.scheduler.profiles[self.key]=DisplayProfile(auto_start=True,daylight_lux=25)
        self.scheduler.hass=types.SimpleNamespace(states={"sensor.drive_illuminance":types.SimpleNamespace(state="0")})
        for clock,status,count in ((0,"idle",0),(200,"running",0),(600,"idle",0),(899,"idle",0),(900,"idle",1)):
            self.show.status=status
            with patch(PACKAGE+".display_scheduler.monotonic",return_value=clock):
                await self.scheduler.tick()
            self.assertEqual(self.front.scheduled_start.await_count,count)

class WeekendScheduleTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        SchedulerTests.setUp(self)
        self.saturday=datetime(2026,12,12,18)
        self.scheduler.now=lambda:self.saturday
        self.front.native_off=AsyncMock(return_value=True)
        self.back.native_off=AsyncMock(return_value=True)
        self.front.resume_movie=AsyncMock(return_value=True)
        self.front.scheduled_start=AsyncMock(return_value=True)
        self.back.scheduled_start=AsyncMock(return_value=True)
        self.scheduler.hold_storage_status="ok"
        self.scheduler.profiles[self.key]=DisplayProfile(
            auto_start=True,daylight_enabled=False,weekend_enabled=True,
            weekend_morning_start="08:00",weekend_morning_peak="09:00",
            weekend_evening_end="23:00",weekend_evening_max=50,
            weekend_evening_min=25,weekend_flourish_start="17:00",
            weekend_flourish_end="22:30")

    async def test_weekend_cutoffs_are_independent(self):
        self.back.native_effect="Movie: B"
        self.saturday=datetime(2026,12,12,22)
        await self.scheduler.tick()
        self.front.native_off.assert_not_awaited()
        self.front.scheduled_movie.assert_awaited_once()
        self.back.native_off.assert_awaited_once_with(expected_generation=0)
        self.saturday=datetime(2026,12,12,23)
        await self.scheduler.tick()
        self.front.native_off.assert_awaited_once_with(expected_generation=0)

    async def test_weekend_startup_uses_local_morning_boundary(self):
        self.front.native_effect=None
        for when,count in ((datetime(2026,12,12,7,59),0),
                           (datetime(2026,12,12,8),1)):
            self.saturday=when
            await self.scheduler.tick()
            self.assertEqual(self.front.scheduled_start.await_count,count)
        self.front.scheduled_start.assert_awaited_once_with("Movie: A",64,
            expected_generation=0,still_requested=ANY)
        self.back.scheduled_start.assert_not_awaited()

    async def test_weekend_brightness_is_used_for_movie_rotation(self):
        await self.scheduler.tick()
        # 50% to 25% over seven hours from 16:00; at 18:00 rounds to 43%.
        self.front.scheduled_movie.assert_awaited_once_with("Movie: A","Movie: B",110,
                                                           expected_generation=0, still_requested=ANY)

    async def test_weekend_flourish_request_uses_effective_hours(self):
        self.saturday=datetime(2026,12,12,16,30)
        self.assertFalse(await self.scheduler.flourish())
        self.saturday=datetime(2026,12,12,22,29)
        self.assertTrue(await self.scheduler.flourish())
        self.saturday=datetime(2026,12,12,22,30)
        self.assertFalse(await self.scheduler.flourish())

    async def test_monday_returns_to_weekday_cutoff(self):
        self.saturday=datetime(2026,12,13,22,30)
        await self.scheduler.tick()
        self.front.native_off.assert_not_awaited()
        self.saturday=datetime(2026,12,14,22,30)
        await self.scheduler.tick()
        self.front.native_off.assert_awaited_once()

    async def test_paused_scheduler_drops_previous_day_daylight_resume(self):
        self.front.native_effect=None
        self.scheduler.profiles[self.key]=DisplayProfile(weekend_enabled=True)
        state=self.scheduler.state(self.key)
        state["schedule_date"]=datetime(2026,12,11).date()
        state["daylight_resume"]=("Movie: A",0)
        state["until"]=1000
        await self.scheduler.tick()
        self.assertNotIn("daylight_resume",state)
        self.assertEqual(state["until"],0)
        self.front.resume_movie.assert_not_awaited()
        self.front.scheduled_start.assert_not_awaited()

    async def test_startup_rechecks_weekend_date_after_preflight(self):
        self.front.native_effect=None
        async def start(*args,**kwargs):
            self.assertTrue(kwargs["still_requested"]())
            self.saturday=datetime(2026,12,14,18)
            self.assertFalse(kwargs["still_requested"]())
            return False
        self.front.scheduled_start.side_effect=start
        await self.scheduler.tick()
        self.assertNotEqual(self.scheduler.state(self.key)["mode"],"normal")

    async def test_weekend_partial_save_preserves_other_fields_and_displays(self):
        self.scheduler.store=types.SimpleNamespace(async_save=AsyncMock())
        before=self.scheduler.profile(self.key)
        back_key="light.twinkly_conservatory"
        back=DisplayProfile(weekend_enabled=True,weekend_evening_end="21:30")
        self.scheduler.profiles[back_key]=back
        await self.scheduler.configure(types.SimpleNamespace(data={"entity_id":self.key,
            "profile":{"weekend_evening_min":None,"weekend_morning_min":40}}))
        saved=self.scheduler.profile(self.key)
        self.assertEqual(saved.weekend_morning_min,40)
        self.assertIsNone(saved.weekend_evening_min)
        self.assertEqual(saved.weekend_evening_end,before.weekend_evening_end)
        self.assertEqual(saved.morning_start,before.morning_start)
        self.assertEqual(self.scheduler.profile(back_key),back)
        persisted=self.scheduler.store.async_save.await_args.args[0]
        self.assertEqual(DisplayProfile(**persisted[self.key]),saved)

class RecoveryIntentTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        SchedulerTests.setUp(self)
        self.state=self.scheduler.state(self.key)
        self.token=object()
        self.front.native_effect=None
        self.front.active=True
        self.front.flourish_render=(self.token,"Grand illumination",[],[],0,30,255,("Movie: A",80))
        self.front.end_flourish=AsyncMock(return_value=True)
        self.state.update(custom=self.token,custom_end=100,until=100,custom_previous_level=80)

    async def test_manual_off_during_house_cleanup_does_not_recreate_daylight_resume(self):
        async def house():
            self.scheduler.manual(self.key,off=True)
            self.front.flourish_render=None
            self.front.active=False
        self.scheduler._try_stop_house_flourish=AsyncMock(side_effect=house)
        self.back.native_effect="Movie: B"
        with patch.object(self.scheduler,"daylight_blocked",side_effect=lambda k:k==self.key):
            with patch(PACKAGE+".display_scheduler.monotonic",return_value=100):
                await self.scheduler.tick()
        self.front.end_flourish.assert_not_awaited()
        self.assertNotIn("daylight_resume",self.state)
        self.assertNotIn("recovery_shutdown",self.state)
        self.assertEqual(self.state["mode"],"off")
        self.back.scheduled_movie.assert_awaited_once()

    async def test_house_cleanup_crosses_cutoff_without_reviving_movie(self):
        current=datetime(2026,12,3,21,59)
        self.scheduler.now=lambda:current
        async def house():
            nonlocal current
            current=datetime(2026,12,3,22)
        self.scheduler._try_stop_house_flourish=AsyncMock(side_effect=house)
        with patch(PACKAGE+".display_scheduler.monotonic",return_value=100):
            await self.scheduler.tick()
        self.front.end_flourish.assert_awaited_once_with(self.token,64,restore=False,
                                                       retry_off=True,still_requested=ANY)
        self.assertEqual(self.state["mode"],"off")
        self.assertNotIn("daylight_resume",self.state)

    async def test_manual_off_during_end_failure_does_not_publish_stale_failure(self):
        async def end(*args,**kwargs):
            self.scheduler.manual(self.key,off=True)
            raise RuntimeError("TimeoutError")
        self.front.end_flourish.side_effect=end
        with patch(PACKAGE+".display_scheduler.monotonic",return_value=100):
            with self.assertLogs(level="ERROR"):
                await self.scheduler.tick()
        self.assertEqual(self.state["mode"],"off")
        self.assertEqual(self.state["communication_failures"],0)
        self.assertEqual(self.state["retry_at"],0)
        self.assertNotIn("daylight_resume",self.state)

    async def test_topology_quarantine_discards_only_its_automatic_intents(self):
        self.front._stream_topology_changed="controller replaced"
        self.front.error=True
        self.front.active=False
        self.front.flourish_render=None
        self.front.native_off=AsyncMock()
        self.front.recover_flourish=AsyncMock()
        self.front.scheduled_start=AsyncMock()
        self.front.resume_movie=AsyncMock()
        self.state.update(daylight_resume=("Movie: A",0),window_shutdown_generation=0,
                          recovery_shutdown=True,transport_failure_since=10,override=300)
        self.back.native_effect="Movie: B"
        self.scheduler._try_stop_house_flourish=AsyncMock()
        await self.scheduler.tick()
        self.assertEqual(self.state["mode"],"rescan_required")
        for key in ("daylight_resume","window_shutdown_generation","recovery_shutdown",
                    "custom","transport_failure_since"):
            self.assertNotIn(key,self.state)
        self.assertEqual(self.state["override"],0)
        for operation in (self.front.native_off,self.front.recover_flourish,
                          self.front.scheduled_start,self.front.resume_movie,self.front.end_flourish):
            operation.assert_not_awaited()
        self.scheduler._try_stop_house_flourish.assert_awaited_once()
        self.back.scheduled_movie.assert_awaited_once()

    async def test_external_stream_release_prevents_automatic_start(self):
        self.front._stream_release_reason="External mode: movie"
        self.front.active=False
        self.front.flourish_render=None
        self.front.scheduled_start=AsyncMock()
        self.scheduler.profiles[self.key]=DisplayProfile(auto_start=True,daylight_enabled=False)
        self.scheduler.hold_storage_status="ok"
        await self.scheduler.tick()
        self.assertEqual(self.state["mode"],"external_control")
        self.front.scheduled_start.assert_not_awaited()

    async def test_disabled_profile_preserves_pending_flourish_without_writes(self):
        self.front.active=False
        self.front.flourish_render=None
        pending=self.front._flourish_recovery=("Movie: A",80)
        self.front.cancel_flourish_recovery=Mock()
        self.front.recover_flourish=AsyncMock(return_value=True)
        self.front.native_off=AsyncMock()
        self.scheduler.profiles[self.key]=DisplayProfile(enabled=False)
        await self.scheduler.tick()
        self.assertEqual(self.state["mode"],"recovery_paused")
        self.assertIs(self.front._flourish_recovery,pending)
        self.front.cancel_flourish_recovery.assert_not_called()
        self.front.recover_flourish.assert_not_awaited()
        self.front.native_off.assert_not_awaited()
        self.scheduler.profiles[self.key]=DisplayProfile()
        await self.scheduler.tick()
        self.front.recover_flourish.assert_awaited_once_with(191,expected_recovery=pending,still_requested=ANY)

class SchedulerUnloadTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        SchedulerTests.setUp(self)
        self.ctx["unloading"]=True
        self.scheduler.hold_store=types.SimpleNamespace(async_save=AsyncMock())
        self.scheduler.hold_storage_status="ok"

    async def test_unloading_rejects_new_intent_and_skips_tick(self):
        self.assertFalse(self.scheduler.idle())
        with self.assertRaisesRegex(ValueError,"unloading"):
            self.scheduler.manual(self.key,off=True)
        with self.assertRaisesRegex(ValueError,"unloading"):
            await self.scheduler.configure(types.SimpleNamespace(data={"entity_id":self.key,"profile":{}}))
        with self.assertRaisesRegex(ValueError,"unloading"):
            await self.scheduler.clear_brightness_override(types.SimpleNamespace(data={"entity_id":self.key}))
        await self.scheduler.tick()
        self.front.scheduled_movie.assert_not_awaited()
        self.scheduler.start()
        self.assertIsNone(self.scheduler.task)

    async def test_flush_pending_manual_holds(self):
        self.scheduler.manual_holds[self.key]="2026-12-04T05:30"
        await self.scheduler.flush_manual_holds()
        self.scheduler.hold_store.async_save.assert_awaited_once_with({self.key:"2026-12-04T05:30"})
        self.assertFalse(self.scheduler.manual_holds_dirty)

    async def test_flush_reports_failed_hold_save(self):
        self.scheduler.manual_holds[self.key]="2026-12-04T05:30"
        self.scheduler.hold_store.async_save.side_effect=OSError("disk offline")
        with self.assertLogs(level="ERROR"),self.assertRaisesRegex(RuntimeError,"not been saved"):
            await self.scheduler.flush_manual_holds()
        self.assertTrue(self.scheduler.manual_holds_dirty)

    async def test_flush_resolves_uncertain_save_even_when_snapshot_matches(self):
        self.scheduler.hold_storage_status="save_failed"
        await self.scheduler.flush_manual_holds()
        self.scheduler.hold_store.async_save.assert_awaited_once_with({})
        self.assertEqual(self.scheduler.hold_storage_status,"ok")

    async def test_flush_waits_for_inflight_write_then_saves_newer_snapshot(self):
        entered,released=asyncio.Event(),asyncio.Event()
        writes=[]
        async def save(data):
            writes.append(data)
            if len(writes)==1:
                entered.set()
                await released.wait()
        self.scheduler.hold_store.async_save.side_effect=save
        self.scheduler.manual_holds[self.key]="2026-12-04T05:30"
        first=asyncio.create_task(self.scheduler.save_manual_holds())
        await asyncio.wait_for(entered.wait(),1)
        self.scheduler.manual_holds.clear()
        flush=asyncio.create_task(self.scheduler.flush_manual_holds())
        await asyncio.sleep(0)
        self.assertFalse(flush.done())
        released.set()
        await asyncio.gather(first,flush)
        self.assertEqual(writes,[{self.key:"2026-12-04T05:30"},{}])
        self.assertFalse(self.scheduler.manual_holds_dirty)

class StartupDiagnosticTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        SchedulerTests.setUp(self)
        self.front.native_effect=None
        self.front.resume_movie=AsyncMock(return_value=True)
        self.front.scheduled_start=AsyncMock(return_value=True)
        self.sensor=types.SimpleNamespace(state="0")
        self.scheduler.hass=types.SimpleNamespace(states={"sensor.drive_illuminance":self.sensor})
        self.scheduler.hold_storage_status="ok"
        self.scheduler.profiles[self.key]=DisplayProfile(auto_start=True,daylight_lux=25,
            daylight_off_lux=40,daylight_minutes=5,daylight_min_off_minutes=0)
        self.state=self.scheduler.state(self.key)

    def diagnostic(self,clock=100):
        return self.scheduler.startup_diagnostics(self.key,self.front,self.scheduler.now(),clock)

    async def test_diagnostic_is_read_only_and_reports_darkness_confirmation(self):
        self.state["startup_dark_since"]=50
        before=dict(self.state)
        result=self.diagnostic()
        self.assertEqual(result["reason"],"confirming_darkness")
        self.assertEqual(result["darkness_remaining_seconds"],250)
        self.assertEqual(result["lux"],0)
        self.assertEqual(self.state,before)
        self.assertEqual(self.diagnostic(350)["reason"],"ready_for_preflight")
        self.front.scheduled_start.assert_not_awaited()

    async def test_diagnostic_distinguishes_lux_failure_and_hysteresis_band(self):
        for value,reason in (("unavailable","sensor_unavailable"),("nan","sensor_unavailable"),
                             ("-1","sensor_unavailable"),("25","too_bright"),("35","too_bright")):
            self.sensor.state=value
            self.assertEqual(self.diagnostic()["reason"],reason)
        self.sensor.state="10"
        self.state["daylight_block"]=True
        self.assertEqual(self.diagnostic()["reason"],"daylight_blocked")

    async def test_diagnostic_distinguishes_policy_ownership_and_retry(self):
        self.state["startup_dark_since"]=-300
        self.scheduler.manual_holds[self.key]="2026-12-04T05:30"
        self.assertEqual(self.diagnostic()["reason"],"manual_off")
        self.scheduler.manual_holds.clear()
        self.scheduler.hold_storage_status="save_failed"
        self.assertEqual(self.diagnostic()["reason"],"storage_unavailable")
        self.scheduler.hold_storage_status="ok"
        self.maintenance.enabled=True
        self.assertEqual(self.diagnostic()["reason"],"maintenance")
        self.maintenance.enabled=False
        self.show.status="running"
        self.assertEqual(self.diagnostic()["reason"],"show_busy")
        self.show.status="error"
        self.assertEqual(self.diagnostic()["reason"],"show_error")
        self.show.status="idle"
        self.front._stream_topology_changed="replaced"
        self.assertEqual(self.diagnostic()["reason"],"rescan_required")
        self.front._stream_topology_changed=None
        self.front.error=True
        self.assertEqual(self.diagnostic()["reason"],"uncertain_state")
        self.front.error=False
        self.state["retry_at"]=120
        self.assertEqual(self.diagnostic()["reason"],"retry_wait")
        self.assertEqual(self.diagnostic()["retry_seconds"],20)
        self.front.movies={}
        self.assertEqual(self.diagnostic(121)["reason"],"no_movies")
        self.scheduler.now=lambda:datetime(2026,12,3,22)
        self.assertEqual(self.diagnostic()["reason"],"outside_hours")
        self.ctx["unloading"]=True
        self.assertEqual(self.diagnostic()["reason"],"unloading")

    async def test_daylight_resume_waits_for_valid_dark_reading_even_without_auto_start(self):
        self.scheduler.profiles[self.key]=DisplayProfile(auto_start=False,daylight_lux=25,daylight_off_lux=40)
        resume=self.state["daylight_resume"]=("Movie: A",0)
        self.state["daylight_block"]=False
        for value in ("unavailable","nan","25","35"):
            self.sensor.state=value
            await self.scheduler.tick()
            self.assertIs(self.state["daylight_resume"],resume)
            self.front.resume_movie.assert_not_awaited()
        self.assertEqual(self.diagnostic()["source"],"daylight_resume")
        self.sensor.state="20"
        await self.scheduler.tick()
        self.front.resume_movie.assert_awaited_once_with("Movie: A",191,
            expected_generation=0,still_requested=ANY)
        self.assertNotIn("daylight_resume",self.state)
        self.assertEqual(self.diagnostic()["last_automatic_activation"], {
            "source": "daylight_resume", "completed_at": "2026-12-03T18:00:00",
            "movie": "Movie: A"})

    async def test_invalid_lux_during_resume_preflight_keeps_pending_intent(self):
        resume=self.state["daylight_resume"]=("Movie: A",0)
        async def preflight(*args,**kwargs):
            self.assertTrue(kwargs["still_requested"]())
            self.sensor.state="unavailable"
            self.assertFalse(kwargs["still_requested"]())
            return False
        self.front.resume_movie.side_effect=preflight
        await self.scheduler.tick()
        self.assertIs(self.state["daylight_resume"],resume)
        self.assertEqual(self.diagnostic()["reason"],"sensor_unavailable")
        self.assertIsNone(self.diagnostic()["last_automatic_activation"])
        self.front.resume_movie.side_effect=None
        self.sensor.state="0"
        await self.scheduler.tick()
        self.assertEqual(self.front.resume_movie.await_count,2)
        self.assertNotIn("daylight_resume",self.state)

    async def test_external_mode_refusal_discards_resume_not_retries(self):
        self.state["daylight_resume"]=("Movie: A",0)
        self.front.resume_movie.return_value=False
        await self.scheduler.tick()
        self.assertNotIn("daylight_resume",self.state)
        self.front.resume_movie.assert_awaited_once()


class OrdinaryRotationIntentTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        SchedulerTests.setUp(self)
        self.scheduler.profiles[self.key] = DisplayProfile(daylight_enabled=False)
        self.state = self.scheduler.state(self.key)

    async def test_cutoff_during_preflight_does_not_publish_rotation(self):
        async def delayed(*args, still_requested, **kwargs):
            self.assertTrue(still_requested())
            self.scheduler.now = lambda: datetime(2026, 12, 3, 22)
            self.assertFalse(still_requested())
            return False
        self.front.scheduled_movie.side_effect = delayed
        await self.scheduler.tick()
        self.assertEqual(self.state["next"], 0)
        self.assertNotEqual(self.state["mode"], "normal")

    async def test_new_flourish_supersedes_waiting_normal_rotation(self):
        async def delayed(*args, still_requested, **kwargs):
            self.assertTrue(still_requested())
            await self.scheduler.flourish()
            self.assertFalse(still_requested())
            return False
        self.front.scheduled_movie.side_effect = delayed
        await self.scheduler.tick()
        self.assertGreater(self.state["until"], 0)
        self.assertEqual(self.state["next"], 0)

    async def test_manual_off_during_rotation_failure_keeps_new_intent(self):
        async def delayed(*args, still_requested, **kwargs):
            self.scheduler.manual(self.key, off=True)
            self.assertFalse(still_requested())
            raise RuntimeError("offline")
        self.front.scheduled_movie.side_effect = delayed
        await self.scheduler.tick()
        self.assertEqual(self.state["communication_failures"], 0)
        self.assertEqual(self.state["mode"], "off")

    async def test_manual_off_during_custom_flourish_start_failure_keeps_new_intent(self):
        self.back.native_effect = "Movie: B"

        async def failed(*args, still_requested, **kwargs):
            self.assertTrue(still_requested())
            self.scheduler.manual(self.key, off=True)
            self.assertFalse(still_requested())
            raise TimeoutError("controller timed out")

        self.front.begin_flourish = AsyncMock(side_effect=failed)
        with patch(PACKAGE + ".display_scheduler.monotonic", return_value=100), \
                patch(PACKAGE + ".display_scheduler.zones_for", return_value=[object()]):
            await self.scheduler.flourish(types.SimpleNamespace(data={"entity_id": self.key}))
            with self.assertLogs(level="ERROR"):
                await self.scheduler.tick()
        self.front.begin_flourish.assert_awaited_once()
        self.assertEqual(self.state["mode"], "off")
        self.assertEqual(self.state["until"], 0)
        self.assertEqual(self.state["next"], 0)
        self.assertEqual(self.state["retry_at"], 0)
        self.assertEqual(self.state["communication_failures"], 0)
        self.assertNotIn("transport_failure_since", self.state)
        self.back.scheduled_movie.assert_awaited_once()

    async def test_replacement_flourish_does_not_inherit_failed_start_backoff(self):
        call = types.SimpleNamespace(data={"entity_id": self.key, "flourish": "Candy cane"})
        replacement = types.SimpleNamespace(data={"entity_id": self.key, "flourish": "Grand illumination"})

        async def failed(*args, still_requested, **kwargs):
            self.assertTrue(still_requested())
            await self.scheduler.flourish(replacement)
            self.assertFalse(still_requested())
            raise TimeoutError("controller timed out")

        self.front.begin_flourish = AsyncMock(side_effect=failed)
        with patch(PACKAGE + ".display_scheduler.monotonic", return_value=100), \
                patch(PACKAGE + ".display_scheduler.zones_for", return_value=[object()]):
            await self.scheduler.flourish(call)
            original = self.state["flourish_intent"]
            with self.assertLogs(level="ERROR"):
                await self.scheduler.tick()
            self.assertIsNot(self.state["flourish_intent"], original)
            self.assertEqual(self.state["requested_flourish"], "Grand illumination")
            self.assertEqual(self.state["next"], 0)
            self.assertGreater(self.state["until"], 100)
            self.assertEqual(self.state.get("retry_at", 0), 0)
            self.assertEqual(self.state.get("communication_failures", 0), 0)
            self.assertNotIn("transport_failure_since", self.state)

    async def test_current_flourish_start_failure_retains_backoff(self):
        self.front.begin_flourish = AsyncMock(side_effect=TimeoutError("controller timed out"))
        with patch(PACKAGE + ".display_scheduler.monotonic", return_value=100), \
                patch(PACKAGE + ".display_scheduler.zones_for", return_value=[object()]):
            await self.scheduler.flourish(types.SimpleNamespace(data={"entity_id": self.key}))
            with self.assertLogs(level="ERROR"):
                await self.scheduler.tick()
        self.front.begin_flourish.assert_awaited_once()
        self.assertEqual(self.state["until"], 0)
        self.assertEqual(self.state["next"], 160)
        self.assertEqual(self.state["retry_at"], 115)
        self.assertEqual(self.state["communication_failures"], 1)
        self.assertEqual(self.state["transport_failure_since"], 100)

    async def test_resume_automatic_brightness_cancels_queued_override(self):
        self.scheduler.manual(self.key, brightness=True)
        async def delayed(*args, still_requested, **kwargs):
            self.assertTrue(still_requested())
            await self.scheduler.clear_brightness_override(
                types.SimpleNamespace(data={"entity_id": self.key}))
            self.assertFalse(still_requested())
            return False
        self.front.scheduled_movie.side_effect = delayed
        await self.scheduler.tick()
        self.assertEqual(self.state["override"], 0)
        self.assertEqual(self.state["next"], 0)

    async def test_disabled_auto_start_does_not_accrue_darkness(self):
        self.state["startup_dark_since"] = 10
        await self.scheduler.tick()
        self.assertNotIn("startup_dark_since", self.state)

    async def test_enabling_auto_start_restarts_darkness_confirmation(self):
        self.scheduler.store = types.SimpleNamespace(async_save=AsyncMock())
        self.state["startup_dark_since"] = 10
        await self.scheduler.configure(types.SimpleNamespace(data={
            "entity_id": self.key, "profile": {"auto_start": True}}))
        self.assertNotIn("startup_dark_since", self.state)


class PendingFlourishIntentTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        SchedulerTests.setUp(self)
        self.front.native_effect = None
        self.pending = self.front._flourish_recovery = ("Movie: A", 80)
        self.front.native_off = AsyncMock(return_value=True)
        self.scheduler.profiles[self.key] = DisplayProfile(daylight_enabled=False)
        self.state = self.scheduler.state(self.key)

    async def test_cutoff_cancels_restore_and_next_tick_switches_off(self):
        async def restore(level, *, expected_recovery, still_requested):
            self.assertTrue(still_requested())
            self.scheduler.now = lambda: datetime(2026, 12, 3, 22)
            self.assertFalse(still_requested())
            return False
        self.front.recover_flourish = AsyncMock(side_effect=restore)
        await self.scheduler.tick()
        self.assertIs(self.front._flourish_recovery, self.pending)
        self.assertEqual(self.state["mode"], "recovering")
        await self.scheduler.tick()
        self.front.native_off.assert_awaited_once_with(expected_recovery=self.pending)

    async def test_daylight_change_cancels_restore(self):
        async def restore(level, *, expected_recovery, still_requested):
            self.assertTrue(still_requested())
            self.blocked = True
            self.assertFalse(still_requested())
            return False
        self.blocked = False
        self.front.recover_flourish = AsyncMock(side_effect=restore)
        with patch.object(self.scheduler, "daylight_blocked", side_effect=lambda key: self.blocked):
            await self.scheduler.tick()
            await self.scheduler.tick()
        self.front.native_off.assert_awaited_once_with(expected_recovery=self.pending)
        self.assertEqual(self.state["daylight_resume"][0], "Movie: A")

    async def test_manual_off_supersedes_restore(self):
        async def restore(level, *, expected_recovery, still_requested):
            self.assertTrue(still_requested())
            self.scheduler.manual(self.key, off=True)
            self.assertFalse(still_requested())
            return False
        self.front.recover_flourish = AsyncMock(side_effect=restore)
        await self.scheduler.tick()
        self.assertEqual(self.state["mode"], "off")

    async def test_brightness_override_clear_cancels_restore(self):
        self.scheduler.manual(self.key, brightness=True)
        async def restore(level, *, expected_recovery, still_requested):
            self.assertEqual(level, 80)
            self.assertTrue(still_requested())
            await self.scheduler.clear_brightness_override(
                types.SimpleNamespace(data={"entity_id": self.key}))
            self.assertFalse(still_requested())
            return False
        self.front.recover_flourish = AsyncMock(side_effect=restore)
        await self.scheduler.tick()
        self.assertEqual(self.state["override"], 0)
        self.assertIs(self.front._flourish_recovery, self.pending)


class ActiveFlourishEndIntentTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        RecoveryIntentTests.setUp(self)
        self.scheduler.profiles[self.key] = DisplayProfile(daylight_enabled=False)
        # The fixture represents an expired flourish. Use an absolute zero
        # deadline, not a value dependent on the runner's monotonic uptime.
        self.state.update(custom_end=0, until=0)

    async def test_deferred_end_before_controller_lock_keeps_active_token(self):
        async def end(token, level, *, restore, still_requested, restore_requested):
            self.assertTrue(restore)
            self.assertTrue(still_requested())
            self.assertTrue(restore_requested())
            self.scheduler.now = lambda: datetime(2026, 12, 3, 22)
            self.assertFalse(restore_requested())
            return False
        self.front.end_flourish.side_effect = end
        with patch(PACKAGE+".display_scheduler.monotonic", return_value=100):
            await self.scheduler.tick()
        self.assertIs(self.state["custom"], self.token)
        self.front.end_flourish.side_effect = None
        with patch(PACKAGE+".display_scheduler.monotonic", return_value=105):
            await self.scheduler.tick()
        self.front.end_flourish.assert_awaited_with(
            self.token, 64, restore=False, retry_off=True, still_requested=ANY)

    async def test_deferred_end_after_detach_keeps_pending_recovery(self):
        pending = self.front.flourish_render[-1]
        async def end(token, level, *, restore, still_requested, restore_requested):
            self.front.flourish_render = None
            self.front.active = False
            self.front._flourish_recovery = pending
            self.scheduler.now = lambda: datetime(2026, 12, 3, 22)
            self.assertFalse(restore_requested())
            return False
        self.front.end_flourish.side_effect = end
        self.front.native_off = AsyncMock(return_value=True)
        with patch(PACKAGE+".display_scheduler.monotonic", return_value=100):
            await self.scheduler.tick()
        self.assertIsNone(self.state["custom"])
        self.assertEqual(self.state["mode"], "recovering")
        self.assertIs(self.front._flourish_recovery, pending)
        with patch(PACKAGE+".display_scheduler.monotonic", return_value=105):
            await self.scheduler.tick()
        self.front.native_off.assert_awaited_once_with(expected_recovery=pending)

    async def test_override_clear_during_end_invalidates_old_level(self):
        self.scheduler.manual(self.key, brightness=True)
        async def end(token, level, *, restore, still_requested, restore_requested):
            self.assertEqual(level, 80)
            self.assertTrue(restore_requested())
            await self.scheduler.clear_brightness_override(
                types.SimpleNamespace(data={"entity_id": self.key}))
            self.assertFalse(restore_requested())
            return False
        self.front.end_flourish.side_effect = end
        await self.scheduler.tick()
        self.front.end_flourish.assert_awaited_once()
        self.assertIs(self.state["custom"], self.token)
        self.assertEqual(self.state["override"], 0)

    async def test_manual_off_invalidates_restore_after_token_consumed(self):
        async def end(token, level, *, restore, still_requested, restore_requested):
            self.front.flourish_render = None
            self.assertTrue(restore_requested())
            self.scheduler.manual(self.key, off=True)
            self.assertFalse(restore_requested())
            return False
        self.front.end_flourish.side_effect = end
        await self.scheduler.tick()
        self.front.end_flourish.assert_awaited_once()
        self.assertEqual(self.state["mode"], "off")
        self.assertNotIn("custom", self.state)


class QueuedFlourishRecoveryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        ActiveFlourishEndIntentTests.setUp(self)
        self.scheduler.profiles[self.key] = DisplayProfile(
            daylight_enabled=False, custom_flourishes=("Candy cane",))
        self.scheduler.start_house_flourish = Mock()
        self.back.native_effect = "Movie: B"
        self.pending = self.front.flourish_render[-1]
        self.next_token = object()
        self.front.begin_flourish = AsyncMock(return_value=self.next_token)

        async def recover(level, *, expected_recovery, still_requested):
            self.assertIs(expected_recovery, self.pending)
            self.assertTrue(still_requested())
            self.front._flourish_recovery = None
            self.front.native_effect = "Movie: A"
            return True

        async def switch_off(*, expected_recovery):
            self.assertIs(expected_recovery, self.pending)
            self.front._flourish_recovery = None
            self.front.native_effect = None
            return True

        self.front.recover_flourish = AsyncMock(side_effect=recover)
        self.front.native_off = AsyncMock(side_effect=switch_off)
        async def switch_off_other(*, expected_generation):
            self.back.native_effect = None
            return True
        self.back.native_off = AsyncMock(side_effect=switch_off_other)

    def replace_during_end(self, requested, outcome):
        async def end(token, level, *, restore, still_requested, restore_requested):
            self.assertTrue(restore)
            self.assertTrue(still_requested())
            await self.scheduler.flourish(types.SimpleNamespace(data={
                "entity_id": self.key, "flourish": requested}))
            self.queued_intent = self.state["flourish_intent"]
            self.queued_deadline = self.state["until"]
            self.front.flourish_render = None
            self.front.active = False
            if outcome == "success":
                self.front.native_effect = "Movie: A"
                return True
            self.front._flourish_recovery = self.pending
            if outcome == "failure":
                raise TimeoutError("controller timed out")
            return False
        self.front.end_flourish.side_effect = end

    async def tick_at(self, clock):
        with patch(PACKAGE+".display_scheduler.monotonic", return_value=clock), \
                patch(PACKAGE+".display_scheduler.zones_for", return_value=[object()]):
            await self.scheduler.tick()

    def assert_queued(self, requested):
        self.assertIn("requested_flourish", self.state)
        self.assertEqual(self.state["requested_flourish"], requested)
        self.assertIs(self.state["flourish_intent"], self.queued_intent)
        self.assertEqual(self.state["until"], self.queued_deadline)
        self.assertEqual(self.queued_deadline, 220)

    def assert_replacement_started(self):
        self.front.begin_flourish.assert_awaited_once()
        self.assertEqual(self.front.begin_flourish.await_args.args[1], "Candy cane")
        self.assertIs(self.state["custom"], self.next_token)
        self.assertEqual(self.state["until"], self.queued_deadline)
        self.assertNotIn("requested_flourish", self.state)

    async def test_replacement_waits_for_failed_cleanup_then_starts_after_recovery(self):
        for requested in ("Candy cane", None):
            with self.subTest(requested=requested):
                self.setUp()
                self.replace_during_end(requested, "failure")
                with self.assertLogs(level="ERROR"):
                    await self.tick_at(100)
                self.assert_queued(requested)
                self.assertIs(self.front._flourish_recovery, self.pending)
                self.assertEqual(self.state["retry_at"], 115)
                self.assertEqual(self.state["communication_failures"], 1)
                self.back.scheduled_movie.assert_awaited_once()
                await self.tick_at(114)
                self.front.recover_flourish.assert_not_awaited()
                self.front.begin_flourish.assert_not_awaited()
                self.assert_queued(requested)
                await self.tick_at(115)
                self.front.recover_flourish.assert_awaited_once()
                self.front.begin_flourish.assert_not_awaited()
                self.assert_queued(requested)
                self.assertEqual(self.state["retry_at"], 0)
                self.assertEqual(self.state["communication_failures"], 0)
                await self.tick_at(116)
                self.assert_replacement_started()

    async def test_replacement_survives_deferred_end_after_stream_detach(self):
        for requested in ("Candy cane", None):
            with self.subTest(requested=requested):
                self.setUp()
                self.replace_during_end(requested, "deferred")
                await self.tick_at(100)
                self.assertIs(self.front._flourish_recovery, self.pending)
                self.assertIsNone(self.state["custom"])
                self.assert_queued(requested)
                await self.tick_at(105)
                self.front.recover_flourish.assert_awaited_once()
                self.assert_queued(requested)
                await self.tick_at(106)
                self.assert_replacement_started()

    async def test_replacement_after_successful_end_starts_on_next_tick(self):
        for requested in ("Candy cane", None):
            with self.subTest(requested=requested):
                self.setUp()
                self.replace_during_end(requested, "success")
                await self.tick_at(100)
                self.assert_queued(requested)
                self.front.begin_flourish.assert_not_awaited()
                await self.tick_at(101)
                self.assert_replacement_started()
                self.front.recover_flourish.assert_not_awaited()

    async def test_expiry_or_stop_cancels_queued_request_without_losing_recovery(self):
        for cancellation in ("expiry", "stop"):
            with self.subTest(cancellation=cancellation):
                self.setUp()
                self.replace_during_end("Candy cane", "failure")
                with self.assertLogs(level="ERROR"):
                    await self.tick_at(100)
                if cancellation == "stop":
                    with patch(PACKAGE+".display_scheduler.monotonic", return_value=101):
                        await self.scheduler.stop_flourish(
                            types.SimpleNamespace(data={"entity_id": self.key}))
                    self.assertIs(self.front._flourish_recovery, self.pending)
                    self.assertEqual(self.state["retry_at"], 115)
                resume_clock = 221 if cancellation == "expiry" else 115
                await self.tick_at(resume_clock)
                self.front.recover_flourish.assert_awaited_once()
                self.assertNotIn("requested_flourish", self.state)
                self.assertEqual(self.state["until"], 0)
                await self.tick_at(resume_clock+1)
                self.front.begin_flourish.assert_not_awaited()
                self.assertEqual(self.front.native_effect, "Movie: A")

    async def test_committed_daylight_or_cutoff_cancels_queued_request(self):
        for shutdown in ("daylight", "cutoff"):
            with self.subTest(shutdown=shutdown):
                self.setUp()
                self.replace_during_end("Candy cane", "failure")
                with self.assertLogs(level="ERROR"):
                    await self.tick_at(100)
                if shutdown == "cutoff":
                    self.scheduler.now = lambda: datetime(2026, 12, 3, 22)
                with patch.object(self.scheduler, "daylight_blocked",
                                  side_effect=lambda key: shutdown == "daylight" and key == self.key):
                    await self.tick_at(101)
                self.assertTrue(self.state["recovery_shutdown"])
                self.assertNotIn("requested_flourish", self.state)
                self.assertEqual(self.state["until"], 0)
                self.front.native_off.assert_not_awaited()
                # The shutdown stays committed even if daylight clears during backoff.
                await self.tick_at(115)
                self.front.native_off.assert_awaited_once_with(expected_recovery=self.pending)
                self.front.recover_flourish.assert_not_awaited()
                self.front.begin_flourish.assert_not_awaited()
                self.assertIsNone(self.front._flourish_recovery)

    async def test_request_during_pending_shutdown_cannot_revive_after_daylight_resume(self):
        for fails in (False, True):
            with self.subTest(shutdown_fails=fails):
                self.setUp()
                # Native playback may already be restored while brightness
                # cleanup is still pending, but committed shutdown wins.
                self.front.active = False
                self.front.flourish_render = None
                self.front.native_effect = "Movie: A"
                self.front._flourish_recovery = self.pending
                self.state.update(custom=None, until=0, recovery_shutdown=True,
                                  daylight_resume=("Movie: A", 0))
                attempts = 0

                async def switch_off(*, expected_recovery):
                    nonlocal attempts
                    self.assertIs(expected_recovery, self.pending)
                    attempts += 1
                    if attempts == 1:
                        with self.assertRaisesRegex(ValueError, "pending shutdown"):
                            await self.scheduler.flourish(types.SimpleNamespace(data={
                                "entity_id": self.key, "flourish": "Candy cane"}))
                        self.assertNotIn("requested_flourish", self.state)
                        if fails:
                            raise TimeoutError("controller timed out")
                    self.front._flourish_recovery = None
                    self.front.native_effect = None
                    return True

                async def resume(movie, level, *, expected_generation, still_requested):
                    self.assertTrue(still_requested())
                    self.front.native_effect = movie
                    return True

                self.front.native_off = AsyncMock(side_effect=switch_off)
                self.front.resume_movie = AsyncMock(side_effect=resume)
                if fails:
                    with self.assertLogs(level="ERROR"):
                        await self.tick_at(100)
                else:
                    await self.tick_at(100)
                self.assertNotIn("requested_flourish", self.state)
                self.assertNotIn("flourish_intent", self.state)
                self.assertEqual(self.state["until"], 0)
                if fails:
                    self.assertTrue(self.state["recovery_shutdown"])
                    self.assertIs(self.front._flourish_recovery, self.pending)
                    self.assertEqual(self.state["retry_at"], 115)
                    await self.tick_at(115)
                self.assertEqual(self.front.native_off.await_count, 2 if fails else 1)
                self.assertIsNone(self.front._flourish_recovery)
                await self.tick_at(120)
                self.front.resume_movie.assert_awaited_once()
                await self.tick_at(181)
                self.front.begin_flourish.assert_not_awaited()
                self.assertEqual(self.front.native_effect, "Movie: A")


class StartupBrightnessBoundaryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        AutomaticStartupTests.setUp(self)
        self.scheduler.now = lambda: datetime(2026, 12, 3, 6)

    async def test_startup_rechecks_brightness_after_preflight(self):
        async def start(movie, level, *, expected_generation, still_requested):
            self.assertTrue(still_requested())
            self.scheduler.now = lambda: datetime(2026, 12, 3, 6, 15)
            self.assertFalse(still_requested())
            return False
        self.front.scheduled_start.side_effect = start
        await self.scheduler.tick()
        self.assertNotEqual(self.state["mode"], "normal")
        self.assertEqual(self.state.get("retry_at", 0), 0)

    async def test_daylight_resume_rechecks_brightness_after_preflight(self):
        self.state["daylight_resume"] = ("Movie: A", 0)
        async def resume(movie, level, *, expected_generation, still_requested):
            self.assertTrue(still_requested())
            self.scheduler.now = lambda: datetime(2026, 12, 3, 6, 15)
            self.assertFalse(still_requested())
            return False
        self.front.resume_movie = AsyncMock(side_effect=resume)
        await self.scheduler.tick()
        self.assertEqual(self.state["daylight_resume"], ("Movie: A", 0))
        self.front.scheduled_start.assert_not_awaited()


class DaylightShutdownIntentTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        SchedulerTests.setUp(self)
        self.state = self.scheduler.state(self.key)
        self.scheduler.hass = types.SimpleNamespace(
            states={"sensor.drive_illuminance": types.SimpleNamespace(state="0")})
        self.front.resume_movie = AsyncMock(return_value=True)
        self.front.native_off = AsyncMock(side_effect=self.off)
        self.attempts = 0
        self.blocked = True

    async def off(self, **kwargs):
        self.attempts += 1
        if self.attempts == 1:
            raise RuntimeError("TimeoutError")
        self.front.native_effect = None
        return True

    async def tick_at(self, clock):
        with patch(PACKAGE+".display_scheduler.monotonic", return_value=clock):
            with patch.object(self.scheduler, "daylight_blocked",
                              side_effect=lambda key: key == self.key and self.blocked):
                await self.scheduler.tick()

    async def test_darkness_during_backoff_finishes_shutdown_before_resume(self):
        with self.assertLogs(level="ERROR"):
            await self.tick_at(100)
        self.assertEqual(self.state["daylight_shutdown_generation"], 0)
        self.assertEqual(self.state["mode"], "shutdown_pending")
        self.blocked = False
        await self.tick_at(114)
        self.front.native_off.assert_awaited_once()
        await self.tick_at(115)
        self.assertEqual(self.front.native_off.await_count, 2)
        self.assertNotIn("daylight_shutdown_generation", self.state)
        self.front.resume_movie.assert_not_awaited()
        self.front.scheduled_movie.assert_not_awaited()
        await self.tick_at(120)
        self.front.resume_movie.assert_awaited_once()

    async def test_pending_native_shutdown_rejects_flourish_after_darkness_returns(self):
        self.blocked = False
        call = types.SimpleNamespace(data={"entity_id": self.key, "flourish": "Candy cane"})
        await self.scheduler.flourish(call)
        self.blocked = True
        with self.assertLogs(level="ERROR"):
            await self.tick_at(100)
        self.assertEqual(self.state["daylight_shutdown_generation"], 0)
        self.assertNotIn("requested_flourish", self.state)
        self.assertNotIn("flourish_intent", self.state)
        self.assertEqual(self.state["until"], 0)
        self.blocked = False
        with patch.object(self.scheduler, "daylight_blocked", return_value=False):
            with self.assertRaisesRegex(ValueError, "pending shutdown"):
                await self.scheduler.flourish(call)
            self.back.native_effect = "Movie: B"
            # An all-display request may still reach the unaffected display.
            self.assertTrue(await self.scheduler.flourish())
            self.assertNotIn("requested_flourish", self.state)
            self.assertIn("requested_flourish", self.scheduler.state("light.twinkly_conservatory"))
        await self.tick_at(115)
        self.front.resume_movie.assert_not_awaited()
        await self.tick_at(120)
        self.front.resume_movie.assert_awaited_once()

    async def test_pending_native_off_write_rejects_flourish_even_if_refused(self):
        call = types.SimpleNamespace(data={"entity_id": self.key})
        async def off(**kwargs):
            self.blocked = False
            with self.assertRaisesRegex(ValueError, "pending shutdown"):
                await self.scheduler.flourish(call)
            return False
        self.front.native_off.side_effect = off
        with patch.object(self.scheduler, "daylight_blocked", return_value=False):
            await self.scheduler.flourish(call)
        await self.tick_at(100)
        self.assertNotIn("daylight_shutdown_generation", self.state)
        self.assertNotIn("requested_flourish", self.state)
        self.assertNotIn("flourish_intent", self.state)
        self.assertEqual(self.state["until"], 0)
        await self.tick_at(105)
        self.front.scheduled_movie.assert_awaited_once()
        self.assertNotEqual(self.state["mode"], "flourish")

    async def test_stale_native_shutdown_generation_does_not_reject_new_owner(self):
        self.state["window_shutdown_generation"] = 0
        self.state["daylight_shutdown_generation"] = 0
        self.front.control_generation.return_value = 1
        with patch.object(self.scheduler, "daylight_blocked", return_value=False):
            self.assertTrue(await self.scheduler.flourish(types.SimpleNamespace(
                data={"entity_id": self.key})))
        self.assertIn("requested_flourish", self.state)

    async def test_daylight_shutdown_crossing_new_day_never_recreates_resume(self):
        with self.assertLogs(level="ERROR"):
            await self.tick_at(100)
        self.scheduler.now = lambda: datetime(2026, 12, 4, 18)
        await self.tick_at(115)
        self.assertEqual(self.front.native_off.await_count, 2)
        self.assertNotIn("daylight_resume", self.state)
        self.blocked = False
        await self.tick_at(120)
        self.front.resume_movie.assert_not_awaited()

    async def test_generation_change_invalidates_old_shutdown(self):
        with self.assertLogs(level="ERROR"):
            await self.tick_at(100)
        self.blocked = False
        self.front.control_generation.return_value = 1
        await self.tick_at(115)
        self.front.native_off.assert_awaited_once()
        self.assertNotIn("daylight_shutdown_generation", self.state)
        self.assertNotIn("daylight_resume", self.state)

    async def test_manual_command_cancels_pending_daylight_transition(self):
        with self.assertLogs(level="ERROR"):
            await self.tick_at(100)
        self.scheduler.manual(self.key, brightness=True)
        self.blocked = False
        await self.tick_at(115)
        self.front.native_off.assert_awaited_once()
        self.assertNotIn("daylight_shutdown_generation", self.state)
        self.assertNotIn("daylight_resume", self.state)

    async def test_manual_off_hold_does_not_grant_daylight_resume(self):
        self.scheduler.manual_holds[self.key] = "2026-12-04T05:30"
        self.attempts = 1
        await self.tick_at(100)
        self.front.native_off.assert_awaited_once()
        self.assertNotIn("daylight_resume", self.state)
        self.blocked = False
        await self.tick_at(105)
        self.front.resume_movie.assert_not_awaited()


class DisplayPhaseDispatchTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        SchedulerTests.setUp(self)
        self.state = self.scheduler.state(self.key)
        self.back.native_effect = "Movie: B"
        self.scheduler.profiles[self.key] = DisplayProfile(daylight_enabled=False)
        self.scheduler.profiles["light.twinkly_conservatory"] = DisplayProfile(
            daylight_enabled=False, evening_end="23:00")

    async def test_pending_recovery_dispatches_only_recovery_for_front(self):
        self.front._flourish_recovery = ("Movie: A", 80)
        self.front.native_effect = None
        self.front.recover_flourish = AsyncMock(return_value=True)
        self.front.native_off = AsyncMock()
        self.front.scheduled_start = AsyncMock()
        await self.scheduler.tick()
        self.front.recover_flourish.assert_awaited_once()
        self.front.native_off.assert_not_awaited()
        self.front.scheduled_start.assert_not_awaited()
        self.front.scheduled_movie.assert_not_awaited()
        self.back.scheduled_movie.assert_awaited_once()

    async def test_cutoff_dispatches_shutdown_without_rotation(self):
        self.scheduler.now = lambda: datetime(2026, 12, 3, 22)
        self.front.native_off = AsyncMock(return_value=True)
        await self.scheduler.tick()
        self.front.native_off.assert_awaited_once_with(expected_generation=0)
        self.front.scheduled_movie.assert_not_awaited()
        self.back.scheduled_movie.assert_awaited_once()

    async def test_suspended_movie_precedes_automatic_start(self):
        self.front.native_effect = None
        self.scheduler.profiles[self.key] = DisplayProfile(
            daylight_enabled=False, auto_start=True)
        self.scheduler.hold_storage_status = "ok"
        self.state["daylight_resume"] = ("Movie: A", 0)
        self.front.resume_movie = AsyncMock(return_value=True)
        self.front.scheduled_start = AsyncMock()
        await self.scheduler.tick()
        self.front.resume_movie.assert_awaited_once()
        self.front.scheduled_start.assert_not_awaited()
        self.back.scheduled_movie.assert_awaited_once()

    async def test_show_ownership_change_stops_later_native_rotations(self):
        async def rotate(*args, **kwargs):
            self.show.status = "preparing"
            return False
        self.front.scheduled_movie.side_effect = rotate
        await self.scheduler.tick()
        self.front.scheduled_movie.assert_awaited_once()
        self.back.scheduled_movie.assert_not_awaited()


class PlaybackDiagnosticTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        SchedulerTests.setUp(self)
        self.state = self.scheduler.state(self.key)

    def diagnostic(self, clock=100):
        return self.scheduler.playback_diagnostics(self.key, self.front, clock)

    async def test_tracked_modes_do_not_claim_physical_confirmation(self):
        self.assertEqual(self.diagnostic()["tracked_mode"], "native_movie")
        self.front.native_effect = None
        self.assertEqual(self.diagnostic()["tracked_mode"], "untracked")
        self.front.active = True
        self.assertEqual(self.diagnostic()["tracked_mode"], "realtime")
        self.front.flourish_render = (object(),)
        self.assertEqual(self.diagnostic()["tracked_mode"], "flourish")
        self.front.error = True
        self.assertEqual(self.diagnostic()["tracked_mode"], "uncertain")
        self.front._stream_release_reason = "external"
        self.assertEqual(self.diagnostic()["tracked_mode"], "external_control")
        self.front._stream_topology_changed = "replaced"
        self.assertEqual(self.diagnostic()["tracked_mode"], "rescan_required")

    async def test_pending_shutdown_and_retry_take_priority_over_resume(self):
        self.state.update(daylight_shutdown_generation=0,
                          daylight_resume=("Movie: A", 0), retry_at=115)
        before = dict(self.state)
        self.assertEqual(self.diagnostic(), {
            "tracked_mode": "native_movie", "pending_transition": "daylight_shutdown",
            "retry_seconds": 15})
        self.assertEqual(self.state, before)
        self.front.scheduled_movie.assert_not_awaited()
        self.state["window_shutdown_generation"] = 0
        self.assertEqual(self.diagnostic()["pending_transition"], "window_shutdown")
        self.state.pop("window_shutdown_generation")
        self.state.pop("daylight_shutdown_generation")
        self.state["next"] = 160
        self.assertEqual(self.diagnostic()["pending_transition"], "daylight_resume")
        self.assertEqual(self.diagnostic()["retry_seconds"], 60)

    async def test_recovery_pause_and_uncertain_native_state(self):
        self.front._native_reconcile_required = True
        self.front._flourish_recovery = ("Movie: A", 80)
        self.state["retry_at"] = 120
        self.assertEqual(self.diagnostic()["tracked_mode"], "uncertain")
        self.assertEqual(self.diagnostic()["pending_transition"], "flourish_restore")
        self.scheduler.profiles[self.key] = DisplayProfile(enabled=False)
        self.assertEqual(self.diagnostic()["pending_transition"], "flourish_restore_paused")
        self.assertEqual(self.diagnostic()["retry_seconds"], 0)
        self.state["recovery_shutdown"] = True
        self.assertEqual(self.diagnostic()["pending_transition"], "flourish_shutdown")

    async def test_stale_generation_and_released_ownership_not_reported_as_pending(self):
        self.state.update(daylight_shutdown_generation=0,
                          daylight_resume=("Movie: A", 0), retry_at=115)
        self.front.control_generation.return_value = 1
        self.assertIsNone(self.diagnostic()["pending_transition"])
        self.front._stream_release_reason = "external"
        self.state["window_shutdown_generation"] = 1
        self.assertIsNone(self.diagnostic()["pending_transition"])
        self.assertEqual(self.diagnostic()["retry_seconds"], 0)

    async def test_startup_reports_pending_shutdown_not_already_playing(self):
        self.state.update(daylight_shutdown_generation=0, daylight_resume=("Movie: A", 0))
        result = self.scheduler.startup_diagnostics(
            self.key, self.front, self.scheduler.now(), 100)
        self.assertEqual(result["reason"], "shutdown_pending")
