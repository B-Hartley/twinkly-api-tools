"""Instrument contracts and musical gestures, without a Home Assistant import."""
from dataclasses import FrozenInstanceError
import base64
import json
from pathlib import Path
import sys
import types
import unittest

package = types.ModuleType("_instrument_library_tests")
package.__path__ = [str(Path(__file__).resolve().parents[1] /
                        "custom_components/twinkly_area_state")]
sys.modules[package.__name__] = package
from _instrument_library_tests.orchestra import Note, PRESETS, render, frame_time
from _instrument_library_tests.orchestra_instruments import INSTRUMENTS, instrument_manifest
from _instrument_library_tests.orchestra_preview import audition, audition_notes, audition_duration_ms
from _instrument_library_tests.symphony import draft_score


class InstrumentTests(unittest.TestCase):
    points = tuple((x, y) for x in range(21) for y in range(21))

    def test_catalog_preserves_renderer_contract_and_is_immutable(self):
        self.assertEqual(tuple(INSTRUMENTS), tuple(PRESETS))
        for key, instrument in INSTRUMENTS.items():
            self.assertEqual((instrument.light_color, instrument.light_decay), PRESETS[key])
        with self.assertRaises(TypeError):
            INSTRUMENTS["new"] = INSTRUMENTS["piano"]
        with self.assertRaises(FrozenInstanceError):
            INSTRUMENTS["piano"].pan = 0
        manifest = instrument_manifest()
        json.dumps(manifest)
        manifest["instruments"][0]["name"] = "changed"
        self.assertEqual(INSTRUMENTS["kick"].name, "Bass drum")

    def test_portable_midi_channels_and_visual_only_conductor(self):
        pitched = [i for i in INSTRUMENTS.values() if i.gm_program is not None]
        self.assertEqual(len({i.midi_channel for i in pitched}), len(pitched))
        self.assertNotIn(9, {i.midi_channel for i in pitched})
        for instrument in INSTRUMENTS.values():
            if instrument.percussion_note is not None:
                self.assertEqual(instrument.midi_channel, 9)
                self.assertTrue(35 <= instrument.percussion_note <= 81)
        self.assertIn("fallback", INSTRUMENTS["sleigh"].sound)
        self.assertIsNone(INSTRUMENTS["baton"].midi_channel)
        self.assertEqual(INSTRUMENTS["baton"].audio_gain, 0)

    def test_piano_octaves_move_across_the_fixture(self):
        centres = []
        for pitch in (36, 48, 60, 72, 84, 96):
            pixels = render(self.points, "piano", (Note(0, pitch=pitch),), 50)
            weights = [sum(pixels[i*3:i*3+3]) for i in range(len(self.points))]
            self.assertGreater(sum(weights), 0)
            centres.append(sum(p[0]*w for p, w in zip(self.points, weights))/sum(weights))
        self.assertEqual(centres, sorted(centres))
        self.assertTrue(all(b-a > 3 for a, b in zip(centres, centres[1:])))

    def test_catalog_covers_the_pitched_score(self):
        for track in draft_score().tracks:
            instrument = INSTRUMENTS[track.role]
            if instrument.gm_program is None:
                continue
            low, high = instrument.pitch_range
            self.assertTrue(all(low <= note.pitch <= high for note in track.notes), track.role)

    def test_key_gestures_work_on_narrow_and_linear_maps(self):
        layouts = [tuple((x/100, y) for x in range(21) for y in range(21)),
                   tuple((0, y) for y in range(21))]
        for points in layouts:
            for preset in ("piano", "pluck"):
                for pitch in (48, 60, 72, 84):
                    self.assertTrue(any(render(points, preset, (Note(0, pitch=pitch),), 50)))

    def test_pluck_has_an_attack_and_bowed_strings_sustain(self):
        note = (Note(0, pitch=60, duration_ms=1200),)
        first = max(render(self.points, "pluck", note, 0))
        later = max(render(self.points, "pluck", note, 400))
        self.assertGreater(first, later*4)
        bowed_attack = max(render(self.points, "strings", note, 0))
        bowed_sustain = max(render(self.points, "strings", note, 1000))
        self.assertGreater(bowed_sustain, bowed_attack*4)

    def test_reordered_wires_preserve_spatial_effects(self):
        notes = (Note(0, pitch=67, cue_id="same-cue"),)
        reversed_points = tuple(reversed(self.points))
        for preset in INSTRUMENTS:
            normal = render(self.points, preset, notes, 200, seed=42)
            reversed_frame = render(reversed_points, preset, notes, 200, seed=42)
            expected = b"".join(normal[i:i+3] for i in range(len(normal)-3, -1, -3))
            self.assertEqual(reversed_frame, expected, preset)

    def test_curated_phrases_match_preview_at_any_tempo(self):
        for bpm in (40, 120, 200):
            for preset in INSTRUMENTS:
                notes = audition_notes(preset, bpm)
                self.assertTrue(notes)
                self.assertLess(max(n.at_ms+n.duration_ms for n in notes), audition_duration_ms(bpm))
                preview = audition(self.points, preset, bpm=bpm, start_frame=3, count=1)
                self.assertEqual(base64.b64decode(preview["frames"][0]),
                                 render(self.points, preset, notes, frame_time(3), brightness=.5))
                self.assertEqual(preview["instrument"]["id"], preset)
        self.assertNotEqual(audition_notes("strings"), audition_notes("pluck"))

    def test_invalid_audition_parameters_fail_before_rendering(self):
        for bpm in (True, 0, 39, 201, 120.0):
            with self.assertRaises(ValueError):
                audition_notes("piano", bpm)
        with self.assertRaises(ValueError):
            audition_notes("not-an-instrument")


if __name__ == "__main__":
    unittest.main()
