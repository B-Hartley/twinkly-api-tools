import pathlib
import sys
import types
import unittest
import random

ROOT = pathlib.Path(__file__).resolve().parents[1] / "custom_components/twinkly_area_state"
pkg = types.ModuleType("_flourish_test")
pkg.__path__ = [str(ROOT)]
sys.modules[pkg.__name__] = pkg
from _flourish_test.flourish_library import frame, choose, zones_for, PALETTES, DURATIONS


class FlourishTests(unittest.TestCase):
    def setUp(self):
        self.m = {"mac": "a", "name": "BackL Bush", "led_count": 4, "width": 4}
        self.zones = [(("a", (0, 1)),), (("a", (2, 3)),)]
        self.palette = PALETTES["Traditional"]

    def test_frame_sizes_and_brightness(self):
        for name in DURATIONS:
            if name == "Countdown":
                continue
            for width in (3, 4):
                m = dict(self.m, width=width)
                for elapsed in (0, 1, 10, 50):
                    data = frame(m, self.zones, name, self.palette, elapsed, DURATIONS[name], 64)
                    self.assertEqual(len(data), 4*width)
                    self.assertLessEqual(max(data), 64)
                    self.assertEqual(data, frame(m, self.zones, name, self.palette, elapsed, DURATIONS[name], 64))
                    if width == 4:
                        self.assertEqual(data[::4], bytes(4))

    def test_no_immediate_repeat(self):
        rng = random.Random(7)
        previous = None
        for _ in range(30):
            current = choose(PALETTES, previous, rng)
            self.assertNotEqual(current, previous)
            previous = current
        self.assertEqual(choose(["only"], "only", rng), "only")
        self.assertIsNone(choose([]))

    def test_unsupported_maps(self):
        g = types.SimpleNamespace(members=[self.m], chase_zones=[], house_zones=[], patterns={})
        self.assertEqual(zones_for(g, "Window pane chase"), [])
        self.assertEqual(zones_for(g, "Countdown"), [])
        self.assertTrue(zones_for(g, "Bush chase"))

    def test_grand_illumination_fades(self):
        self.assertEqual(frame(self.m,self.zones,"Grand illumination",self.palette,30,30,255),bytes(16))
        self.assertGreater(max(frame(self.m,self.zones,"Grand illumination",self.palette,22,30,255)),0)
