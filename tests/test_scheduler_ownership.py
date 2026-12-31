"""Queued scheduler commands must respect newer controller ownership."""
import ast
import asyncio
from datetime import datetime
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from test_display_scheduler import DisplayScheduler, PACKAGE
from test_stream_shutdown import group, source
from _display_scheduler_test.recovery_policy import eligible


class SchedulerOwnershipTests(unittest.IsolatedAsyncioTestCase):
    def make_group(self, movie=None, *, two=True):
        controller=group(two=two)
        controller.active=False
        controller.task=None
        controller.native_effect=controller.last_movie=movie
        controller.native_brightness=80
        controller.movies={name:{member["mac"]:index for member in controller.members}
                           for name,index in (("Movie: A",1),("Movie: B",2))}
        controller.validate=AsyncMock()
        controller.validate_member=AsyncMock()
        controller.refresh_movies=AsyncMock()
        controller.movie_current_path=AsyncMock(return_value="/xled/v1/movies/current")
        controller.native_level=AsyncMock()
        controller.authenticated_read=AsyncMock(return_value={"mode":"off"})
        controller.select_movie=AsyncMock()
        controller.shutdown=AsyncMock()
        controller.notify_registered=Mock()
        controller.close_udp=Mock()
        return controller

    def make_scheduler(self, controller):
        key="light.twinkly_front"
        controller.entities=[SimpleNamespace(entity_id=key,_attr_unique_id="physical_group_front")]
        show=SimpleNamespace(status="idle",task=None,_lifecycle_lock=asyncio.Lock())
        hass=SimpleNamespace(states={"sensor.drive_illuminance":SimpleNamespace(state="0")})
        scheduler=DisplayScheduler(hass,{"show":show,"maintenance":SimpleNamespace(enabled=False),
                                         "virtual_groups":[controller]},None)
        scheduler.now=lambda:datetime(2026,12,12,18)
        return scheduler,scheduler.state(key)

    async def queue(self, operation):
        """Wait until the task reaches its lock acquisition, without a timed sleep."""
        entered=asyncio.Event()
        async def run():
            entered.set()
            return await operation
        task=asyncio.create_task(run())
        await entered.wait()
        self.assertFalse(task.done())
        return task

    async def test_off_queued_during_resume_chooses_native_shutdown_after_lock(self):
        controller=self.make_group()
        entered,released=asyncio.Event(),asyncio.Event()
        async def preflight():
            entered.set()
            await released.wait()
        controller.validate.side_effect=preflight
        resumed=asyncio.create_task(controller.resume_movie("Movie: A",180,expected_generation=0))
        await entered.wait()
        stopped=await self.queue(controller.turn_off())
        released.set()
        self.assertTrue(await resumed)
        await stopped
        self.assertEqual([call.args for call in controller.mode.await_args_list],[("movie",),("off",)])
        self.assertIsNone(controller.native_effect)
        self.assertFalse(controller.active)

    async def test_standalone_entity_off_waits_for_queued_manual_movie_start(self):
        tree=ast.parse(source.read_text(encoding="utf-8"))
        entity_class=next(node for node in tree.body if isinstance(node,ast.ClassDef)
                          and node.name=="VirtualLight")
        methods=[node for node in entity_class.body if isinstance(node,ast.AsyncFunctionDef)
                 and node.name in ("async_turn_on","async_turn_off")]
        namespace={}
        exec(compile(ast.Module(body=methods,type_ignores=[]),str(source),"exec"),namespace)
        controller=self.make_group(two=False)
        entity=SimpleNamespace(twinkly_group=controller,member=controller.master)
        entered,released=asyncio.Event(),asyncio.Event()
        async def preflight():
            entered.set()
            await released.wait()
        controller.validate.side_effect=preflight
        started=asyncio.create_task(namespace["async_turn_on"](entity,effect="Movie: A",brightness=180))
        await entered.wait()
        stopped=await self.queue(namespace["async_turn_off"](entity))
        released.set()
        await asyncio.gather(started,stopped)
        self.assertEqual([call.args for call in controller.mode.await_args_list],[("movie",),("off",)])
        self.assertIsNone(controller.native_effect)
        self.assertFalse(controller.active)

    async def test_already_off_command_invalidates_queued_daylight_resume(self):
        controller=self.make_group()
        async with controller.lock:
            stopped=await self.queue(controller.turn_off())
            resumed=await self.queue(controller.resume_movie("Movie: A",180,expected_generation=0))
        await stopped
        self.assertFalse(await resumed)
        controller.validate.assert_not_awaited()
        controller.mode.assert_not_awaited()
        self.assertIsNone(controller.native_effect)

    async def test_old_daylight_shutdown_cannot_switch_off_new_movie(self):
        controller=self.make_group("Movie: A")
        generation=controller.control_generation()
        async with controller.lock:
            chosen=await self.queue(controller.play_movie("Movie: B",45))
            stopped=await self.queue(controller.native_off(expected_generation=generation))
        await chosen
        self.assertFalse(await stopped)
        self.assertEqual(controller.native_effect,"Movie: B")
        self.assertEqual(controller.native_brightness,45)
        controller.mode.assert_not_awaited()

    async def test_same_movie_reselection_invalidates_queued_rotation(self):
        controller=self.make_group("Movie: A")
        generation=controller.control_generation()
        async with controller.lock:
            chosen=await self.queue(controller.play_movie("Movie: A",45))
            rotated=await self.queue(controller.scheduled_movie(
                "Movie: A","Movie: B",180,expected_generation=generation))
        await chosen
        self.assertFalse(await rotated)
        self.assertEqual(controller.native_effect,"Movie: A")
        self.assertEqual(controller.native_brightness,45)
        controller.select_movie.assert_not_awaited()
        controller.native_level.assert_awaited_once_with(round(45*100/255))

    async def test_same_movie_reselection_invalidates_queued_flourish(self):
        controller=self.make_group("Movie: A")
        generation=controller.control_generation()
        async with controller.lock:
            chosen=await self.queue(controller.play_movie("Movie: A",45))
            flourish=await self.queue(controller.begin_flourish(
                "Movie: A","Grand illumination",[],[],10,255,expected_generation=generation))
        await chosen
        self.assertIsNone(await flourish)
        self.assertEqual(controller.native_effect,"Movie: A")
        self.assertFalse(controller.active)
        controller.mode.assert_not_awaited()

    async def test_queued_recovery_does_not_consume_equal_replacement_intent(self):
        controller=self.make_group()
        pending=controller._flourish_recovery=("Movie: A",80)
        replacement=tuple(["Movie: A",80])
        self.assertIsNot(pending,replacement)
        async with controller.lock:
            recovered=await self.queue(controller.recover_flourish(180,expected_recovery=pending))
            controller._flourish_recovery=replacement
        self.assertFalse(await recovered)
        self.assertIs(controller._flourish_recovery,replacement)
        controller.validate_member.assert_not_awaited()
        controller.mode.assert_not_awaited()
        controller.native_level.assert_not_awaited()

    async def test_superseded_resume_is_not_reported_as_successful(self):
        controller=self.make_group()
        scheduler,state=self.make_scheduler(controller)
        state.update(mode="daylight",daylight_resume=("Movie: A",controller.control_generation()))
        async with controller.lock:
            stopped=await self.queue(controller.turn_off())
            tick=await self.queue(scheduler.tick())
        await stopped
        await tick
        self.assertNotEqual(state["mode"],"normal")
        self.assertEqual(state["next"],0)
        self.assertNotIn("daylight_resume",state)
        controller.mode.assert_not_awaited()

    async def test_manual_off_cancels_resume_already_queued_ahead_of_it(self):
        controller=self.make_group()
        scheduler,state=self.make_scheduler(controller)
        state.update(mode="daylight",daylight_resume=("Movie: A",controller.control_generation()))
        async with controller.lock:
            tick=await self.queue(scheduler.tick())
            scheduler.manual("light.twinkly_front",off=True)
            stopped=await self.queue(controller.turn_off())
        await asyncio.gather(tick,stopped)
        self.assertIsNone(controller.native_effect)
        self.assertEqual(state["mode"],"off")
        self.assertNotIn("daylight_resume",state)
        controller.select_movie.assert_not_awaited()
        controller.mode.assert_not_awaited()

    async def test_manual_off_during_resume_preflight_prevents_first_write(self):
        controller=self.make_group()
        scheduler,state=self.make_scheduler(controller)
        state.update(mode="daylight",daylight_resume=("Movie: A",controller.control_generation()))
        entered,released=asyncio.Event(),asyncio.Event()
        async def preflight():
            entered.set()
            await released.wait()
        controller.validate.side_effect=preflight
        tick=asyncio.create_task(scheduler.tick())
        await entered.wait()
        scheduler.manual("light.twinkly_front",off=True)
        stopped=await self.queue(controller.turn_off())
        released.set()
        await asyncio.gather(tick,stopped)
        self.assertIsNone(controller.native_effect)
        self.assertEqual(state["mode"],"off")
        self.assertEqual(state["next"],0)
        self.assertNotIn("daylight_resume",state)
        controller.native_level.assert_not_awaited()
        controller.select_movie.assert_not_awaited()
        controller.mode.assert_not_awaited()

    async def test_superseded_recovery_does_not_reset_failure_or_success_schedule(self):
        controller=self.make_group()
        pending=controller._flourish_recovery=("Movie: A",80)
        scheduler,state=self.make_scheduler(controller)
        state.update(mode="recovering",next=77,communication_failures=2)
        replacement=tuple(["Movie: A",80])
        async with controller.lock:
            tick=await self.queue(scheduler.tick())
            controller._flourish_recovery=replacement
        await tick
        self.assertIsNot(pending,replacement)
        self.assertIs(controller._flourish_recovery,replacement)
        self.assertEqual(state["mode"],"recovering")
        self.assertEqual(state["next"],77)
        self.assertEqual(state["communication_failures"],2)
        controller.mode.assert_not_awaited()

    async def test_authentication_and_malformed_failures_do_not_authorize_reload(self):
        for message in ("HTTP 401", "HTTP 403", "Device code 1101",
                        "Incomplete or malformed controller JSON"):
            with self.subTest(error=message):
                controller = self.make_group("Movie: A")
                scheduler, state = self.make_scheduler(controller)
                error_type = (RuntimeError if "malformed" in message
                              else controller.AuthenticationRejected)
                controller.validate.side_effect = error_type(f"A: /xled/v1/led/mode: {message}")
                for clock in (100, 400, 700):
                    with patch(PACKAGE+".display_scheduler.monotonic", return_value=clock), \
                            self.assertLogs(level="ERROR"):
                        await scheduler.tick()
                self.assertEqual(controller.native_effect, "Movie: A")
                self.assertFalse(controller.error)
                self.assertEqual(state["communication_failures"], 3)
                self.assertEqual(state["retry_at"], 760)
                self.assertNotIn("transport_failure_since", state)
                self.assertFalse(eligible(scheduler.ctx, scheduler, 700, 10000, None))

    async def test_persistent_transport_failures_still_authorize_reload(self):
        controller = self.make_group("Movie: A")
        scheduler, state = self.make_scheduler(controller)
        controller.validate.side_effect = TimeoutError("controller timed out")
        for clock in (100, 400, 700):
            with patch(PACKAGE+".display_scheduler.monotonic", return_value=clock), \
                    self.assertLogs(level="ERROR"):
                await scheduler.tick()
        self.assertEqual(controller.native_effect, "Movie: A")
        self.assertFalse(controller.error)
        self.assertEqual(state["communication_failures"], 3)
        self.assertEqual(state["transport_failure_since"], 100)
        self.assertFalse(eligible(scheduler.ctx, scheduler, 699, 10000, None))
        self.assertTrue(eligible(scheduler.ctx, scheduler, 700, 10000, None))

    async def test_non_transport_failure_restarts_continuous_transport_timer(self):
        controller = self.make_group("Movie: A")
        scheduler, state = self.make_scheduler(controller)
        controller.validate.side_effect = [TimeoutError("controller timed out"),
            controller.AuthenticationRejected("A: /xled/v1/led/mode: HTTP 401"),
            TimeoutError("controller timed out")]
        for clock, expected_since in ((100, 100), (400, None), (700, 700)):
            with patch(PACKAGE+".display_scheduler.monotonic", return_value=clock), \
                    self.assertLogs(level="ERROR"):
                await scheduler.tick()
            self.assertEqual(state.get("transport_failure_since"), expected_since)
        self.assertEqual(state["communication_failures"], 3)
        self.assertEqual(state["retry_at"], 760)
        self.assertFalse(eligible(scheduler.ctx, scheduler, 700, 10000, None))
        self.assertFalse(eligible(scheduler.ctx, scheduler, 1299, 10000, None))

    async def test_failed_resume_retries_its_own_generation_after_backoff(self):
        controller=self.make_group()
        scheduler,state=self.make_scheduler(controller)
        state.update(mode="daylight",daylight_resume=("Movie: A",controller.control_generation()))
        controller.native_level.side_effect=[RuntimeError("TimeoutError"),None]
        with patch(PACKAGE+".display_scheduler.monotonic",return_value=100), self.assertLogs(level="ERROR"):
            await scheduler.tick()
        self.assertEqual(state["daylight_resume"],("Movie: A",controller.control_generation()))
        self.assertEqual(state["next"],160)
        self.assertNotEqual(state["mode"],"normal")
        with patch(PACKAGE+".display_scheduler.monotonic",return_value=159):
            await scheduler.tick()
        self.assertEqual(controller.native_level.await_count,1)
        with patch(PACKAGE+".display_scheduler.monotonic",return_value=160):
            await scheduler.tick()
        self.assertEqual(controller.native_level.await_count,2)
        self.assertEqual(controller.native_effect,"Movie: A")
        self.assertEqual(state["mode"],"normal")
        self.assertNotIn("daylight_resume",state)

    async def test_failed_resume_cannot_recreate_intent_cleared_by_manual_off(self):
        controller=self.make_group()
        scheduler,state=self.make_scheduler(controller)
        state.update(mode="daylight",daylight_resume=("Movie: A",controller.control_generation()))
        entered,released=asyncio.Event(),asyncio.Event()
        async def failed_brightness(level):
            entered.set()
            await released.wait()
            raise RuntimeError("TimeoutError")
        controller.native_level.side_effect=failed_brightness
        with self.assertLogs(level="ERROR"):
            tick=asyncio.create_task(scheduler.tick())
            await entered.wait()
            scheduler.manual("light.twinkly_front",off=True)
            stopped=await self.queue(controller.turn_off())
            released.set()
            await asyncio.gather(tick,stopped)
        self.assertEqual(state["mode"],"off")
        self.assertEqual(state["next"],0)
        self.assertNotIn("daylight_resume",state)
        self.assertIsNone(controller.native_effect)

    async def test_stopped_queued_custom_flourish_does_not_validate_or_write(self):
        controller=self.make_group("Movie: A")
        wanted=True
        async with controller.lock:
            started=await self.queue(controller.begin_flourish(
                "Movie: A","Grand illumination",[],[],10,255,
                expected_generation=0,still_requested=lambda:wanted))
            wanted=False
        self.assertIsNone(await started)
        controller.validate.assert_not_awaited()
        controller.native_level.assert_not_awaited()
        controller.mode.assert_not_awaited()
        self.assertEqual(controller.native_effect,"Movie: A")

    async def test_stop_during_custom_preflight_prevents_first_write(self):
        controller=self.make_group("Movie: A")
        entered,released=asyncio.Event(),asyncio.Event()
        wanted=True
        async def preflight():
            entered.set()
            await released.wait()
        controller.validate.side_effect=preflight
        started=asyncio.create_task(controller.begin_flourish(
            "Movie: A","Grand illumination",[],[],10,255,
            expected_generation=0,still_requested=lambda:wanted))
        await entered.wait()
        wanted=False
        released.set()
        self.assertIsNone(await started)
        self.assertFalse(controller._flourish_resilience)
        self.assertEqual(controller.control_generation(),0)
        controller.native_level.assert_not_awaited()
        controller.mode.assert_not_awaited()
        self.assertEqual(controller.native_effect,"Movie: A")

    async def test_stop_during_stored_movie_flourish_preflight_prevents_write(self):
        controller=self.make_group("Movie: A")
        entered,released=asyncio.Event(),asyncio.Event()
        wanted=True
        async def preflight():
            entered.set()
            await released.wait()
        controller.validate.side_effect=preflight
        started=asyncio.create_task(controller.scheduled_movie(
            "Movie: A","Movie: B",255,expected_generation=0,
            still_requested=lambda:wanted))
        await entered.wait()
        wanted=False
        released.set()
        self.assertFalse(await started)
        controller.native_level.assert_not_awaited()
        controller.select_movie.assert_not_awaited()
        self.assertEqual(controller.native_effect,"Movie: A")

    async def test_queued_flourish_brightness_write_is_cancelled(self):
        controller=self.make_group("Movie: A")
        async with controller.lock:
            wanted=True
            started=await self.queue(controller.scheduled_movie(
                "Movie: A","Movie: A",255,expected_generation=0,
                still_requested=lambda:wanted))
            wanted=False
        self.assertFalse(await started)
        controller.native_level.assert_not_awaited()
        self.assertEqual(controller.native_brightness,80)

    async def test_scheduled_start_verifies_physical_mode_off_before_write(self):
        controller=self.make_group()
        controller.authenticated_read=AsyncMock(return_value={"mode":"off"})
        self.assertTrue(await controller.scheduled_start("Movie: A",180,
            expected_generation=0,still_requested=lambda:True))
        controller.authenticated_read.assert_awaited_once_with(controller.master,"/xled/v1/led/mode")
        controller.mode.assert_awaited_once_with("movie")
        self.assertEqual(controller.native_effect,"Movie: A")

    async def test_scheduled_start_refuses_all_external_playback_modes(self):
        for mode in ("movie","playlist","color","effect","rt"):
            controller=self.make_group()
            controller.authenticated_read=AsyncMock(return_value={"mode":mode})
            self.assertFalse(await controller.scheduled_start("Movie: A",180,
                expected_generation=0,still_requested=lambda:True))
            controller.native_level.assert_not_awaited()
            controller.select_movie.assert_not_awaited()
            controller.mode.assert_not_awaited()
            self.assertEqual(controller.control_generation(),0)

    async def test_scheduled_start_invalid_mode_is_not_treated_as_off(self):
        controller=self.make_group()
        controller.authenticated_read=AsyncMock(return_value={"mode":"unknown"})
        with self.assertRaisesRegex(RuntimeError,"Cannot confirm controller is off"):
            await controller.scheduled_start("Movie: A",180,expected_generation=0,
                                            still_requested=lambda:True)
        controller.native_level.assert_not_awaited()
        controller.mode.assert_not_awaited()

    async def test_scheduled_start_rechecks_intent_after_read_only_preflight(self):
        controller=self.make_group()
        entered,released=asyncio.Event(),asyncio.Event()
        wanted=True
        async def read(*args):
            entered.set()
            await released.wait()
            return {"mode":"off"}
        controller.authenticated_read=AsyncMock(side_effect=read)
        started=asyncio.create_task(controller.scheduled_start("Movie: A",180,
            expected_generation=0,still_requested=lambda:wanted))
        await asyncio.wait_for(entered.wait(),1)
        wanted=False
        released.set()
        self.assertFalse(await started)
        controller.native_level.assert_not_awaited()
        controller.mode.assert_not_awaited()
        self.assertEqual(controller.control_generation(),0)

    async def test_queued_start_cannot_overwrite_new_manual_movie(self):
        controller=self.make_group()
        controller.authenticated_read=AsyncMock(return_value={"mode":"off"})
        async with controller.lock:
            chosen=await self.queue(controller.play_movie("Movie: B",45))
            automatic=await self.queue(controller.scheduled_start("Movie: A",180,
                expected_generation=0,still_requested=lambda:True))
        await chosen
        self.assertFalse(await automatic)
        controller.authenticated_read.assert_not_awaited()
        self.assertEqual(controller.native_effect,"Movie: B")

    async def test_daylight_resume_respects_external_playback(self):
        for mode in ("movie","playlist","color","effect","rt"):
            controller=self.make_group()
            controller.authenticated_read.return_value={"mode":mode}
            self.assertFalse(await controller.resume_movie("Movie: A",180,expected_generation=0))
            controller.native_level.assert_not_awaited()
            controller.select_movie.assert_not_awaited()
            controller.mode.assert_not_awaited()

    async def test_manual_on_cancels_daylight_resume_during_physical_read(self):
        controller=self.make_group()
        scheduler,state=self.make_scheduler(controller)
        state["daylight_resume"]=("Movie: A",0)
        entered,released=asyncio.Event(),asyncio.Event()
        async def read(*args):
            entered.set()
            await released.wait()
            return {"mode":"off"}
        controller.authenticated_read.side_effect=read
        tick=asyncio.create_task(scheduler.tick())
        await asyncio.wait_for(entered.wait(),1)
        scheduler.manual("light.twinkly_front")
        released.set()
        await tick
        controller.native_level.assert_not_awaited()
        controller.mode.assert_not_awaited()
        self.assertNotIn("daylight_resume",state)

    async def test_uncertain_start_rollback_requires_explicit_off_before_restart(self):
        controller=self.make_group()
        controller.native_level.side_effect=RuntimeError("write failed")
        controller.mode.side_effect=RuntimeError("off failed")
        with self.assertRaisesRegex(RuntimeError,"off failed"):
            await controller.scheduled_start("Movie: A",180,expected_generation=0,
                                             still_requested=lambda:True)
        self.assertTrue(controller.error)
        self.assertIsNone(controller.native_effect)
        self.assertFalse(await controller.scheduled_start("Movie: A",180,
            expected_generation=controller.control_generation(),still_requested=lambda:True))
        self.assertEqual(controller.native_level.await_count,1)
        controller.mode.side_effect=None
        await controller.turn_off()
        controller.shutdown.assert_awaited_once_with("off")
        self.assertFalse(controller.error)

    async def test_explicit_off_of_pending_flourish_retains_uncertainty_on_failure(self):
        controller=self.make_group()
        controller._flourish_recovery=("Movie: A",80)
        controller.mode.side_effect=RuntimeError("off failed")
        with self.assertRaisesRegex(RuntimeError,"off failed"):
            await controller.turn_off()
        self.assertIsNone(controller._flourish_recovery)
        self.assertTrue(controller.error)
        await controller.turn_off()
        controller.shutdown.assert_awaited_once_with("off")
        self.assertFalse(controller.error)

    async def test_queued_flourish_end_cannot_consume_token_after_intent_cancelled(self):
        controller=self.make_group()
        token=object()
        controller.active=True
        render=controller.flourish_render=(token,"Grand illumination",[],[],0,30,255,("Movie: A",80))
        wanted=True
        async with controller.lock:
            ending=await self.queue(controller.end_flourish(token,180,still_requested=lambda:wanted))
            wanted=False
        self.assertFalse(await ending)
        self.assertIs(controller.flourish_render,render)
        controller.mode.assert_not_awaited()
        controller.native_level.assert_not_awaited()

    async def test_close_preserves_healthy_native_movie(self):
        controller=self.make_group("Movie: A")
        await controller.close()
        self.assertEqual(controller.native_effect,"Movie: A")
        controller.validate.assert_not_awaited()
        controller.shutdown.assert_not_awaited()
        controller.close_udp.assert_called_once()

    async def test_close_stops_pending_flourish_even_if_locally_inactive(self):
        controller=self.make_group()
        controller._flourish_recovery=("Movie: A",80)
        await controller.close()
        controller.validate.assert_awaited_once()
        controller.shutdown.assert_awaited_once_with("off")
        self.assertIsNone(controller._flourish_recovery)
        self.assertFalse(controller.error)

    async def test_close_cancels_and_joins_worker_before_retry(self):
        controller=self.make_group()
        controller.active=True
        controller.task=worker=asyncio.create_task(asyncio.sleep(100))
        controller.validate.side_effect=RuntimeError("TimeoutError")
        with self.assertRaisesRegex(RuntimeError,"TimeoutError"):
            await controller.close()
        self.assertTrue(worker.done())
        self.assertTrue(controller.error)
        self.assertFalse(controller.active)
        controller.shutdown.assert_not_awaited()
        controller.validate.side_effect=None
        await controller.close()
        controller.shutdown.assert_awaited_once_with("off")
        self.assertFalse(controller.error)

    async def test_close_does_not_send_to_replaced_or_externally_owned_hardware(self):
        for attribute in ("_stream_topology_changed","_stream_release_reason"):
            controller=self.make_group()
            setattr(controller,attribute,"ownership lost")
            await controller.close()
            controller.validate.assert_not_awaited()
            controller.shutdown.assert_not_awaited()

    async def test_group_guard_rejects_new_playback_during_unload(self):
        controller=self.make_group()
        controller.ctx={"unloading":True}
        with self.assertRaisesRegex(RuntimeError,"unloading"):
            await controller.play_movie("Movie: A",80)
        controller.validate.assert_not_awaited()

    async def test_close_joins_stranded_worker_without_stopping_native_movie(self):
        controller=self.make_group("Movie: A")
        controller.task=worker=asyncio.create_task(asyncio.sleep(100))
        await controller.close()
        self.assertTrue(worker.done())
        self.assertEqual(controller.native_effect,"Movie: A")
        controller.shutdown.assert_not_awaited()


    async def test_normal_rotation_crossing_cutoff_in_preflight_never_writes(self):
        controller = self.make_group("Movie: A")
        scheduler, state = self.make_scheduler(controller)
        async def preflight():
            scheduler.now = lambda: datetime(2026, 12, 12, 22)
        controller.validate.side_effect = preflight
        await scheduler.tick()
        controller.validate.assert_awaited_once()
        controller.native_level.assert_not_awaited()
        controller.select_movie.assert_not_awaited()
        self.assertEqual(controller.native_effect, "Movie: A")
        self.assertEqual(state["next"], 0)

    async def test_normal_rotation_manual_off_during_preflight_never_writes(self):
        controller = self.make_group("Movie: A")
        scheduler, state = self.make_scheduler(controller)
        async def preflight():
            scheduler.manual("light.twinkly_front", off=True)
        controller.validate.side_effect = preflight
        await scheduler.tick()
        controller.validate.assert_awaited_once()
        controller.native_level.assert_not_awaited()
        controller.select_movie.assert_not_awaited()
        self.assertEqual(state["mode"], "off")

    async def test_queued_normal_brightness_crossing_cutoff_never_writes(self):
        controller = self.make_group("Movie: A")
        scheduler, state = self.make_scheduler(controller)
        from test_display_scheduler import DisplayProfile
        scheduler.profiles["light.twinkly_front"] = DisplayProfile(movies=("Movie: A",))
        async with controller.lock:
            tick = await self.queue(scheduler.tick())
            scheduler.now = lambda: datetime(2026, 12, 12, 22)
        await tick
        controller.native_level.assert_not_awaited()
        controller.select_movie.assert_not_awaited()
        self.assertEqual(state["next"], 0)


    async def test_pending_recovery_crossing_cutoff_during_preflight_never_writes(self):
        controller = self.make_group()
        pending = controller._flourish_recovery = ("Movie: A", 80)
        scheduler, state = self.make_scheduler(controller)
        async def preflight(member):
            scheduler.now = lambda: datetime(2026, 12, 12, 22)
        controller.validate_member.side_effect = preflight
        await scheduler.tick()
        controller.validate_member.assert_awaited_once()
        controller.mode.assert_not_awaited()
        controller.native_level.assert_not_awaited()
        self.assertIs(controller._flourish_recovery, pending)
        self.assertEqual(state["mode"], "recovering")

    async def test_pending_recovery_manual_off_during_preflight_never_restores(self):
        controller = self.make_group()
        pending = controller._flourish_recovery = ("Movie: A", 80)
        scheduler, state = self.make_scheduler(controller)
        async def preflight(member):
            scheduler.manual("light.twinkly_front", off=True)
        controller.validate_member.side_effect = preflight
        await scheduler.tick()
        controller.mode.assert_not_awaited()
        controller.native_level.assert_not_awaited()
        self.assertIs(controller._flourish_recovery, pending)
        self.assertEqual(state["mode"], "off")

    async def test_queued_pending_recovery_crossing_cutoff_preserves_intent(self):
        controller = self.make_group()
        pending = controller._flourish_recovery = ("Movie: A", 80)
        scheduler, state = self.make_scheduler(controller)
        async with controller.lock:
            tick = await self.queue(scheduler.tick())
            scheduler.now = lambda: datetime(2026, 12, 12, 22)
        await tick
        controller.validate_member.assert_not_awaited()
        controller.native_level.assert_not_awaited()
        controller.mode.assert_not_awaited()
        self.assertIs(controller._flourish_recovery, pending)


    async def test_active_flourish_end_crosses_cutoff_while_queued(self):
        controller = self.make_group()
        controller.active = True
        token = object()
        render = controller.flourish_render = (token, "Grand illumination", [], [], 0, 30, 255, ("Movie: A", 80))
        scheduler, state = self.make_scheduler(controller)
        state.update(custom=token, custom_end=100, until=100, custom_previous_level=80)
        with patch(PACKAGE+".display_scheduler.monotonic", return_value=100):
            async with controller.lock:
                tick = await self.queue(scheduler.tick())
                scheduler.now = lambda: datetime(2026, 12, 12, 22)
            await tick
        self.assertIs(controller.flourish_render, render)
        self.assertIs(state["custom"], token)
        controller.validate_member.assert_not_awaited()
        controller.mode.assert_not_awaited()
        controller.native_level.assert_not_awaited()

    async def test_active_flourish_end_crosses_cutoff_in_master_preflight(self):
        controller = self.make_group()
        controller.active = True
        token = object()
        pending = ("Movie: A", 80)
        controller.flourish_render = (token, "Grand illumination", [], [], 0, 30, 255, pending)
        scheduler, state = self.make_scheduler(controller)
        state.update(custom=token, custom_end=100, until=100, custom_previous_level=80)
        async def preflight(member):
            scheduler.now = lambda: datetime(2026, 12, 12, 22)
        controller.validate_member.side_effect = preflight
        with patch(PACKAGE+".display_scheduler.monotonic", return_value=100):
            await scheduler.tick()
        self.assertIsNone(controller.flourish_render)
        self.assertIs(controller._flourish_recovery, pending)
        self.assertFalse(controller.active)
        self.assertEqual(state["mode"], "recovering")
        controller.mode.assert_not_awaited()
        controller.native_level.assert_not_awaited()
