from pathlib import Path
import sys
import types
import unittest

package = types.ModuleType("_countdown_test_package")
package.__path__ = [str(Path(__file__).resolve().parents[1] / "custom_components/twinkly_area_state")]
sys.modules[package.__name__] = package
from _countdown_test_package.orchestra import Note
from _countdown_test_package.orchestra_score import Controller, Fixture, Season, Track, Score, PreparedScore

class CountdownTests(unittest.TestCase):
    def prepare(self, width, reverse=False):
        points = tuple((x,y) for y in range(21) for x in range(13))
        indices = tuple(reversed(range(len(points)))) if reverse else tuple(range(len(points)))
        window = Fixture("window",tuple(("window",i) for i in indices),points,"v1",True)
        bush = Fixture("bush",tuple(("bush",i) for i in range(len(points))),points,"v1",True)
        season = Season("test",{"window":Controller(len(points),width),
                               "bush":Controller(len(points),width)},
                        {"window":window,"bush":bush},{"countdown":"window","kick":"bush"})
        score = Score(7000,(Track("kick","kick",(Note(1000,duration_ms=5000),)),),
                      ((3500,3600),),countdown=tuple((1000+i*1000,5-i) for i in range(5)))
        return PreparedScore(score,season)

    def test_wire_formats(self):
        rgb = self.prepare(3)
        rgbw = self.prepare(4)
        for t in (1000,2000,3000,4000,5000):
            a = rgb.render_at(t)
            b = rgbw.render_at(t)
            self.assertTrue(any(a["window"]))
            self.assertFalse(any(a["bush"]))
            self.assertEqual(a["window"],b"".join(b["window"][i+1:i+4] for i in range(0,len(b["window"]),4)))
            self.assertFalse(any(b["window"][::4]))

    def test_reverse_wire_order(self):
        a=self.prepare(3).render_at(1000)["window"]
        b=self.prepare(3,True).render_at(1000)["window"]
        self.assertEqual(a,b"".join(b[i:i+3] for i in range(len(b)-3,-1,-3)))

    def test_blackout_precedence(self):
        frames=self.prepare(3).render_at(3550)
        self.assertTrue(all(not any(frame) for frame in frames.values()))

    def test_distinct_digits(self):
        p=self.prepare(3)
        self.assertEqual(len({p.render_at(t)["window"] for t in range(1000,6000,1000)}),5)

    def test_countdown_uses_final_brightness_once(self):
        for width in (3, 4):
            prepared = self.prepare(width)
            full = prepared.render_at(1000)
            dimmed = prepared.render_at(1000, .02)
            self.assertEqual(max(dimmed["window"]), 5)
            for key, frame in full.items():
                self.assertEqual(dimmed[key], bytes(round(v * .02) for v in frame))
            self.assertFalse(any(prepared.render_at(3550, .02)["window"]))

if __name__ == "__main__":
    unittest.main()
