"""Standalone tests without Home Assistant imports."""
import importlib.util
from pathlib import Path
import sys
import unittest

path = Path(__file__).resolve().parents[1] / "custom_components/twinkly_area_state/orchestra.py"
spec = importlib.util.spec_from_file_location("orchestra_under_test", path)
o = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = o
spec.loader.exec_module(o)

class OrchestraTests(unittest.TestCase):
    points = [(x,y) for x in range(11) for y in range(11)]

    def test_all_presets(self):
        for preset in o.PRESETS:
            notes = [o.Note(100, cue_id="first")]
            a = o.render(self.points, preset, notes, 200)
            self.assertEqual(len(a), 363)
            self.assertTrue(any(a), preset)
            self.assertEqual(a, o.render(self.points, preset, notes, 200))
            self.assertFalse(any(o.render(self.points, preset, notes, 0)))
            self.assertFalse(any(o.render(self.points, preset, notes, 5000)))

    def test_remap_scale_translation(self):
        moved = [(x*3+20,y*3-10) for x,y in self.points]
        for preset in o.PRESETS:
            notes = [o.Note(0)]
            self.assertEqual(o.render(self.points,preset,notes,150),
                             o.render(moved,preset,notes,150))

    def test_wire_format(self):
        self.assertEqual(o.pack_rgb(bytes([1,2,3,4,5,6]),4),
                         bytes([0,1,2,3,0,4,5,6]))

    def test_clock(self):
        for i in range(3600):
            self.assertEqual(o.frame_index(o.frame_time(i)), i)

    def test_invalid_geometry(self):
        with self.assertRaises(ValueError):
            o.render([(0,0)], "kick", [], 0)

if __name__ == "__main__":
    unittest.main()
