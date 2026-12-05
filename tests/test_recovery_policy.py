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
