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
from _recovery_test.recovery_policy import eligible
from _recovery_test.recovery import Recovery
from _recovery_test.const import DOMAIN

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
        self.hass = types.SimpleNamespace(config_entries=types.SimpleNamespace(async_reload=AsyncMock(return_value=True)), data={})
        self.recovery = Recovery(self.hass,self.ctx,self.scheduler,self.store,"entry")

    def check(self, clock=700, wall=10000, last=None):
        return eligible(self.ctx,self.scheduler,clock,wall,last)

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
            self.hass.data={DOMAIN:{"entry":{"recovery":new}}}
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
            self.hass.data = {DOMAIN: {"entry": {"recovery": new}}}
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
