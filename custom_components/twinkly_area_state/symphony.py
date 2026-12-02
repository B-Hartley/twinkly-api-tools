"""Original four-minute Christmas Symphony: one score for music and light.

All offsets and note lengths are milliseconds on a fixed 120 BPM grid. This is
an arranged production draft, with space for a conductor's spoken performance;
it contains no recorded narration. The baton part is a visual/cue part and is
muted in the listening mix. draft_score remains the preview API.
"""
from .orchestra import Note, PRESETS
from .orchestra_score import Score, Track

DURATION = 240000
SCORE_VERSION = "christmas-symphony/1.0.0"
TEMPO_BPM = 120
ACTS = ((0, "Welcome"), (10000, "Percussion"), (30000, "Strings"),
        (46000, "Brass and piano"), (62000, "Uninvited solo"),
        (74000, "Chaos"), (106000, "Silence"), (112000, "Quiet piano"),
        (142000, "Ensemble"), (166000, "Audience"), (180000, "Countdown"),
        (190000, "Finale"), (222000, "Bows"), (232000, "Farewell"))
COUNTDOWN = tuple((185000+i*1000, 5-i) for i in range(5))
BLACKOUTS = ((106000, 112000),)

# Original motif, expanded into an eight-bar question and answer below.
MELODY = (60, 64, 67, 69, 67, 64, 62, 65, 69, 67, 65, 62, 60, 64, 67, 72)
# Pitch names are not device identities. C4 is MIDI 60; voicings are concert pitch.
CHORDS = {
    "C": (48, 55, 60, 64, 67),
    "Am": (45, 52, 57, 60, 64),
    "F": (41, 48, 53, 57, 60),
    "G": (43, 50, 55, 59, 62),
    "Dm": (38, 45, 50, 53, 57),
    "G7": (43, 50, 53, 59, 62),
}
HARMONY = ("C", "Am", "F", "G", "C", "Am", "Dm", "G7")
# (offset, pitch, sounding length) within a two-second, four-beat bar.
# Short articulation gaps leave the phrases audible even with simple GM sounds.
THEME = (
    ((0, 72, 440), (500, 76, 210), (750, 79, 670), (1500, 81, 410)),
    ((0, 79, 690), (750, 76, 210), (1000, 72, 440), (1500, 76, 410)),
    ((0, 77, 690), (750, 81, 210), (1000, 79, 440), (1500, 77, 410)),
    ((0, 74, 690), (750, 71, 210), (1000, 67, 440), (1500, 74, 410)),
    ((0, 76, 440), (500, 79, 210), (750, 84, 670), (1500, 81, 410)),
    ((0, 79, 440), (500, 76, 440), (1000, 72, 440), (1500, 69, 410)),
    ((0, 74, 440), (500, 77, 210), (750, 81, 670), (1500, 77, 410)),
    ((0, 74, 440), (500, 71, 440), (1000, 67, 440), (1500, 71, 410)),
)


