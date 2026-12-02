"""Composition contracts, independent of MIDI encoding and Home Assistant."""
import collections
import importlib
from pathlib import Path
import sys
import types
import unittest


PACKAGE = "_symphony_composition_tests"
if PACKAGE not in sys.modules:
    package = types.ModuleType(PACKAGE)
    package.__path__ = [str(Path(__file__).resolve().parents[1] /
                            "custom_components" / "twinkly_area_state")]
    sys.modules[PACKAGE] = package
symphony = importlib.import_module(PACKAGE + ".symphony")


class SymphonyCompositionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.score = symphony.symphony_score()
        cls.tracks = {track.role: track for track in cls.score.tracks}

    def test_reproducible_and_compatible_with_existing_preview(self):
        self.assertEqual(self.score, symphony.symphony_score())
        self.assertEqual(self.score, symphony.draft_score())
        self.assertEqual(self.score.duration_ms, 240000)
        self.assertEqual(symphony.TEMPO_BPM, 120)
        self.assertEqual(set(self.tracks), {
            "kick", "snare", "tom_high", "tom_low", "cymbal", "sleigh",
            "strings", "pluck", "brass", "piano", "chime", "baton"})
        self.assertEqual({t.role for t in self.score.tracks if not t.required},
                         {"sleigh", "pluck", "baton"})

    def test_notes_have_identity_and_do_not_conflict_with_the_same_attack(self):
        ids = set()
        for track in self.score.tracks:
            attacks = set()
            self.assertTrue(track.notes, track.role)
            self.assertEqual(list(track.notes),
                             sorted(track.notes, key=lambda n: (n.at_ms, n.pitch)))
            for note in track.notes:
                self.assertGreater(note.duration_ms, 0)
                self.assertGreater(note.velocity, 0)
                self.assertLessEqual(note.velocity, 1)
                self.assertGreaterEqual(note.at_ms, 0)
                self.assertLessEqual(note.at_ms+note.duration_ms, 240000)
                self.assertNotIn((note.at_ms, note.pitch), attacks,
                                 (track.role, note.at_ms, note.pitch))
                attacks.add((note.at_ms, note.pitch))
                self.assertNotIn(note.cue_id, ids)
                ids.add(note.cue_id)

    def test_conductors_silence_has_no_notes_or_sustained_attacks(self):
        self.assertEqual(self.score.blackouts, ((106000, 112000),))
        for track in self.score.tracks:
            for note in track.notes:
                self.assertFalse(note.at_ms < 112000 and
                                 note.at_ms+note.duration_ms > 106000,
                                 (track.role, note))
        first_after_silence = min(n.at_ms for t in self.score.tracks
                                 for n in t.notes if n.at_ms >= 112000)
        self.assertEqual(first_after_silence, 112000)
        self.assertEqual({t.role for t in self.score.tracks if any(
            112000 <= n.at_ms < 142000 for n in t.notes)}, {"piano"})

    def test_introductory_solos_keep_each_percussion_personality(self):
        for role, start, end in (("kick", 10000, 13000),
                                 ("snare", 13000, 16000),
                                 ("tom_high", 16000, 19000),
                                 ("tom_low", 19000, 22000),
                                 ("cymbal", 22000, 25000),
                                 ("sleigh", 25000, 28000)):
            active = {t.role for t in self.score.tracks
                      if any(start <= n.at_ms < end for n in t.notes)}
            self.assertEqual(active, {role})

    def test_countdown_and_finale_share_exact_music_anchors(self):
        self.assertEqual(self.score.countdown,
                         ((185000, 5), (186000, 4), (187000, 3),
                          (188000, 2), (189000, 1)))
        for at, _ in self.score.countdown:
            for role in ("baton", "kick", "brass", "chime"):
                self.assertTrue(any(n.at_ms == at for n in self.tracks[role].notes),
                                (role, at))
        for role in ("strings", "piano", "brass", "cymbal", "kick", "chime"):
            self.assertTrue(any(n.at_ms == 190000 for n in self.tracks[role].notes), role)

    def test_arrangement_has_harmony_register_and_dynamic_development(self):
        for role in ("strings", "piano", "brass"):
            notes = self.tracks[role].notes
            onsets = collections.Counter(n.at_ms for n in notes)
            self.assertGreaterEqual(max(onsets.values()), 3, role)
            self.assertGreaterEqual(max(n.pitch for n in notes)-min(n.pitch for n in notes), 24)
            self.assertGreater(max(n.velocity for n in notes)-min(n.velocity for n in notes), .2)
        quiet = [n.velocity for n in self.tracks["piano"].notes if 112000 <= n.at_ms < 142000]
        finale = [n.velocity for n in self.tracks["piano"].notes if 190000 <= n.at_ms < 222000]
        self.assertGreater(sum(finale)/len(finale), sum(quiet)/len(quiet))

    def test_final_cadence_resolves_to_c_major_with_release_room(self):
        for role in ("strings", "piano", "brass"):
            cadence = [n for n in self.tracks[role].notes if n.at_ms == 237000]
            self.assertEqual({n.pitch % 12 for n in cadence}, {0, 4, 7}, role)
            self.assertLessEqual(max(n.at_ms+n.duration_ms for n in cadence), 238800)


if __name__ == "__main__":
    unittest.main()
