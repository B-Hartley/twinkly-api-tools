import asyncio
import importlib.util
import pathlib
import sys
import types
import unittest
from datetime import datetime
from unittest.mock import AsyncMock, patch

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
                                 native_brightness=80,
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
        self.front.scheduled_movie.assert_awaited_once_with("Movie: A", "Movie: B", 191)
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
        self.front.scheduled_movie.assert_awaited_once_with("Movie: A", "Movie: B", 80)
        self.scheduler.manual(self.key, off=True)
        self.assertEqual(self.scheduler.state(self.key)["override"], 0)
        self.assertEqual(self.scheduler.state(self.key)["until"], 0)

    async def test_flourish_and_return(self):
        with patch(PACKAGE + ".display_scheduler.monotonic", return_value=100):
            self.assertTrue(await self.scheduler.flourish())
            await self.scheduler.tick()
        self.front.scheduled_movie.assert_awaited_once_with("Movie: A", "Movie: B", 255)
        self.front.scheduled_movie.reset_mock()
        with patch(PACKAGE + ".display_scheduler.monotonic", return_value=221):
            await self.scheduler.tick()
        self.front.scheduled_movie.assert_awaited_once_with("Movie: A", "Movie: B", 191)
        self.back.scheduled_movie.assert_not_awaited()

    async def test_independent_profiles(self):
        self.back.native_effect = "Movie: B"
        self.scheduler.profiles["light.twinkly_conservatory"] = DisplayProfile(
            evening_max=60, evening_min=30, movies=("Movie: B",))
        await self.scheduler.tick()
        self.front.scheduled_movie.assert_awaited_once_with("Movie: A", "Movie: B", 191)
        self.back.scheduled_movie.assert_awaited_once_with("Movie: B", "Movie: B", 128)
