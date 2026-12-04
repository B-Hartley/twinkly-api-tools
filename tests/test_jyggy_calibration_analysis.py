import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("jyggy_analysis",
    Path(__file__).resolve().parents[1] / "tools" / "analyse_jyggy_calibration.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def samples(values):
    return [{"command_seconds": str(10*i),
             "flash_seconds": "" if v is None else str(10*i+v)}
            for i,v in enumerate(values)]


class JyggyAnalysisTests(unittest.TestCase):
    def test_consistent(self):
        result = module.analyse(samples([.8,.9,1,1.1,1.2]))
        self.assertEqual(result["suggested_advance_ms"],1000)
        self.assertFalse(result["physical_release_authorized"])

    def test_no_candidate_for_misses_or_jitter(self):
        for values in ([1]*5+[None], [1,1,1,1,4], [4]*5, [1]*4, []):
            with self.subTest(values=values):
                self.assertIsNone(module.analyse(samples(values))["suggested_advance_ms"])
