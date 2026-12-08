import base64
import importlib.util
from pathlib import Path
import sys
import types
import unittest

root = Path(__file__).resolve().parents[1] / "custom_components/twinkly_area_state"
package = types.ModuleType("_orchestra_test_package")
package.__path__ = [str(root)]
sys.modules[package.__name__] = package
from _orchestra_test_package.orchestra import Note, PRESETS, render, pack_rgb
from _orchestra_test_package.orchestra_preview import audition, audition_notes, audition_duration_ms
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

    def test_shared_fixture_respects_final_output_brightness(self):
        points = tuple((x, y) for x in range(3) for y in range(3))
        fixture = Fixture("bush", tuple(("a", i) for i in range(9)),
                          points, "v1", True)
        score = Score(1000, (Track("one", "kick", (Note(0),)),
                             Track("two", "kick", (Note(0),))))
        for width in (3, 4):
            prepared = PreparedScore(score, Season(
                "test", {"a": Controller(9, width)}, {"bush": fixture},
                {"one": "bush", "two": "bush"}))
            full = prepared.render_at(0)["a"]
            # The centre combines both attacks: red and green saturate before
            # the output cap is applied, while blue remains below saturation.
            centre = (0, 255, 255, 70) if width == 4 else (255, 255, 70)
            self.assertEqual(tuple(full[4 * width:5 * width]), centre)
            for brightness in (0, .01, .02, .1, .37, 1):
                with self.subTest(width=width, brightness=brightness):
                    dimmed = prepared.render_at(0, brightness)["a"]
                    self.assertLessEqual(max(dimmed), round(255 * brightness))
                    self.assertEqual(dimmed, bytes(round(v * brightness) for v in full))
                    if width == 4:
                        self.assertFalse(any(dimmed[::4]))

    def test_solo_instrument_has_same_fractional_output_as_score(self):
        points = tuple((x, y) for x in range(3) for y in range(3))
        fixture = Fixture("bush", tuple(("a", i) for i in range(9)),
                          points, "v1", True)
        for preset in PRESETS:
            notes = (Note(0),)
            score = Score(1000, (Track("solo", preset, notes),))
            for width in (3, 4):
                prepared = PreparedScore(score, Season(
                    "test", {"a": Controller(9, width)}, {"bush": fixture}, {"solo": "bush"}))
                for brightness in (.01, .02, .37, 1):
                    with self.subTest(preset=preset, width=width, brightness=brightness):
                        solo = render(points, preset, notes, 20, brightness=brightness)
                        self.assertEqual(prepared.render_at(20, brightness)["a"],
                                         pack_rgb(solo, width))

    def test_audition_chunk_matches_the_same_phrase_in_a_score(self):
        points = tuple((x, y) for x in range(3) for y in range(3))
        fixture = Fixture("bush", tuple(("a", i) for i in range(9)),
                          points, "v1", True)
        for preset in PRESETS:
            score = Score(audition_duration_ms(),
                          (Track("solo", preset, audition_notes(preset)),))
            prepared = PreparedScore(score, Season(
                "test", {"a": Controller(9, 3)}, {"bush": fixture}, {"solo": "bush"}))
            for brightness in (.02, .37):
                chunk = audition(points, preset, start_frame=0, count=15, brightness=brightness)
                for index, frame in enumerate(chunk["frames"]):
                    with self.subTest(preset=preset, brightness=brightness, frame=index):
                        self.assertEqual(prepared.render_frame(index, brightness=brightness)["a"],
                                         base64.b64decode(frame))

if __name__ == "__main__":
    unittest.main()
