import sys
import types
import unittest
from pathlib import Path

package = types.ModuleType("_rehearsal_history_tests")
package.__path__ = [str(Path(__file__).resolve().parents[1] / "custom_components/twinkly_area_state")]
sys.modules[package.__name__] = package
from _rehearsal_history_tests.rehearsal_history import RehearsalHistory


class Store:
    data = None
    fail = False

    async def async_load(self):
        return self.data

    async def async_save(self, data):
        if self.fail:
            raise OSError("disk unavailable")
        self.data = data


class HistoryTests(unittest.IsolatedAsyncioTestCase):
    async def test_bounded_reload(self):
        store = Store()
        history = RehearsalHistory(store)
        for i in range(12):
            await history.record({"outcome": "finished", "ended_at": str(i), "frames_sent": i})
        restored = RehearsalHistory(store)
        await restored.load()
        self.assertEqual(len(restored.reports), 10)
        self.assertEqual(restored.reports[0]["frames_sent"], 11)
        self.assertEqual(restored.reports[-1]["frames_sent"], 2)

    async def test_save_failure_retains_memory(self):
        store = Store()
        store.fail = True
        history = RehearsalHistory(store)
        await history.record({"outcome": "cancelled", "ended_at": "now"})
        self.assertTrue(history.storage_error)
        self.assertEqual(history.reports[0]["outcome"], "cancelled")

    async def test_interrupted_shutdown_result_survives_restart(self):
        store = Store()
        history = RehearsalHistory(store)
        for ok in (True, False):
            await history.record({"outcome": "cancelled", "ended_at": str(ok),
                                  "display_restored": False, "shutdown_ok": ok})
        restored = RehearsalHistory(store)
        await restored.load()
        self.assertIs(restored.reports[0]["shutdown_ok"], False)
        self.assertIs(restored.reports[1]["shutdown_ok"], True)
