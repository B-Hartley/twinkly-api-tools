"""Press-to-frame tests with simulated controllers, no scheduler loop or hardware."""

import asyncio
from datetime import datetime, timezone
import time
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from test_display_scheduler import DisplayProfile, DisplayScheduler, PACKAGE, group
from test_stream_shutdown import Group, group as wire_group
from test_visitor_colours import v


class ButtonFlourishTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.front = front = wire_group(two=True)
        front.active = False
        front.task = None
        front.native_effect = "Movie: Snow"
        front.native_brightness = 80
        front.entities = [
            SimpleNamespace(entity_id=v.FRONT, _attr_unique_id="physical_group_front")
        ]
        front.tokens = {"a": "session1", "b": "session2"}
        front.expiry = {mac: time.monotonic() + 300 for mac in front.tokens}
        front.validate_member = AsyncMock()
        await front.validate()
        front.validate_member.reset_mock()
        front.validate = AsyncMock(wraps=front.validate)
        front.mode = Group.mode.__get__(front)
        front.native_level = AsyncMock()
        front.start_stream_worker = Mock()
        front.notify_registered = Mock()
        for member in front.members:
            member.update(width=3, led_count=10)
        self.other = group("light.twinkly_conservatory")
        self.show = SimpleNamespace(
            status="idle", task=None, _lifecycle_lock=asyncio.Lock()
        )
        self.ctx = {
            "virtual_groups": [self.other, front],
            "show": self.show,
            "maintenance": SimpleNamespace(enabled=False),
        }
        self.scheduler = DisplayScheduler(None, self.ctx, None)
        self.scheduler.now = lambda: datetime(2026, 12, 15, 17)
        self.scheduler.profiles[v.FRONT] = DisplayProfile(
            daylight_enabled=False, custom_flourishes=("Candy cane",)
        )
        self.scheduler.start_house_flourish = Mock()
        self.ctx["display_scheduler"] = self.scheduler
        self.tasks = []

        def enqueue(coro, name):
            task = asyncio.create_task(coro, name=name)
            self.tasks.append(task)
            return task

        self.visitor = v.VisitorColours(
            SimpleNamespace(async_create_task=enqueue), self.ctx
        )
        self.visitor.master_open = lambda: True

    def assert_conservatory_untouched(self):
        self.assertNotIn("light.twinkly_conservatory", self.scheduler.runtime)
        self.other.scheduled_movie.assert_not_awaited()
        self.other.control_generation.assert_not_called()

    async def test_real_press_blacks_front_first_without_tick_or_rechecks(self):
        first_write = asyncio.Event()
        proceed = asyncio.Event()

        async def write(member, mode):
            if mode == "off":
                first_write.set()
                await proceed.wait()

        self.front.member_mode.side_effect = write
        press = SimpleNamespace(
            data={
                "old_state": SimpleNamespace(state="old"),
                "new_state": SimpleNamespace(
                    state=datetime.now(timezone.utc).isoformat(),
                    attributes={"event_type": "single_press"},
                ),
            }
        )
        self.visitor.button_event(press)
        self.visitor.button_event(press)
        self.assertEqual(len(self.tasks), 1)
        try:
            await asyncio.wait_for(first_write.wait(), timeout=1)
            self.front.validate.assert_not_awaited()
            self.front.native_level.assert_not_awaited()
            self.front.black_frames.assert_not_awaited()
            self.assertEqual(self.front.member_mode.await_args_list[0].args[1], "off")
            self.assertEqual(self.front._flourish_recovery, ("Movie: Snow", 80))
        finally:
            proceed.set()
            await self.tasks[0]
        self.assertEqual(
            [c.args[1] for c in self.front.member_mode.await_args_list],
            ["off", "off", "rt", "rt"],
        )
        self.front.native_level.assert_awaited_once_with(100)
        self.front.black_frames.assert_awaited_once_with(1)
        self.front.send.assert_awaited_once()
        self.front.start_stream_worker.assert_called_once()
        self.assertEqual(self.front.flourish_render[1], "Candy cane")
        self.assert_conservatory_untouched()

    async def test_changed_or_expired_session_revalidates_before_writing(self):
        for fault in ("changed", "expired", "uncertain"):
            with self.subTest(fault=fault):
                self.front.tokens["a"] = "other" if fault == "changed" else "session1"
                self.front.expiry["a"] = (
                    0 if fault == "expired" else time.monotonic() + 300
                )
                self.front._native_reconcile_required = fault == "uncertain"
                self.front.validate = AsyncMock(side_effect=TimeoutError("timed out"))
                with self.assertRaises(TimeoutError):
                    await self.front.begin_flourish(
                        "Movie: Snow", "Candy cane", [], [], 10, 255, button=True
                    )
                self.front.validate.assert_awaited_once()
                self.front.member_mode.assert_not_awaited()

    async def test_failure_after_black_restores_previous_movie(self):
        self.front.native_level.side_effect = [TimeoutError("timed out"), None]
        with self.assertLogs(level="ERROR"):
            await self.visitor.dispatch()
        self.assertEqual(self.front.native_effect, "Movie: Snow")
        self.assertEqual(self.front.native_brightness, 80)
        self.assertIsNone(self.front._flourish_recovery)
        self.assertEqual(
            self.front.member_mode.await_args_list[-1].args,
            (self.front.master, "movie"),
        )
        self.front.start_stream_worker.assert_not_called()
        self.assert_conservatory_untouched()

    async def test_active_press_dips_owned_stream_only(self):
        await self.visitor.dispatch()
        token = self.front.flourish_render[0]
        self.front.active = True
        self.front.member_mode.reset_mock()
        await self.visitor.dispatch()
        dip_token, end = self.front._button_dip
        self.assertIs(dip_token, token)
        self.assertIs(self.front.flourish_render[0], token)
        self.front.member_mode.assert_not_awaited()
        with patch.dict(
            Group.send_member.__globals__,
            {"__package__": PACKAGE, "SPIRAL_EFFECTS": ()},
        ):
            frame = self.front.send_member
            self.assertEqual(await frame(self.front.master, end - 0.5), bytes(30))
            self.assertNotEqual(await frame(self.front.master, end), bytes(30))
            self.front.acknowledge_flourish(token)
            self.front.flourish_render = None
            self.assertNotEqual(await frame(self.front.master, end - 0.5), bytes(30))
        self.assert_conservatory_untouched()

    async def test_off_busy_or_missing_front_never_redirects(self):
        self.show.status = "ready"
        await self.visitor.dispatch()
        self.show.status = "idle"
        self.ctx["maintenance"].enabled = True
        await self.visitor.dispatch()
        self.ctx["maintenance"].enabled = False
        self.front.native_effect = None
        await self.visitor.dispatch()
        self.ctx["virtual_groups"].remove(self.front)
        await self.visitor.dispatch()
        self.front.member_mode.assert_not_awaited()
        self.assert_conservatory_untouched()

    async def test_disabled_while_waiting_for_show_lock_is_ignored(self):
        async with self.show._lifecycle_lock:
            task = asyncio.create_task(self.visitor.flourish())
            await asyncio.sleep(0)
            self.visitor.fallback_enabled = False
        await task
        self.front.member_mode.assert_not_awaited()
        self.assert_conservatory_untouched()
