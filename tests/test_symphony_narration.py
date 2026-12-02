"""Narration timing contracts for the four-minute orchestral production."""
import json
from pathlib import Path
import re
import unittest


MANIFEST = Path(__file__).resolve().parents[1] / "tools" / "symphony_narration.json"


class SymphonyNarrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        cls.cues = cls.manifest["cues"]
        cls.by_id = {cue["id"]: cue for cue in cls.cues}

    def test_manifest_is_bounded_and_windows_never_overlap(self):
        self.assertEqual(self.manifest["schema_version"], 1)
        self.assertEqual(self.manifest["duration_ms"], 240000)
        self.assertTrue(self.manifest["voice_style"])
        self.assertEqual(len(self.cues), len(self.by_id))
        self.assertGreaterEqual(len(self.cues), 20)
        self.assertLessEqual(len(self.cues), 26)
        previous_end = 0
        for cue in self.cues:
            with self.subTest(cue=cue["id"]):
                self.assertRegex(cue["id"], r"^[a-z][a-z0-9_]*$")
                self.assertIs(type(cue["start_ms"]), int)
                self.assertIs(type(cue["end_ms"]), int)
                self.assertLess(cue["start_ms"], cue["end_ms"])
                self.assertGreaterEqual(cue["start_ms"], previous_end)
                self.assertLessEqual(cue["end_ms"], 240000)
                self.assertTrue(cue["text"].strip())
                self.assertTrue(cue["direction"].strip())
                self.assertIn(cue["kind"], ("speech", "countdown"))
                previous_end = cue["end_ms"]

    def test_voice_never_enters_blackout_or_orchestral_finale(self):
        self.assertEqual(self.manifest["blackouts"], [[106000, 112000]])
        protected = [(106000, 112000), (190000, 222000)]
        for cue in self.cues:
            for start, end in protected:
                self.assertFalse(cue["start_ms"] < end and cue["end_ms"] > start,
                                 (cue["id"], start, end))
        self.assertLess(self.by_id["stop"]["end_ms"], 106000)
        self.assertLess(self.by_id["final_guest"]["end_ms"], 237000)

    def test_countdown_has_five_exact_onsets_and_short_single_words(self):
        countdown = [cue for cue in self.cues if cue["kind"] == "countdown"]
        self.assertEqual(len(countdown), 5)
        for cue, number, word, at in zip(
                countdown, (5, 4, 3, 2, 1), ("Five", "Four", "Three", "Two", "One"),
                (185000, 186000, 187000, 188000, 189000)):
            self.assertEqual(cue["id"], f"countdown_{number}")
            self.assertEqual(cue["start_ms"], at)
            self.assertEqual(cue["text"], word + "!")
            self.assertLess(cue["end_ms"]-cue["start_ms"], 850)

    def test_instrument_names_finish_before_first_musical_entrances(self):
        for role, at in (("drums", 10000), ("strings", 30000),
                         ("brass", 46000), ("piano", 54000)):
            cue = self.by_id[role]
            self.assertLessEqual(cue["end_ms"], at)
            self.assertGreaterEqual(cue["start_ms"], at-1500)

    def test_script_preserves_existing_welcome_and_comic_resolution(self):
        self.assertEqual(self.by_id["welcome"]["text"],
                         "Good evening, everyone. Welcome to our Christmas orchestra. "
                         "Instruments... are you ready?")
        self.assertEqual(self.by_id["welcome"]["start_ms"], 500)
        self.assertEqual(self.by_id["welcome"]["end_ms"], 8000)
        self.assertEqual(self.by_id["final_guest"]["text"],
                         "Yes, all right. You can join the orchestra.")
        count = sum(len(re.findall(r"\b[\w]+(?:['’][\w]+)*\b", cue["text"]))
                    for cue in self.cues)
        self.assertLessEqual(count, 200)
        # This is an invitation to hear the music, not continuous commentary.
        self.assertLess(sum(cue["end_ms"]-cue["start_ms"] for cue in self.cues), 60000)


if __name__ == "__main__":
    unittest.main()
