import base64
import json
from pathlib import Path
import sys
import types
import unittest

package = types.ModuleType("_symphony_preview_tests")
package.__path__ = [str(Path(__file__).resolve().parents[1] / "custom_components/twinkly_area_state")]
sys.modules[package.__name__] = package
from _symphony_preview_tests.symphony import draft_score
from _symphony_preview_tests.symphony_preview import preview_chunk, house_timeline

def layout():
    maps, roles = {}, {}
    for i, track in enumerate(draft_score().tracks):
        key = "fixture_" + str(i)
        maps[key] = {"source":"2d","count":9,
                     "points":[(x+i*4,y) for x in range(3) for y in range(3)]}
        roles[track.role] = key
    return {"maps":maps,"aliases":{}}, roles

class PreviewTests(unittest.TestCase):
    def test_frame_sizes_and_seek(self):
        data, roles = layout()
        a = preview_chunk(data, roles, 2850, 2, 0.5)
        b = preview_chunk(data, roles, 2851, 1, 0.5)
        self.assertEqual(a["frames"][1],b["frames"][0])
        self.assertEqual(len(base64.b64decode(a["frames"][0])),len(a["points"])*3)
        self.assertTrue(any(base64.b64decode(a["frames"][0])))

    def test_fixture_spans_match_rgb_byte_order(self):
        data, roles = layout()
        a = preview_chunk(data, roles, 2850, 1, 1)
        self.assertEqual(a["format"], "RGB")
        self.assertEqual(a["fps"], 15)
        self.assertEqual(a["start_frame"], 2850)
        self.assertEqual([x["key"] for x in a["leaves"]], sorted(data["maps"]))
        expected = []
        for leaf in a["leaves"]:
            points = data["maps"][leaf["key"]]["points"]
            self.assertEqual(leaf["count"], len(points))
            expected.extend(points)
        self.assertEqual(a["points"], expected)
        self.assertEqual(len(base64.b64decode(a["frames"][0])),
                         3 * sum(x["count"] for x in a["leaves"]))

    def test_house_scenes_are_complete_and_safe_to_skip(self):
        path = Path(package.__path__[0]) / "symphony_house_cues.json"
        plan = json.loads(path.read_text(encoding="utf-8"))
        targets = set(plan["targets"])
        self.assertFalse(plan["enabled_by_default"])
        timeline = house_timeline()
        times = [at for at, _ in timeline]
        self.assertEqual(times, sorted(set(times)))
        self.assertEqual(times[0], 0)
        self.assertLess(times[-1], 240)
        for at, cues in timeline:
            covered = set()
            for cue in cues:
                self.assertFalse(covered.intersection(cue["targets"]))
                covered.update(cue["targets"])
                self.assertFalse({"car_wake", "car_flash"}.intersection(cue))
                if not cue.get("off"):
                    self.assertEqual(len(cue["rgb"]), 3)
                    self.assertTrue(all(type(v) is int and 0 <= v <= 255 for v in cue["rgb"]))
                    self.assertTrue(0 < cue["brightness"] <= 255)
            self.assertEqual(covered, targets, f"Incomplete scene at {at}")
        def scene_at(time):
            return next(cues for at, cues in reversed(timeline) if at <= time)
        for time in (0, 106, 109, 111.999, 185, 189.999, 239.9):
            self.assertTrue(all(c.get("off") for c in scene_at(time)), time)
        quiet = [c for c in scene_at(112) if not c.get("off")]
        self.assertEqual(len(quiet), 1)
        self.assertLessEqual(quiet[0]["brightness"], 50)
        self.assertTrue(all(not c.get("off") for c in scene_at(190)))

    def test_kitchen_disco_is_independent_of_hall_and_exterior(self):
        def scene_at(time):
            cues = next(cues for at, cues in reversed(house_timeline()) if at <= time)
            return {key: cue for cue in cues for key in cue["targets"]}
        scene = scene_at(16)
        self.assertFalse(scene["house:kitchen_disco"].get("off"))
        self.assertTrue(scene["house:hall"]["off"])
        self.assertTrue(scene["house:front_door"]["off"])
        scene = scene_at(154)
        self.assertNotEqual(scene["house:kitchen_disco"]["rgb"], scene["house:hall"]["rgb"])
        for at, rgb in ((198, [220,40,35]), (206, [35,200,85])):
            self.assertEqual(scene_at(at)["house:kitchen_disco"]["rgb"], rgb)
        self.assertTrue(scene_at(239.9)["house:kitchen_disco"]["off"])

    def test_preview_exposes_canonical_house_timeline(self):
        data, roles = layout()
        result = preview_chunk(data, roles, 0, 1, 1)
        self.assertEqual(result["house_timeline"], house_timeline())

    def test_blackout(self):
        data, roles = layout()
        a = preview_chunk(data,roles,1620,1,1)
        self.assertFalse(any(base64.b64decode(a["frames"][0])))

    def test_shared_instruments_obey_rehearsal_brightness(self):
        data, roles = layout()
        shared = next(iter(data["maps"]))
        roles = {role: shared for role in roles}
        full = preview_chunk(data, roles, 2850, 15, 1)
        dimmed = preview_chunk(data, roles, 2850, 15, .02)
        self.assertTrue(any(any(base64.b64decode(frame)) for frame in full["frames"]))
        for full_frame, dim_frame in zip(full["frames"], dimmed["frames"]):
            raw = base64.b64decode(dim_frame)
            self.assertLessEqual(max(raw), 5)
            self.assertEqual(raw, bytes(round(v * .02)
                                       for v in base64.b64decode(full_frame)))

    def test_missing_required_role(self):
        data, roles = layout()
        del roles["kick"]
        with self.assertRaisesRegex(ValueError,"Missing or unreviewed"):
            preview_chunk(data,roles,0,1,1)

    def test_chunk_bound(self):
        data, roles = layout()
        with self.assertRaises(ValueError):
            preview_chunk(data,roles,3599,2,1)

if __name__ == "__main__":
    unittest.main()
