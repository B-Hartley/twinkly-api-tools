import asyncio
import pathlib
import sys
import types
import unittest
from unittest.mock import AsyncMock, Mock, patch

ROOT = pathlib.Path(__file__).resolve().parents[1] / "custom_components/twinkly_area_state"
PACKAGE = "_recovery_test"
package = types.ModuleType(PACKAGE)
package.__path__ = [str(ROOT)]
sys.modules[PACKAGE] = package
from _recovery_test.recovery_policy import eligible, reload_blocker, safe_to_reload
from _recovery_test.recovery import Recovery

class RecoveryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.group = types.SimpleNamespace(native_effect="Movie: A", active=False, error=False)
        self.show = types.SimpleNamespace(status="idle", _lifecycle_lock=asyncio.Lock())
        self.ctx = {"show":self.show, "maintenance":types.SimpleNamespace(draining=False),
                    "virtual_groups":[self.group], "lock":asyncio.Lock()}
        self.state = {"transport_failure_since":100, "communication_failures":4}
        self.scheduler = types.SimpleNamespace(idle=lambda:True, house_task=None, house_controller=None,
            profile=lambda key:types.SimpleNamespace(enabled=True),
            state=lambda key:self.state, groups=lambda:[("front",self.group)], notify=Mock())
        self.store = types.SimpleNamespace(async_load=AsyncMock(return_value={}), async_save=AsyncMock())
        self.hass = types.SimpleNamespace(config_entries=types.SimpleNamespace(async_reload=AsyncMock(return_value=True), async_get_entry=Mock(return_value=None)))
        self.recovery = Recovery(self.hass,self.ctx,self.scheduler,self.store,"entry")

    def check(self, clock=700, wall=10000, last=None):
        return eligible(self.ctx,self.scheduler,clock,wall,last)

    def test_diagnostic_blocker_matches_reload_safety_gate(self):
        cases = (
            (self.ctx, "recovery_reloading", True, "reload_in_progress"),
            (self.scheduler, "manual_holds_dirty", True, "manual_hold_storage"),
            (self.scheduler, "hold_storage_status", "save_failed", "manual_hold_storage"),
            (self.show, "status", "ready", "show_or_house_activity"),
            (self.ctx["maintenance"], "draining", True, "maintenance"),
            (self.group, "active", True, "stream_or_group_error"),
            (self.state, "daylight_shutdown_generation", 0, "display_transition_or_override"),
            (self.state, "window_shutdown_generation", 0, "display_transition_or_override"),
            (self.state, "override", 701, "display_transition_or_override"),
        )
        missing = object()
        for target, key, value, reason in cases:
            with self.subTest(reason=reason, key=key):
                if isinstance(target, dict):
                    old = target.get(key, missing)
                    target[key] = value
                else:
                    old = getattr(target, key, missing)
                    setattr(target, key, value)
                try:
                    self.assertEqual(reload_blocker(self.ctx, self.scheduler, 700, 10000, None),
                                     reason)
                    self.assertFalse(safe_to_reload(self.ctx, self.scheduler, 700, 10000, None))
                    self.assertFalse(self.check())
                finally:
                    if isinstance(target, dict):
                        if old is missing:
                            target.pop(key)
                        else:
                            target[key] = old
                    elif old is missing:
                        delattr(target, key)
                    else:
                        setattr(target, key, old)
        self.assertIsNone(reload_blocker(self.ctx, self.scheduler, 700, 10000, None))
        self.assertTrue(self.check())
        self.assertEqual(reload_blocker(self.ctx, self.scheduler, 700, 10000, float("nan")),
                         "invalid_cooldown")

    async def test_recovery_diagnostics_are_read_only_and_separate_threshold_from_safety(self):
        with patch(PACKAGE+".recovery.monotonic", return_value=700), \
                patch(PACKAGE+".recovery.time", return_value=10000):
            result = self.recovery.diagnostics()
            self.assertIsNone(result["reload_blocker"])
            self.assertTrue(result["transport_failure_threshold_met"])
            self.assertEqual(result["cooldown_remaining_seconds"], 0)
            self.assertEqual(result["discovery_probe_candidates"], 0)
            self.recovery.last_attempt = 9999.25
            result = self.recovery.diagnostics()
            self.assertEqual(result["reload_blocker"], "reload_cooldown")
            self.assertEqual(result["cooldown_remaining_seconds"], 3600)
            self.assertTrue(result["transport_failure_threshold_met"])
            self.recovery.last_attempt = 6400
            self.assertIsNone(self.recovery.diagnostics()["reload_blocker"])
            self.state.pop("transport_failure_since")
            self.assertFalse(self.recovery.diagnostics()["transport_failure_threshold_met"])
            self.recovery.closed = True
            self.assertEqual(self.recovery.diagnostics()["reload_blocker"], "closed")
        self.store.async_save.assert_not_awaited()
        self.hass.config_entries.async_reload.assert_not_awaited()
        self.scheduler.notify.assert_not_called()

    async def test_wire_lock_diagnostics_respect_probe_lock_ownership(self):
        async with self.ctx["lock"]:
            self.assertEqual(reload_blocker(self.ctx, self.scheduler, 700, 10000, None),
                             "controller_io")
            self.assertIsNone(reload_blocker(self.ctx, self.scheduler, 700, 10000, None,
                                             own_wire_lock=True))

    def test_pending_window_shutdown_blocks_reload_even_for_generation_zero(self):
        self.state["window_shutdown_generation"]=0
        self.assertFalse(self.check())
        self.state.pop("window_shutdown_generation")
        self.assertTrue(self.check())

    def test_pending_daylight_shutdown_blocks_reload_even_for_generation_zero(self):
        self.state["daylight_shutdown_generation"] = 0
        self.assertFalse(self.check())
        self.state.pop("daylight_shutdown_generation")
        self.assertTrue(self.check())

    def test_unsaved_manual_hold_blocks_reload(self):
        self.scheduler.manual_holds_dirty=True
        self.assertFalse(self.check())
        self.scheduler.manual_holds_dirty=False
        self.assertTrue(self.check())

    def test_uncertain_manual_hold_save_blocks_automatic_reload(self):
        self.scheduler.hold_storage_status="save_failed"
        self.assertFalse(self.check())
        self.scheduler.hold_storage_status="ok"
        self.assertTrue(self.check())

    def test_threshold_and_cooldown(self):
        self.assertFalse(self.check(clock=699))
        self.assertTrue(self.check())
        self.assertFalse(self.check(last=6401))
        self.assertTrue(self.check(last=6400))
        self.assertFalse(self.check(last=11000))

    def test_blockers(self):
        for status in ("preparing","ready","starting","running","stopping","error"):
            self.show.status=status
            self.assertFalse(self.check())
        self.show.status="idle"
        for attr in ("prepared","lights","house_lights","_pending_audio_cleanup"):
            setattr(self.show,attr,object())
            self.assertFalse(self.check())
            setattr(self.show,attr,None)
        self.group.active=True
        self.assertFalse(self.check())
        self.group.active=False
        self.state["daylight_block"]=True
        self.assertFalse(self.check())
        self.state["daylight_block"]=False
        self.group.native_effect=None
        self.assertFalse(self.check())
        self.group.native_effect="Movie: A"
        self.state.pop("transport_failure_since")
        self.assertFalse(self.check())

    async def test_save_before_reload_and_publish_to_new_instance(self):
        new = Recovery(self.hass,self.ctx,self.scheduler,self.store,"entry")
        async def reload(entry):
            self.assertFalse(self.show._lifecycle_lock.locked())
            self.assertTrue(self.ctx["recovery_reloading"])
            self.store.async_save.assert_awaited_once_with({"last_attempt":10000,"outcome":"attempted"})
            self.hass.config_entries.async_get_entry.return_value = types.SimpleNamespace(runtime_data={"recovery": new})
            return True
        self.hass.config_entries.async_reload.side_effect=reload
        with patch(PACKAGE+".recovery.monotonic",return_value=700),patch(PACKAGE+".recovery.time",return_value=10000):
            await self.recovery.reload()
        self.assertEqual(new.last_attempt,10000)
        self.assertEqual(new.outcome,"reloaded")
        self.assertFalse(self.ctx["recovery_reloading"])

    async def test_storage_failure_suppresses_reload(self):
        self.store.async_save.side_effect=OSError("storage unavailable")
        with patch(PACKAGE+".recovery.monotonic",return_value=700),patch(PACKAGE+".recovery.time",return_value=10000):
            await self.recovery.reload()
        self.hass.config_entries.async_reload.assert_not_awaited()
        self.assertEqual(self.recovery.outcome,"storage_failed")

    async def test_recovery_during_persistence_cancels_reload(self):
        async def save(data):
            self.state.pop("transport_failure_since",None)
        self.store.async_save.side_effect=save
        with patch(PACKAGE+".recovery.monotonic",return_value=700),patch(PACKAGE+".recovery.time",return_value=10000):
            await self.recovery.reload()
        self.hass.config_entries.async_reload.assert_not_awaited()
        self.assertEqual(self.recovery.outcome,"cancelled")

    async def test_cooldown_survives_new_instance(self):
        self.store.async_load.return_value={"last_attempt":9000,"outcome":"failed"}
        await self.recovery.load()
        with patch(PACKAGE+".recovery.monotonic",return_value=700),patch(PACKAGE+".recovery.time",return_value=10000):
            await self.recovery.reload()
        self.hass.config_entries.async_reload.assert_not_awaited()

    def test_pending_transition_on_other_group_prevents_reload(self):
        other = types.SimpleNamespace(native_effect=None, active=False, error=False)
        self.ctx["virtual_groups"].append(other)
        other_state = {}
        self.scheduler.groups = lambda: [("front", self.group), ("conservatory", other)]
        self.scheduler.state = lambda key: self.state if key == "front" else other_state
        self.assertTrue(self.check())
        for attribute in ("_flourish_recovery", "flourish_render"):
            setattr(other, attribute, object())
            self.assertFalse(self.check())
            setattr(other, attribute, None)
        for name, value in (("daylight_resume", "Movie: B"), ("recovery_shutdown", True),
                            ("custom", object()), ("until", 701), ("override", 701)):
            other_state[name] = value
            self.assertFalse(self.check(), name)
            other_state.clear()
        other_state.update(until=700, override=699)
        self.assertTrue(self.check())

    async def test_load_failure_defers_reload_without_preventing_setup(self):
        self.store.async_load.side_effect = OSError("storage unavailable")
        with patch(PACKAGE+".recovery.time", return_value=10000):
            await self.recovery.load()
        self.assertEqual(self.recovery.last_attempt, 10000)
        self.assertTrue(self.recovery.storage_error)
        self.assertEqual(self.recovery.outcome, "storage_failed")
        self.assertFalse(self.check(wall=10000, last=self.recovery.last_attempt))
        self.assertTrue(self.check(wall=13600, last=self.recovery.last_attempt))

    async def test_corrupt_recovery_state_defers_reload(self):
        for data in ([], "bad", {"last_attempt": True}, {"last_attempt": "bad"},
                     {"last_attempt": float("nan")}, {"last_attempt": -1},
                     {"outcome": "bad"}):
            self.store.async_load.return_value = data
            with patch(PACKAGE+".recovery.time", return_value=10000):
                await self.recovery.load()
            self.assertTrue(self.recovery.storage_error, data)
            self.assertEqual(self.recovery.last_attempt, 10000)

    async def test_final_save_failure_preserves_success_and_publishes_to_new_instance(self):
        new = Recovery(self.hass, self.ctx, self.scheduler, self.store, "entry")
        self.store.async_save.side_effect = [None, OSError("disk unavailable")]
        async def reload(entry):
            self.hass.config_entries.async_get_entry.return_value = types.SimpleNamespace(runtime_data={"recovery": new})
            return True
        self.hass.config_entries.async_reload.side_effect = reload
        with patch(PACKAGE+".recovery.monotonic", return_value=700), patch(PACKAGE+".recovery.time", return_value=10000):
            await self.recovery.reload()
        self.assertEqual(new.last_attempt, 10000)
        self.assertEqual(new.outcome, "reloaded")
        self.assertTrue(new.storage_error)
        self.assertFalse(self.ctx["recovery_reloading"])
        self.scheduler.notify.assert_called_once()

    async def test_reload_cancellation_releases_guard_and_records_outcome(self):
        self.hass.config_entries.async_reload.side_effect = asyncio.CancelledError
        with patch(PACKAGE+".recovery.monotonic", return_value=700), patch(PACKAGE+".recovery.time", return_value=10000):
            with self.assertRaises(asyncio.CancelledError):
                await self.recovery.reload()
        self.assertFalse(self.ctx["recovery_reloading"])
        self.assertEqual(self.recovery.outcome, "cancelled")
        self.store.async_save.assert_awaited_with({"last_attempt": 10000, "outcome": "cancelled"})

    async def test_failed_reload_is_not_retried_within_cooldown(self):
        self.hass.config_entries.async_reload.return_value = False
        with patch(PACKAGE+".recovery.monotonic", return_value=700), patch(PACKAGE+".recovery.time", return_value=10000):
            await self.recovery.reload()
            await self.recovery.reload()
        self.hass.config_entries.async_reload.assert_awaited_once()
        self.assertEqual(self.recovery.outcome, "failed")
        self.assertFalse(self.recovery.storage_error)

class StartupDiscoveryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        RecoveryTests.setUp(self)
        self.group.native_effect = None
        self.state.clear()
        self.query = AsyncMock(return_value={"ok": True, "data": {
            "mac": "00:00:00:00:00:01", "number_of_led": 100, "bytes_per_led": 4}})
        self.recovery.query = self.query
        self.session = object()
        self.row = {"name": "Lounge", "ip": "192.0.2.1", "mac": "000000000001",
                    "status": "unavailable", "stage": "gestalt", "retryable": True}
        self.ctx.update(devices=[{"name": "Lounge", "ip": self.row["ip"]}],
                        discovery={"status": "complete", "controllers": [self.row]},
                        discovery_retry_since=600, soak_session=self.session)

    def test_discovery_diagnostics_exclude_blocked_or_mismatched_controllers(self):
        with patch(PACKAGE+".recovery.monotonic", return_value=700), \
                patch(PACKAGE+".recovery.time", return_value=10000):
            result = self.recovery.diagnostics()
            self.assertEqual(result["discovery_probe_candidates"], 1)
            self.assertFalse(result["transport_failure_threshold_met"])
            self.group.native_effect = "Movie: A"
            self.assertEqual(self.recovery.diagnostics()["discovery_probe_candidates"], 0)
            self.group.native_effect = None
            self.recovery.identity_mismatches.add(self.row["ip"])
            self.assertEqual(self.recovery.diagnostics()["discovery_probe_candidates"], 0)
            self.recovery.identity_mismatches.clear()
            self.show.status = "running"
            self.assertEqual(self.recovery.diagnostics()["discovery_probe_candidates"], 0)
        self.query.assert_not_awaited()
        self.store.async_save.assert_not_awaited()

    async def test_startup_retry_reloads_only_after_valid_status_response(self):
        with patch(PACKAGE+".recovery.monotonic", return_value=700), patch(PACKAGE+".recovery.time", return_value=10000):
            await self.recovery.probe_discovery()
        self.query.assert_awaited_once_with(self.session, self.row["ip"], "/xled/v1/gestalt")
        self.hass.config_entries.async_reload.assert_awaited_once_with("entry")
        self.assertEqual(self.recovery.last_probe["outcome"], "responsive")
        self.assertEqual(self.recovery.outcome, "reloaded")

    async def test_startup_retry_waits_for_grace_and_quiet_displays(self):
        for clock, native, status in ((659, None, "idle"), (700, "Movie: A", "idle"),
                                      (700, None, "running")):
            self.group.native_effect, self.show.status = native, status
            with patch(PACKAGE+".recovery.monotonic", return_value=clock):
                await self.recovery.probe_discovery()
        self.query.assert_not_awaited()
        self.hass.config_entries.async_reload.assert_not_awaited()

    async def test_non_transport_discovery_failures_never_probe(self):
        for stage, retryable in (("identity", True), ("authentication", True),
                                 ("group", True), ("gestalt", False)):
            self.row.update(stage=stage, retryable=retryable)
            with patch(PACKAGE+".recovery.monotonic", return_value=700):
                await self.recovery.probe_discovery()
        self.query.assert_not_awaited()

    async def test_unreachable_controller_is_rate_limited(self):
        self.query.return_value = {"ok": False, "error": "TimeoutError"}
        for clock in (700, 701, 759, 760):
            with patch(PACKAGE+".recovery.monotonic", return_value=clock):
                await self.recovery.probe_discovery()
        self.assertEqual(self.query.await_count, 2)
        self.assertEqual(self.recovery.last_probe["outcome"], "unreachable")
        self.hass.config_entries.async_reload.assert_not_awaited()

    async def test_multiple_missing_controllers_probed_round_robin(self):
        other = dict(self.row, name="Tree", ip="192.0.2.2")
        self.ctx["devices"].append({"name": "Tree", "ip": other["ip"]})
        self.ctx["discovery"]["controllers"].append(other)
        self.query.return_value = {"ok": False}
        for clock in (700, 760, 820):
            with patch(PACKAGE+".recovery.monotonic", return_value=clock):
                await self.recovery.probe_discovery()
        self.assertEqual([call.args[1] for call in self.query.await_args_list],
                         [self.row["ip"], other["ip"], self.row["ip"]])

    async def test_mismatching_mac_requires_manual_rescan(self):
        self.query.return_value["data"]["mac"] = "00:00:00:00:00:99"
        for clock in (700, 760):
            with patch(PACKAGE+".recovery.monotonic", return_value=clock):
                await self.recovery.probe_discovery()
        self.query.assert_awaited_once()
        self.hass.config_entries.async_reload.assert_not_awaited()
        self.assertEqual(self.recovery.last_probe["outcome"], "identity_mismatch")

    async def test_invalid_hardware_metadata_does_not_trigger_reload(self):
        self.query.return_value["data"]["bytes_per_led"] = 9
        with patch(PACKAGE+".recovery.monotonic", return_value=700):
            await self.recovery.probe_discovery()
        self.assertEqual(self.recovery.last_probe["outcome"], "invalid_identity")
        self.hass.config_entries.async_reload.assert_not_awaited()

    async def test_show_start_during_probe_prevents_reload(self):
        reply = self.query.return_value
        async def read(*args):
            self.show.status = "preparing"
            return reply
        self.query.side_effect = read
        with patch(PACKAGE+".recovery.monotonic", return_value=700):
            await self.recovery.probe_discovery()
        self.query.assert_awaited_once()
        self.store.async_save.assert_not_awaited()
        self.hass.config_entries.async_reload.assert_not_awaited()

    async def test_cooldown_and_maintenance_block_startup_probes(self):
        self.recovery.last_attempt = 9000
        with patch(PACKAGE+".recovery.monotonic", return_value=700), patch(PACKAGE+".recovery.time", return_value=10000):
            await self.recovery.probe_discovery()
            self.recovery.last_attempt = None
            self.ctx["maintenance"].enabled = True
            await self.recovery.probe_discovery()
        self.query.assert_not_awaited()

    async def test_unload_cancels_probe_without_reloading(self):
        entered = asyncio.Event()
        async def read(*args):
            entered.set()
            await asyncio.Event().wait()
        self.query.side_effect = read
        with patch(PACKAGE+".recovery.monotonic", return_value=700):
            self.recovery.task = asyncio.create_task(self.recovery.probe_discovery())
            await asyncio.wait_for(entered.wait(), timeout=1)
            await self.recovery.close()
        self.assertTrue(self.recovery.closed)
        self.assertTrue(self.recovery.task.done())
        self.assertFalse(self.ctx["lock"].locked())
        self.hass.config_entries.async_reload.assert_not_awaited()

    async def test_self_reload_can_unload_without_cancelling_its_own_task(self):
        async def reload(entry):
            self.assertTrue(self.ctx["recovery_reloading"])
            await self.recovery.close()
            return True
        self.hass.config_entries.async_reload.side_effect = reload
        with patch(PACKAGE+".recovery.monotonic", return_value=700), patch(PACKAGE+".recovery.time", return_value=10000):
            self.recovery.task = asyncio.create_task(self.recovery.probe_discovery())
            await self.recovery.task
        self.assertEqual(self.recovery.outcome, "reloaded")
        self.assertFalse(self.ctx["recovery_reloading"])
        self.store.async_save.assert_awaited_with({"last_attempt": 10000, "outcome": "reloaded"})
