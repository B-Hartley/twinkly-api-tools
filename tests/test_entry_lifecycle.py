"""Exercise actual unload orchestration without HA or device I/O."""
import asyncio
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock

path=Path(__file__).resolve().parents[1]/"custom_components/twinkly_area_state/lifecycle.py"
spec=importlib.util.spec_from_file_location("twinkly_lifecycle_test",path)
module=importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class DrainTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.first=SimpleNamespace(close=AsyncMock())
        self.second=SimpleNamespace(close=AsyncMock())
        self.ctx={
            "lock":asyncio.Lock(),
            "maintenance":SimpleNamespace(transition=asyncio.Lock()),
            "recovery":SimpleNamespace(close=AsyncMock()),
            "display_scheduler":SimpleNamespace(close=AsyncMock(),notify=Mock(),flush_manual_holds=AsyncMock()),
            "soak":SimpleNamespace(stop=AsyncMock()),
            "visitor":SimpleNamespace(close=AsyncMock()),
            "show":SimpleNamespace(stop=AsyncMock(),_pending_audio_cleanup=None),
            "virtual_groups":[self.first,self.second],
        }

    async def test_independent_failures_do_not_skip_other_cleanup_and_are_retryable(self):
        self.ctx["display_scheduler"].close.side_effect=RuntimeError("house offline")
        self.first.close.side_effect=OSError("controller offline")
        with self.assertLogs(level="ERROR"):
            self.assertFalse(await module.drain_entry(self.ctx))
        self.assertTrue(self.ctx["unloading"])
        self.assertEqual(self.ctx["unload_errors"],["Display scheduler: RuntimeError","Controller group 1: OSError"])
        self.ctx["recovery"].close.assert_awaited_once()
        self.ctx["soak"].stop.assert_awaited_once()
        self.ctx["visitor"].close.assert_awaited_once()
        self.ctx["show"].stop.assert_awaited_once()
        self.second.close.assert_awaited_once()
        self.ctx["display_scheduler"].close.side_effect=None
        self.first.close.side_effect=None
        self.assertTrue(await module.drain_entry(self.ctx))
        self.assertEqual(self.ctx["unload_errors"],[])

    async def test_pending_audio_blocks_unload_even_when_stop_returns_normally(self):
        self.ctx["show"]._pending_audio_cleanup={"speaker":"media_player.approach"}
        self.assertFalse(await module.drain_entry(self.ctx))
        self.assertIn("Show audio cleanup pending",self.ctx["unload_errors"])
        self.second.close.assert_awaited_once()

    async def test_cancellation_is_not_reported_as_success(self):
        self.ctx["recovery"].close.side_effect=asyncio.CancelledError
        with self.assertRaises(asyncio.CancelledError):
            await module.drain_entry(self.ctx)
        self.assertTrue(self.ctx["unloading"])
        self.assertTrue(self.ctx["unload_errors"])

    async def test_unloading_flag_visible_before_waiting_for_maintenance(self):
        entered=asyncio.Event()
        async def drain():
            entered.set()
            return await module.drain_entry(self.ctx)
        async with self.ctx["maintenance"].transition:
            task=asyncio.create_task(drain())
            await entered.wait()
            self.assertTrue(self.ctx["unloading"])
            self.ctx["recovery"].close.assert_not_awaited()
        self.assertTrue(await task)

    async def test_waits_for_admitted_wire_operation_even_without_groups(self):
        self.ctx["virtual_groups"]=[]
        entered=asyncio.Event()
        async def stop():
            entered.set()
        self.ctx["show"].stop.side_effect=stop
        async with self.ctx["lock"]:
            task=asyncio.create_task(module.drain_entry(self.ctx))
            await entered.wait()
            self.assertFalse(task.done())
        self.assertTrue(await task)

    async def test_manual_holds_flushed_after_last_group_cleanup(self):
        order=[]
        async def close():
            order.append("group")
        async def flush():
            order.append("hold")
        self.second.close.side_effect=close
        self.ctx["display_scheduler"].flush_manual_holds.side_effect=flush
        self.assertTrue(await module.drain_entry(self.ctx))
        self.assertEqual(order,["group","hold"])

    async def test_unresolved_hold_write_prevents_platform_unload(self):
        self.ctx["display_scheduler"].flush_manual_holds.side_effect=OSError("disk")
        with self.assertLogs(level="ERROR"):
            self.assertFalse(await module.drain_entry(self.ctx))
        self.assertIn("Manual display holds: OSError",self.ctx["unload_errors"])
        self.second.close.assert_awaited_once()
