"""Verify emitted MIDI with an independent parser, not the exporter's helpers.

Test dependency: mido==1.3.3. No Home Assistant is imported.
"""
import importlib.util
import io
from pathlib import Path
import sys
import types
import unittest

import mido

ROOT = Path(__file__).resolve().parents[1]
package = types.ModuleType("_midi_test_package")
package.__path__ = [str(ROOT / "custom_components/twinkly_area_state")]
sys.modules[package.__name__] = package
from _midi_test_package.orchestra import Note
from _midi_test_package.orchestra_score import Score, Track
from _midi_test_package.orchestra_instruments import INSTRUMENTS
from _midi_test_package.orchestra_midi import export_midi
from _midi_test_package.symphony import ACTS, COUNTDOWN, draft_score


def read(score=None, **kwargs):
    return mido.MidiFile(file=io.BytesIO(export_midi(score, **kwargs)))


def absolute(track):
    time = 0
    for message in track:
        time += message.time
        yield time, message


def notes(track):
    active, result = {}, []
    for at, message in absolute(track):
        if message.type == "note_on" and message.velocity:
            key = message.channel, message.note
            if key in active:
                raise AssertionError("Overlapping retrigger without note-off")
            active[key] = at, message.velocity
        elif message.type == "note_off" or (message.type == "note_on" and not message.velocity):
            key = message.channel, message.note
            start, velocity = active.pop(key)
            result.append((start, at, message.channel, message.note, velocity))
    if active:
        raise AssertionError("Stuck notes at end of track")
    return result


class MidiTests(unittest.TestCase):
    def test_format_time_and_independent_parts(self):
        result = read()
        self.assertEqual((result.type, result.ticks_per_beat, len(result.tracks)), (1, 500, 13))
        self.assertAlmostEqual(result.length, 240, places=8)
        self.assertEqual({track.name for track in result.tracks[1:]}, set(INSTRUMENTS))
        for track in result.tracks:
            self.assertEqual(sum(message.time for message in track), 240000)
            self.assertEqual(track[-1].type, "end_of_track")
        self.assertEqual(read().tracks, result.tracks)
        self.assertEqual(export_midi(), export_midi())

    def test_scene_and_countdown_markers_are_exact(self):
        markers = {(at, message.text) for at, message in absolute(read().tracks[0])
                   if message.type == "marker"}
        for at, label in ACTS:
            self.assertIn((at, label), markers)
        for at, digit in COUNTDOWN:
            self.assertIn((at, f"Countdown {digit}"), markers)
        self.assertIn((106000, "Blackout / silence"), markers)
        self.assertIn((112000, "Blackout ends"), markers)

    def test_note_onsets_dynamics_and_channels_match_source(self):
        score = draft_score()
        result = read(score)
        for source, emitted in zip(score.tracks, result.tracks[1:]):
            instrument = INSTRUMENTS[source.role]
            events = notes(emitted)
            if source.role == "baton":
                self.assertEqual(events, [])
                self.assertTrue(any(message.type == "marker" for message in emitted))
                continue
            expected = {
                (note.at_ms, instrument.percussion_note if instrument.percussion_note is not None else note.pitch,
                 max(1, round(note.velocity * 127)))
                for note in source.notes if note.velocity > 0
            }
            actual = {(at, pitch, velocity) for at, _, _, pitch, velocity in events}
            self.assertEqual(actual, expected, source.role)
            self.assertTrue(all(channel == instrument.midi_channel for _, _, channel, _, _ in events))
            if instrument.percussion_note is not None:
                self.assertTrue(all(35 <= pitch <= 81 for _, _, _, pitch, _ in events))
            else:
                programs = [message.program for message in emitted if message.type == "program_change"]
                self.assertEqual(programs, [instrument.gm_program])

    def test_no_hanging_notes_or_gates_in_blackout(self):
        for track in read().tracks[1:]:
            for at, end, _, _, _ in notes(track):
                self.assertLess(at, end)
                self.assertLessEqual(end, 240000)
                self.assertFalse(at < 112000 and end > 106000)

    def test_blackout_cuts_gate_and_drops_notes_inside(self):
        score = Score(3000, (Track("piano", "piano", (
            Note(100, .5, 60, 1800), Note(1100, .6, 64, 200),
            Note(2000, .7, 67, 500))),), ((1000, 2000),))
        events = sorted(notes(read(score).tracks[1]))
        self.assertEqual(events, [(100, 1000, 3, 60, 64), (2000, 2500, 3, 67, 89)])
        controls = {(at, msg.control) for at, msg in absolute(read(score).tracks[0])
                    if msg.type == "control_change"}
        self.assertIn((1000, 120), controls)
        self.assertIn((1000, 123), controls)

    def test_duplicate_and_retrigger_are_unambiguous(self):
        score = Score(2000, (Track("piano", "piano", (
            Note(100, .3, 60, 600), Note(100, .8, 60, 900),
            Note(500, .5, 60, 700), Note(1500, 0, 60, 100))),))
        result = read(score).tracks[1]
        self.assertEqual(sorted(notes(result)),
                         [(100, 500, 3, 60, 102), (500, 1200, 3, 60, 64)])
        self.assertEqual([message.type for at, message in absolute(result) if at == 500],
                         ["note_off", "note_on"])

    def test_parts_keep_absolute_time_and_no_other_notes(self):
        result = read(roles=("piano",))
        self.assertEqual(len(result.tracks), 2)
        self.assertEqual(result.tracks[1].name, "piano")
        self.assertAlmostEqual(result.length, 240)
        full_piano = next(track for track in read().tracks if track.name == "piano")
        self.assertEqual(notes(result.tracks[1]), notes(full_piano))

    def test_unknown_or_duplicated_roles_fail_explicitly(self):
        with self.assertRaisesRegex(ValueError, "No MIDI instrument"):
            read(Score(1000, (Track("unknown", "kick", (Note(0),)),)))
        with self.assertRaisesRegex(ValueError, "one track"):
            read(Score(1000, (Track("piano", "piano", (Note(0),)),
                              Track("piano", "piano", (Note(100),)))))
        with self.assertRaisesRegex(ValueError, "absent"):
            read(roles=("unknown",))


if __name__ == "__main__":
    unittest.main()
