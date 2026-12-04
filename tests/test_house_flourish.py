import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest

spec = importlib.util.spec_from_file_location("house_flourish", Path(__file__).resolve().parents[1] /
    "custom_components/twinkly_area_state/house_flourish.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

class HouseFlourishTests(unittest.TestCase):
    def test_away_guard(self):
        states = {key: SimpleNamespace(state="not_home") for key in m.HOUSEHOLD}
        states["zone.home"] = SimpleNamespace(state="0")
        self.assertTrue(m.permitted("away", states))
        for bad in ("home", "unknown", "unavailable"):
            states[m.HOUSEHOLD[0]].state = bad
            self.assertFalse(m.permitted("away", states))
        states[m.HOUSEHOLD[0]].state = "not_home"
        states["zone.home"].state = "1"
        self.assertFalse(m.permitted("away", states))
        self.assertFalse(m.permitted("never", states))
        self.assertTrue(m.permitted("always", states))

    def test_cues_complete_and_blackout_at_end(self):
        for name in ("Window pane chase", "Grand illumination", "Christmas magic", "Candy cane", "Countdown"):
            cues = m.room_cues(name, [(255,0,0), (0,255,0)], 2, 20)
            self.assertEqual({c["targets"][0] for c in cues}, set(m.ROOMS))
            self.assertTrue(all(c.get("off") for c in m.room_cues(name, [(255,0,0)], 20, 20)))

    def test_kitchen_and_hall_alternate(self):
        for elapsed in (0, 2):
            cues = m.room_cues("Christmas magic", [(255,0,0)], elapsed, 20)
            lit = {c["targets"][0] for c in cues if not c.get("off")}
            self.assertEqual(len(lit.intersection({"house:hall", "house:kitchen_disco"})), 1)
