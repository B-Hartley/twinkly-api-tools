import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("car_calibration",
    Path(__file__).resolve().parents[1] / "tools" / "calibrate_symphony_car.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def rows(latencies):
    return [{"trial": str(i), "marker_seconds": "10",
             "command_delay_seconds": "2", "flash_seconds": str(12 + latency)}
            for i, latency in enumerate(latencies)]


class CalibrationTests(unittest.TestCase):
    def test_consistent_samples(self):
        r = module.calibrate(rows([.8, .9, 1, 1.1, 1.2]))
        self.assertEqual(r["candidate_advance_ms"], 1000)
        self.assertTrue(r["consistent"])
        self.assertFalse(r["physical_release_authorized"])

    def test_inconsistent_samples(self):
        self.assertFalse(module.calibrate(rows([.5, 1, 1, 1, 4]))["consistent"])

    def test_insufficient_and_invalid_samples(self):
        for values in ([1]*4, [1]*4+[-1], [1]*4+[float("nan")]):
            with self.assertRaises(ValueError):
                module.calibrate(rows(values))
