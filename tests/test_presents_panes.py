"""Regression tests for the physically verified Presents LED split."""
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location(
    "panes", Path(__file__).resolve().parents[1] / "custom_components" /
    "twinkly_area_state" / "panes.py"
)
panes = importlib.util.module_from_spec(spec)
spec.loader.exec_module(panes)


class PresentsPanesTest(unittest.TestCase):
    def test_verified_ranges(self):
        self.assertEqual(panes.DEFAULTS["presents"], 3)
        zones = panes.pane_indices("Presents", 150)
        self.assertEqual(zones, [list(range(16)), list(range(16, 52)), list(range(52, 150))])
        self.assertEqual([i for zone in zones for i in zone], list(range(150)))
        self.assertEqual([panes.pane_label("Presents", i) for i in range(3)],
                         ["Small", "Medium", "Large"])

    def test_wrong_count_rejected(self):
        with self.assertRaises(ValueError):
            panes.pane_indices("Presents", 149)

    def test_verified_order_ignores_reverse(self):
        self.assertEqual(panes.pane_indices("Presents", 150, True),
                         panes.pane_indices("Presents", 150, False))

    def test_existing_window_splits(self):
        self.assertEqual([len(z) for z in panes.pane_indices("Office Left", 210)],
                         [63, 84, 63])
        self.assertEqual([len(z) for z in panes.pane_indices("Front Right", 600)],
                         [300, 300])


if __name__ == "__main__":
    unittest.main()
