"""Deterministic Standard MIDI File export of the shared light/music score.

No Home Assistant, MIDI-port or synthesizer dependencies. Run the offline builder
with: python tools/build_symphony.py OUTPUT_DIRECTORY
One tick is one millisecond: 500 PPQN at 500,000 microseconds/quarter (120 BPM).
"""
from dataclasses import dataclass
import math
import struct

from .orchestra_instruments import INSTRUMENTS
from .symphony import ACTS, DURATION, draft_score

DIVISION = 500
TEMPO = 500000
TITLE = "The Great Christmas Symphony"
# Compatibility names for callers of the first sketch exporter.
PROGRAMS = {key: value.gm_program for key, value in INSTRUMENTS.items()
            if value.gm_program is not None}
DRUMS = {key: value.percussion_note for key, value in INSTRUMENTS.items()
         if value.percussion_note is not None}


@dataclass(frozen=True)
class MidiNote:
    """A sounding, gated note after blackout and repeated-pitch resolution."""

    at_ms: int
    end_ms: int
    pitch: int
    velocity: int
    cue_ids: tuple


def sounding_notes(track, score):
    """Return the MIDI interpretation of a score track, in time/pitch order.

    Coincident duplicates become one note with the strongest velocity and longest
    gate. Repeated pitches end before retriggering. Neither a gate nor its note-on
    can enter a blackout. The unmodified source notes remain in the cue manifest.
    """
    if track.role not in INSTRUMENTS:
        raise ValueError("No MIDI instrument for role: " + track.role)
    instrument = INSTRUMENTS[track.role]
    if instrument.midi_channel is None:
        return ()
    grouped = {}
    for note in track.notes:
        if note.velocity <= 0 or any(a <= note.at_ms < b for a, b in score.blackouts):
            continue
        pitch = instrument.percussion_note if instrument.percussion_note is not None else note.pitch
        end = min(score.duration_ms, note.at_ms + (note.duration_ms or instrument.default_duration_ms))
        end = min((a for a, _ in score.blackouts if note.at_ms < a < end), default=end)
        if end <= note.at_ms:
            continue
        velocity = max(1, min(127, round(note.velocity * 127)))
        key = pitch, note.at_ms
        previous = grouped.get(key)
        if previous is None:
            grouped[key] = [end, velocity, [note.cue_id]]
        else:
            previous[0] = max(previous[0], end)
            previous[1] = max(previous[1], velocity)
            previous[2].append(note.cue_id)
    by_pitch = {}
    for (pitch, at), (end, velocity, cues) in grouped.items():
        by_pitch.setdefault(pitch, []).append(MidiNote(at, end, pitch, velocity, tuple(cues)))
    result = []
    for sequence in by_pitch.values():
        sequence.sort(key=lambda note: note.at_ms)
        for index, note in enumerate(sequence):
            end = note.end_ms
            if index + 1 < len(sequence):
                end = min(end, sequence[index + 1].at_ms)
            result.append(MidiNote(note.at_ms, end, note.pitch, note.velocity, note.cue_ids))
    return tuple(sorted(result, key=lambda note: (note.at_ms, note.pitch)))


def _vlq(value):
    if type(value) is not int or not 0 <= value <= 0x0fffffff:
        raise ValueError("Invalid MIDI delta")
    result = [value & 127]
    value >>= 7
    while value:
        result.insert(0, (value & 127) | 128)
        value >>= 7
    return bytes(result)


def _meta(kind, data):
    return bytes((255, kind)) + _vlq(len(data)) + data


def _text(kind, value):
    return _meta(kind, value.encode("utf-8"))


def _track(events, duration):
    out = bytearray()
    previous = 0
    for at, priority, data in sorted(events, key=lambda event: (event[0], event[1])):
        if type(at) is not int or not previous <= at <= duration:
            raise ValueError("MIDI event outside score")
        out.extend(_vlq(at - previous))
        out.extend(data)
        previous = at
    out.extend(_vlq(duration - previous))
    out.extend(b"\xff\x2f\x00")
    return b"MTrk" + struct.pack(">I", len(out)) + out


