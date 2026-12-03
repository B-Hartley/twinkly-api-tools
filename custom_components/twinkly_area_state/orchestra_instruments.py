"""Versioned, reusable sound and light identities for the Christmas orchestra.

MIDI channel and program numbers are zero based. A percussion note is the
General MIDI drum-map note, rather than the pitched note in the visual score.
The conductor has no musical channel: its beat gestures are visual cues.
"""
from dataclasses import asdict, dataclass
from types import MappingProxyType

LIBRARY_VERSION = "1.0.0"


@dataclass(frozen=True)
class PhraseNote:
    """One audition event; beat and beats are quarter-note units."""

    beat: float
    velocity: float
    pitch: int
    beats: float = 0.0


@dataclass(frozen=True)
class Instrument:
    id: str
    name: str
    family: str
    midi_channel: int | None
    gm_program: int | None
    percussion_note: int | None
    # Target DAW mix gain. Percussion shares one GM channel, so its separate
    # reference gains require separate DAW outputs; the portable MIDI uses
    # one common percussion channel level instead.
    audio_gain: float
    pan: int
    light_color: tuple[int, int, int]
    light_decay: float
    pitch_range: tuple[int, int]
    visual: str
    sound: str
    default_duration_ms: int
    phrase: tuple[PhraseNote, ...]


def _phrase(rows):
    return tuple(PhraseNote(*row) for row in rows)


