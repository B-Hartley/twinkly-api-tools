import importlib.util
from pathlib import Path
import sys
import types
import unittest

root = Path(__file__).resolve().parents[1] / "custom_components/twinkly_area_state"
package = types.ModuleType("_orchestra_test_package")
package.__path__ = [str(root)]
sys.modules[package.__name__] = package
from _orchestra_test_package.orchestra import Note
from _orchestra_test_package.orchestra_score import Controller, Fixture, Season, Track, Score, PreparedScore

def season(n=3, reviewed=True):
    points = tuple((x,y) for x in range(n) for y in range(n))
    pixels = tuple(("a",i) for i in range(len(points)))
    f = Fixture("bush",pixels,points,"geometry-v1",reviewed)
    return Season("season-"+str(n),{"a":Controller(len(points),4)},{"bush":f},{"kick":"bush"})

class ScoreTests(unittest.TestCase):
    def setUp(self):
        self.score = Score(2000,(Track("kick","kick",(Note(100),)),),((500,700),))

    def test_same_score_new_map(self):
        for n in (3,5):
            p = PreparedScore(self.score,season(n))
            frame = p.render_at(200)["a"]
            self.assertEqual(len(frame),4*n*n)
            self.assertTrue(any(frame))
            self.assertEqual(frame,p.render_at(200)["a"])
            self.assertFalse(any(p.render_at(600)["a"]))
            self.assertFalse(any(p.render_at(2000)["a"]))

    def test_unreviewed(self):
        with self.assertRaisesRegex(ValueError,"unreviewed"):
            PreparedScore(self.score,season(reviewed=False))

    def test_overlap(self):
        s = season()
        f = s.fixtures["bush"]
        other = Fixture("other",f.pixels,f.points,"v1",True)
        with self.assertRaisesRegex(ValueError,"Overlapping"):
            Season("v2",s.controllers,{"bush":f,"other":other},s.roles)

    def test_optional(self):
        p = PreparedScore(Score(1000,(Track("missing","kick",(),False),)),season())
        self.assertEqual(p.skipped,("missing",))
        self.assertFalse(any(p.render_at(100)["a"]))

    def test_frame_clock(self):
        p = PreparedScore(self.score,season())
        self.assertEqual(p.render_frame(3),p.render_at(200))

if __name__ == "__main__":
    unittest.main()