def export_midi(score=None, *, roles=None, title=TITLE, scene_markers=None):
    """Export format 1 MIDI: conductor, separate instrument and visual-cue tracks.

    Channels are zero-based internally. All percussion tracks share channel 9
    (human channel 10); their controller settings therefore live in the conductor
    track. Baton gestures are metadata, never unwanted glockenspiel notes.
    Selecting roles permits isolated MIDI parts without moving their time origin.
    """
    score = draft_score() if score is None else score
    duration = score.duration_ms
    if duration > 0x0fffffff:
        raise ValueError("Score is too long for the supported MIDI clock")
    all_roles = [track.role for track in score.tracks]
    if len(all_roles) != len(set(all_roles)):
        raise ValueError("MIDI score requires one track per role")
    unknown = set(all_roles) - INSTRUMENTS.keys()
    if unknown:
        raise ValueError("No MIDI instrument for role: " + ", ".join(sorted(unknown)))
    selected = set(all_roles if roles is None else roles)
    if selected - set(all_roles):
        raise ValueError("Selected MIDI role is absent from score")
    tracks = [track for track in score.tracks if track.role in selected]
    if not tracks:
        raise ValueError("Select at least one MIDI track")
    markers = ACTS if scene_markers is None and duration == DURATION else (scene_markers or ())
    events = [
        (0, -5, _text(3, title)),
        (0, -4, b"\xf0\x05\x7e\x7f\x09\x01\xf7"),  # General MIDI System On
        (0, -3, _meta(81, TEMPO.to_bytes(3, "big"))),
        (0, -2, _meta(88, b"\x04\x02\x18\x08")),
        (0, -1, _meta(89, b"\x00\x00")),  # C major
        (0, 0, _text(1, "Original score; shared millisecond light/music cues; 120 BPM")),
    ]
    for at, label in markers:
        if 0 <= at < duration:
            events.append((at, 0, _text(6, label)))
    for at, digit in score.countdown:
        events.append((at, 0, _text(6, "Countdown " + str(digit))))
    for at, end in score.blackouts:
        events.extend(((at, 0, _text(6, "Blackout / silence")),
                       (end, 0, _text(6, "Blackout ends"))))
    channels = sorted({INSTRUMENTS[track.role].midi_channel for track in tracks
                       if INSTRUMENTS[track.role].midi_channel is not None})
    if 9 in channels:
        events.extend((0, 1, bytes((0xb9, control, value)))
                      for control, value in ((7, 78), (10, 64), (11, 127), (64, 0)))
    # All Sound Off also cuts long release tails on compliant synthesizers.
    # The audio renderer additionally mutes the exact blackout sample interval.
    for at in [a for a, _ in score.blackouts] + [duration]:
        for channel in channels:
            events.extend((at, -1, bytes((0xb0 | channel, control, 0))) for control in (64, 123, 120))
    rendered = [_track(events, duration)]
    for track in tracks:
        instrument = INSTRUMENTS[track.role]
        events = [(0, 0, _text(3, track.role)), (0, 0, _text(4, instrument.name))]
        channel = instrument.midi_channel
        if channel is None:
            events.append((0, 0, _text(1, "Visual-only conductor: no sounding MIDI notes")))
            for note in track.notes:
                if note.velocity > 0 and not any(a <= note.at_ms < b for a, b in score.blackouts):
                    events.append((note.at_ms, 3, _text(6, note.cue_id or "Baton")))
        else:
            if instrument.gm_program is not None:
                events.append((0, 0, bytes((0xc0 | channel, instrument.gm_program))))
                # Treat the catalog gain as an amplitude mixing target. A
                # square-root controller curve avoids attenuating quiet
                # orchestral samples twice in common GM synthesizers.
                volume = max(1, min(127, round(127 * math.sqrt(instrument.audio_gain))))
                events.extend((0, 1, bytes((0xb0 | channel, control, value)))
                              for control, value in ((7, volume), (10, instrument.pan), (11, 127), (64, 0)))
            for note in sounding_notes(track, score):
                # At one tick, release old notes before retriggering their pitches.
                events.append((note.end_ms, 2, bytes((0x80 | channel, note.pitch, 0))))
                events.append((note.at_ms, 3, bytes((0x90 | channel, note.pitch, note.velocity))))
        rendered.append(_track(events, duration))
    return b"MThd" + struct.pack(">IHHH", 6, 1, len(rendered), DIVISION) + b"".join(rendered)

