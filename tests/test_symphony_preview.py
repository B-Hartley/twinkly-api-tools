import base64
from pathlib import Path
import sys
import types
import unittest

package = types.ModuleType("_symphony_preview_tests")
package.__path__ = [str(Path(__file__).resolve().parents[1] / "custom_components/twinkly_area_state")]
sys.modules[package.__name__] = package
from _symphony_preview_tests.symphony import draft_score
from _symphony_preview_tests.symphony_preview import preview_chunk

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

    def test_blackout(self):
        data, roles = layout()
        a = preview_chunk(data,roles,1620,1,1)
        self.assertFalse(any(base64.b64decode(a["frames"][0])))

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