def symphony_score():
    """Build the deterministic, orchestral arrangement without any I/O.

    No note starts or sustains across the six-second silence. Production audio
    also gates instrument release/reverb there; note-off alone cannot silence
    a synthesizer's effects. A final C-major chord resolves at exactly 237s.
    """
    notes = {key: [] for key in PRESETS}

    def add(role, at, pitch=60, duration=120, velocity=0.65):
        if at < 0 or at + duration > DURATION:
            raise ValueError("Composition note outside the show")
        if any(at < end and at + duration > start for start, end in BLACKOUTS):
            raise ValueError("Composition note crosses the silence")
        notes[role].append(Note(at, velocity, pitch, duration,
                                f"symphony-v1:{role}:{len(notes[role])}"))

    def chord(role, at, pitches, duration, velocity):
        for i, pitch in enumerate(pitches):
            # Deterministic voice balance instead of identical chord attacks.
            add(role, at, pitch, duration, velocity * (0.90 if i == 1 else 1.0))

    def melody(role, at, bar, velocity, transpose=0, scale=1):
        for i, (offset, pitch, length) in enumerate(THEME[bar % 8]):
            add(role, at + offset*scale, pitch+transpose, length*scale,
                velocity * (1.0 if i == 0 else 0.90 if i == 3 else 0.96))

    def piano_arpeggio(at, harmony, velocity, busy=False):
        voicing = CHORDS[harmony]
        add("piano", at, voicing[0], 650, velocity * 0.80)
        offsets = (250, 750, 1250, 1750) if busy else (500, 1500)
        for i, offset in enumerate(offsets):
            add("piano", at+offset, voicing[2+i % 3], 230 if busy else 390,
                velocity * (0.78 if i % 2 else 0.90))

    def groove(at, velocity, sleigh=True, fill=False):
        for offset, level in ((0, 1.0), (1000, 0.86)):
            add("kick", at+offset, 36, 90, velocity*level)
        for i, offset in enumerate((500, 1500)):
            add("snare", at+offset, 38+i, 90, velocity*0.79)
        if sleigh:
            for i, offset in enumerate(range(0, 2000, 250)):
                add("sleigh", at+offset, 83, 70, velocity*(0.38 if i % 2 else 0.52))
        if fill:
            for i, offset in enumerate((1250, 1500, 1750)):
                add("tom_high" if i < 2 else "tom_low", at+offset,
                    50 if i < 2 else 45, 100, velocity*(0.70+i*0.08))

    # 00:00–00:10. Room for the conductor's greeting; a tiny baton tap answers.
    for i, at in enumerate((5000, 5500, 6000)):
        add("baton", at, 76, 60, 0.28+i*0.10)
    add("chime", 8500, 84, 160, 0.28)

    # 00:10–00:30. Each percussion personality gets a recognisable little solo.
    introductions = (
        ("kick", 10000, 36, ((0, .85), (1000, .60), (1750, .60), (2000, .92))),
        ("snare", 13000, 38, ((0, .68), (500, .48), (750, .55), (1500, .74), (2250, .52))),
        ("tom_high", 16000, 50, ((0, .60), (500, .72), (1250, .58), (1750, .80))),
        ("tom_low", 19000, 45, ((0, .78), (750, .62), (1500, .84), (2000, .55))),
        ("cymbal", 22000, 49, ((0, .44), (1750, .68))),
        ("sleigh", 25000, 83, tuple((i*250, .40 + (i % 2)*.15) for i in range(10))),
    )
    for role, start, pitch, pattern in introductions:
        for i, (offset, level) in enumerate(pattern):
            add(role, start+offset, pitch+(i % 2 if role == "snare" else 0), 90, level)
    groove(28000, .73, fill=True)

    # 00:30–00:46. Legato melody over a warm string choir; pizzicato replies.
    for bar in range(8):
        at, harmony = 30000+bar*2000, HARMONY[bar]
        chord("strings", at, CHORDS[harmony][1:4], 1800, .23)
        melody("strings", at, bar, .56)
        for j, offset in enumerate((500, 1500)):
            add("pluck", at+offset, CHORDS[harmony][2+j]+12, 150, .44)
        if bar in (0, 4):
            add("chime", at, 84, 180, .22)

    # 00:46–01:02. A four-bar brass fanfare hands its answer to the piano.
    for bar in range(4):
        at, harmony = 46000+bar*2000, HARMONY[bar]
        for offset, length, level in ((0, 650, .55), (1000, 260, .42), (1500, 360, .56)):
            chord("brass", at+offset, tuple(p+12 for p in CHORDS[harmony][2:]), length, level)
        add("kick", at, 36, 90, .42)
    for bar in range(4):
        at, harmony = 54000+bar*2000, HARMONY[bar+4]
        melody("piano", at, bar+4, .65)
        piano_arpeggio(at, harmony, .38)
    add("chime", 61000, 79, 150, .40)

    # 01:02–01:14. A musical guest gag, independent of any physical car.
    for start, transpose, level in ((62000, 0, .66), (66000, 5, .75), (70000, 0, .80)):
        for i, pitch in enumerate((60, 64, 67, 72, 71, 67)):
            add("brass", start+(0, 250, 500, 1000, 1500, 1750)[i],
                pitch+transpose, 170 if i != 3 else 370, level)
        add("tom_low", start+2250, 45, 100, .57)
        add("tom_high", start+2500, 50, 100, .65)
        add("baton", start+3000, 76, 70, .85)

    # 01:14–01:46. Density, register and accents make tonal, comic chaos.
    for bar in range(15):
        at, harmony = 74000+bar*2000, HARMONY[bar % 8]
        energy = .48 + .021*bar
        melody("piano", at, bar, energy)
        piano_arpeggio(at, harmony, energy*.55, busy=bar >= 8)
        groove(at, energy, sleigh=bar >= 4, fill=bar % 4 == 3)
        if bar >= 2:
            chord("strings", at, CHORDS[harmony][1:4], 1700, energy*.40)
        if bar >= 4:
            melody("strings", at, bar, energy*.64, transpose=12 if bar >= 12 else 0)
        if bar >= 6:
            for offset in (0, 1000):
                chord("brass", at+offset, tuple(p+12 for p in CHORDS[harmony][2:]),
                      360, energy*.62)
        if bar >= 8:
            for j, offset in enumerate((250, 750, 1250, 1750)):
                add("pluck", at+offset, CHORDS[harmony][2+j % 3]+12, 140, energy*.55)
        if bar % 4 == 0:
            add("cymbal", at, 49, 110, energy*.64)
        if bar >= 12:
            add("chime", at+500, 84+(0, 4, 7)[bar % 3], 120, energy*.58)
            add("baton", at+1500, 76, 70, .9)
    # A collective dominant chord, then the conductor cuts everything off.
    chord("piano", 104000, (43, 55, 59, 62, 65, 79), 900, .76)
    chord("strings", 104000, (55, 59, 62, 65), 900, .59)
    chord("brass", 104000, (55, 59, 62, 65), 900, .66)
    add("cymbal", 104000, 49, 100, .78)
    for i in range(8):
        add("snare", 104000+i*125, 38+i % 2, 65, .33+i*.065)
    add("baton", 105500, 76, 50, 1.0)
    # 01:46–01:52 is empty. Audio rendering must gate release/reverb as well.

    # 01:52–02:22. The piano patiently rebuilds the tune, twice as slowly.
    for bar in range(7):
        at, harmony = 112000+bar*4000, HARMONY[bar]
        melody("piano", at, bar, .38+bar*.012, transpose=-12, scale=2)
        add("piano", at, CHORDS[harmony][0], 2100, .29)
        for offset, pitch in ((1000, CHORDS[harmony][2]),
                              (3000, CHORDS[harmony][3])):
            add("piano", at+offset, pitch, 700, .25)
    chord("piano", 140000, (43, 55, 59, 62), 1300, .37)
    add("piano", 141500, 71, 340, .43)

    # 02:22–02:46. Each family chooses to listen: a gradual orchestral return.
    for bar in range(12):
        at, harmony = 142000+bar*2000, HARMONY[bar % 8]
        strength = .42+.018*bar
        melody("piano", at, bar, strength, transpose=-12 if bar < 4 else 0)
        piano_arpeggio(at, harmony, .30+bar*.012)
        chord("strings", at, CHORDS[harmony][1:4], 1800, .23+bar*.012)
        if bar >= 4:
            for j, offset in enumerate((500, 1500)):
                add("pluck", at+offset, CHORDS[harmony][2+j]+12, 160, .38)
            groove(at, .40+bar*.015, sleigh=bar >= 8)
        if bar >= 7:
            chord("brass", at, tuple(p+12 for p in CHORDS[harmony][2:]), 1250, .30)
        if bar % 4 == 0:
            add("chime", at, 84, 180, .33)

    # 02:46–03:00. A lighter passage leaves room to address the audience.
    for bar in range(7):
        at, harmony = 166000+bar*2000, HARMONY[bar]
        chord("strings", at, CHORDS[harmony][1:4], 1750, .21)
        piano_arpeggio(at, harmony, .35)
        add("kick", at, 36, 90, .32)
        for offset in (500, 1500):
            add("sleigh", at+offset, 83, 70, .25)
        if bar in (0, 4):
            add("chime", at, 84, 180, .32)

    # 03:00–03:10. Dominant tension; five exact one-second count cues.
    for second in range(10):
        at, strength = 180000+second*1000, .30+second*.045
        add("baton", at, 76, 70, strength)
        add("kick", at, 36, 90, strength*.82)
        if second < 5:
            for j, offset in enumerate((0, 250, 500, 750)):
                add("piano", at+offset, (55, 59, 62, 65)[j]+12+(second // 3)*12,
                    180, strength)
        else:
            chord("brass", at, (55, 59, 62), 220, strength*.65)
            add("chime", at, (67, 71, 74, 77, 79)[second-5], 160, strength*.65)
        if second % 2 == 0:
            chord("strings", at, (55, 59, 62, 65), 1700, strength*.45)
        for i, offset in enumerate((500, 750) if second < 8 else (500, 625, 750, 875)):
            add("snare", at+offset, 38+i % 2, 65, strength*(.40+i*.08))

    # 03:10–03:42. Two statements of the theme: united, bright and festive.
    for bar in range(16):
        at, harmony = 190000+bar*2000, HARMONY[bar % 8]
        if bar == 15:
            harmony = "C"
        strength = .75 if bar < 8 else .82
        groove(at, strength, fill=bar % 4 == 3)
        piano_arpeggio(at, harmony, .53, busy=True)
        chord("strings", at, CHORDS[harmony][1:4], 1750, .39)
        if bar != 15:
            melody("strings", at, bar, .68, transpose=12 if bar >= 12 else 0)
            melody("piano", at, bar, .59)
        else:
            for offset, pitch, length in ((0, 79, 420), (500, 76, 420), (1000, 72, 850)):
                add("strings", at+offset, pitch, length, .78)
                add("piano", at+offset, pitch, length, .72)
        if bar % 2 == 0 or bar == 15:
            chord("brass", at, tuple(p+12 for p in CHORDS[harmony][2:]),
                  1200 if bar % 4 == 0 else 650, .56)
        else:
            chord("brass", at+1000, tuple(p+12 for p in CHORDS[harmony][2:]), 350, .45)
        for j, offset in enumerate((250, 750, 1250, 1750)):
            add("pluck", at+offset, CHORDS[harmony][2+j % 3]+12, 130, .42)
        if bar % 4 == 0 or bar == 15:
            add("cymbal", at, 49, 110, .65 if bar < 12 else .78)
            add("chime", at, CHORDS[harmony][2]+24, 200, .57)
        for offset in (0, 500, 1000, 1500):
            add("baton", at+offset, 76, 60, .55)

    # 03:42–03:52. Five quick bows over a gentle tonic pedal.
    for at in (222000, 226000, 230000):
        chord("strings", at, (48, 55, 60, 64), 1500, .18)
    groove(222000, .47, sleigh=False, fill=True)
    for i, pitch in enumerate((72, 76, 79, 84)):
        add("strings", 224000+i*375, pitch, 270, .48)
        add("pluck", 224000+i*375, pitch-12, 120, .36)
    chord("brass", 226000, (60, 64, 67), 650, .52)
    chord("brass", 227000, (64, 67, 72), 650, .48)
    for i, pitch in enumerate((72, 76, 79, 84, 79, 76)):
        add("piano", 228000+i*250, pitch, 200, .55-i*.025)
    add("chime", 230000, 84, 180, .47)
    for i in range(4):
        add("sleigh", 230500+i*250, 83, 70, .31)
    add("baton", 231500, 76, 60, .60)

    # 03:52–04:00. One last interruption, then an unambiguous resolution.
    for i, pitch in enumerate((60, 64, 67, 72)):
        add("brass", 232000+i*250, pitch, 150, .61)
    add("tom_low", 233250, 45, 90, .40)
    add("baton", 233500, 76, 60, .72)
    # The gap before the cadence is for "Yes, all right. You can join ...".
    chord("piano", 236000, (43, 55, 59, 62), 650, .44)
    chord("strings", 236000, (55, 59, 62), 700, .27)
    chord("piano", 237000, (36, 48, 55, 60, 64, 67, 72), 1700, .58)
    chord("strings", 237000, (48, 55, 60, 64, 67, 72), 1600, .38)
    chord("brass", 237000, (48, 60, 64, 67), 1500, .38)
    add("chime", 237000, 84, 450, .52)
    add("cymbal", 237000, 49, 110, .40)
    add("kick", 237000, 36, 110, .50)
    add("baton", 237000, 76, 180, .80)

    tracks = tuple(Track(key, key, tuple(sorted(events, key=lambda n: (n.at_ms, n.pitch))),
                         key not in ("pluck", "baton", "sleigh"))
                   for key, events in notes.items())
    return Score(DURATION, tracks, BLACKOUTS, seed=2027, countdown=COUNTDOWN)


def draft_score():
    """Compatibility entry point used by the HA preview and live compiler."""
    return symphony_score()