_INSTRUMENTS = (
    Instrument(
        "kick", "Bass drum", "percussion", 9, None, 36, 0.82, 64,
        (255, 145, 35), 0.55, (36, 36),
        "A warm amber impact expands from the centre into a broad ring.",
        "Deep concert-style pulse; portable GM bass drum.", 130,
        _phrase(((0, .9, 36), (2, .72, 36), (3.5, .48, 36),
                 (4, 1, 36), (6, .78, 36), (7, .55, 36))),
    ),
    Instrument(
        "snare", "Snare drum", "percussion", 9, None, 38, 0.62, 64,
        (255, 225, 185), 0.28, (38, 39),
        "Short ivory strikes alternate across two sides of the performer.",
        "Dry snare with a short rattle; alternating accents and a roll.", 90,
        _phrase(((1, .8, 38), (3, .8, 39), (4.5, .4, 38),
                 (5, .55, 39), (5.5, .6, 38), (6, .7, 39),
                 (6.5, .75, 38), (7, .85, 39), (7.5, 1, 38))),
    ),
    Instrument(
        "tom_high", "High tom", "percussion", 9, None, 50, 0.67, 64,
        (65, 150, 255), 0.4, (50, 50),
        "A tight blue ring bursts from above and left of centre.",
        "Bright high tom for quick answering fills.", 160,
        _phrase(((0, .8, 50), (1, .5, 50), (2.5, .7, 50),
                 (3, .9, 50), (4, .5, 50), (5, .65, 50),
                 (6, .8, 50), (7, 1, 50))),
    ),
    Instrument(
        "tom_low", "Low tom", "percussion", 9, None, 45, 0.74, 64,
        (165, 65, 255), 0.65, (45, 45),
        "A broader violet ring answers from below and right of centre.",
        "Round low tom for a resonant reply to the high tom.", 220,
        _phrase(((0, .85, 45), (1.5, .55, 45), (3, .8, 45),
                 (4, .6, 45), (5.5, .72, 45), (7, 1, 45))),
    ),
    Instrument(
        "cymbal", "Cymbal", "percussion", 9, None, 49, 0.49, 64,
        (255, 200, 65), 1.4, (49, 49),
        "A gold burst dissolves into a wide, deterministic glittering wash.",
        "Crash cymbal for transitions and the switch-on downbeat.", 350,
        _phrase(((0, .55, 49), (4, .8, 49), (6, 1, 49))),
    ),
    Instrument(
        "sleigh", "Sleigh bells", "percussion", 9, None, 54, 0.35, 64,
        (190, 220, 255), 0.65, (54, 54),
        "Small ice-blue sparks scatter across the performer on each shake.",
        "Portable GM1 tambourine fallback for sleigh bells; replace with a sleigh sample in a DAW.", 100,
        _phrase(tuple((i / 2, .8 if i % 4 == 0 else .45, 54)
                      for i in range(16))),
    ),
    Instrument(
        "strings", "Bowed strings", "strings", 0, 48, None, 0.56, 40,
        (125, 190, 255), 1.5, (36, 96),
        "A broad silver-blue ribbon bows smoothly across the performer and sustains with the note.",
        "Warm sustained string ensemble with legato melody and chord pads.", 900,
        _phrase(((0, .62, 60, 1.8), (2, .72, 64, 1.8),
                 (4, .82, 67, 1.8), (6, .68, 72, 1.8))),
    ),
    Instrument(
        "pluck", "Pizzicato strings", "strings", 1, 45, None, 0.58, 30,
        (160, 205, 255), 0.5, (48, 84),
        "A narrow upright string snaps into light at the note's pitch position, then fades rapidly.",
        "Short plucked string arpeggios, with no bowing swell.", 160,
        _phrase(tuple((i / 2, .8 if i % 4 == 0 else .58, pitch, .22)
                      for i, pitch in enumerate((60, 64, 67, 72, 67, 64, 60, 55,
                                                 60, 65, 69, 72, 74, 71, 67, 60)))),
    ),
    Instrument(
        "brass", "Brass section", "brass", 2, 61, None, 0.48, 87,
        (255, 180, 40), 1.0, (43, 79),
        "A confident amber fan opens upwards from a narrow attack into a broad sustained chord.",
        "Brass-section fanfares and warm harmonic responses.", 600,
        _phrase(tuple((beat, velocity, pitch, 1.35)
                      for beat, velocity, chord in
                      ((0, .65, (48, 52, 55)), (2, .72, (53, 57, 60)),
                       (4, .8, (55, 59, 62)), (6, .88, (60, 64, 67)))
                      for pitch in chord)),
    ),
    Instrument(
        "piano", "Piano", "keyboard", 3, 0, None, 0.8, 64,
        (255, 210, 140), 0.8, (36, 96),
        "Warm key-like columns run from low notes on the left to high notes on the right; octaves occupy different positions.",
        "Acoustic grand piano: the quiet solo that brings the orchestra together.", 300,
        _phrase(((0, .7, 48, .6), (0, .65, 60, .6), (1, .58, 64, .55),
                 (2, .65, 67, .7), (3, .7, 72, .7), (4, .62, 53, .65),
                 (4, .68, 69, .7), (5, .56, 65, .55),
                 (6, .65, 62, .7), (7, .75, 60, .85))),
    ),
    Instrument(
        "chime", "Christmas chimes", "bells", 4, 14, None, 0.43, 78,
        (255, 245, 200), 1.5, (60, 96),
        "A small warm-white bell strike blooms into a soft halo.",
        "Tubular bells marking the magical arrivals and the final cadence.", 250,
        _phrase(((0, .6, 72, .25), (2.5, .7, 76, .25),
                 (4, .78, 79, .25), (6, .9, 84, .3))),
    ),
    Instrument(
        "baton", "Conductor's baton", "conductor", None, None, None, 0.0, 64,
        (255, 195, 45), 0.5, (60, 60),
        "A gold stroke drops through the performer to mark each cue and countdown beat.",
        "Visual-only gesture; exported as MIDI cue markers, without an instrument sound.", 0,
        _phrase(tuple((i, .9 if i % 4 == 0 else .6, 60) for i in range(8))),
    ),
)

INSTRUMENTS = MappingProxyType({instrument.id: instrument
                                for instrument in _INSTRUMENTS})


def instrument_manifest():
    """Return a fresh JSON-ready description; edits cannot mutate the library."""
    return {
        "schema_version": 1,
        "library_version": LIBRARY_VERSION,
        "midi_numbering": "zero-based channels and programs; drum notes are MIDI pitches",
        "audio_gain_semantics": "Melodic channel mixing target; percussion values are suggested DAW gains because all GM drums share one channel volume.",
        "pitch_semantics": "Pitched notes retain their MIDI pitch; percussion score pitches may encode visual gestures and are remapped to percussion_note for sound.",
        "audition_beats": 8,
        "instruments": [asdict(instrument) for instrument in _INSTRUMENTS],
    }
