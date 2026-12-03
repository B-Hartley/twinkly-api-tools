# The Great Christmas Symphony

Original orchestral Christmas switch-on score, version 1.0.0.

Duration: 240.000 seconds. Tempo: 120 BPM. Meter: 4/4.
Source events: 1857; sounding MIDI notes: 1770.

## Implementation status

This completes the instrument-and-score milestone of design issue #80. The canonical sources are the versioned instrument catalog, the original score and the offline builder. The builder emits the files listed below; audio and video are generated separately.

The existing Symphony live-release guard remains in place. This milestone does not deploy or release the full show in Home Assistant. A complete narrated soundtrack has now been produced with a separate voice stem and music stem. Installation-specific fixture review, hardware playback and measured wireless/audio synchronization still require completion and rehearsal.

## Open the score

- Open The_Great_Christmas_Symphony.mid in a DAW or a General MIDI player.
- There is one conductor/time track plus twelve separate role tracks.
- The baton track contains visual cue markers and makes no sound.
- MIDI parts retain the original four-minute time origin for alignment.
- The 72-second Instrument_Auditions.mid introduces each role in six-second slots.
- instrument_phrases contains individual six-second demonstrations.
- Import the file's 120 BPM tempo map; avoid automatically time-stretching it.

The original The_Great_Christmas_Symphony WAV/MP3 is an instrumental SoundFont mock-up.
The separate christmas_symphony WAV/MP3 is the complete narrated production mix,
with 25 conductor cues and the same four-minute time origin. The orchestra still
uses the SoundFont arrangement; it can be replaced with richer samples without
changing the score or cue timings. See the [audio handoff](christmas-symphony-audio-handoff.md)
for playback, editable stems and rehearsal requirements.

## Instrument library

| Role | Instrument | Sound | Light behaviour |
| --- | --- | --- | --- |
| kick | Bass drum | Deep concert-style pulse; portable GM bass drum. | A warm amber impact expands from the centre into a broad ring. |
| snare | Snare drum | Dry snare with a short rattle; alternating accents and a roll. | Short ivory strikes alternate across two sides of the performer. |
| tom_high | High tom | Bright high tom for quick answering fills. | A tight blue ring bursts from above and left of centre. |
| tom_low | Low tom | Round low tom for a resonant reply to the high tom. | A broader violet ring answers from below and right of centre. |
| cymbal | Cymbal | Crash cymbal for transitions and the switch-on downbeat. | A gold burst dissolves into a wide, deterministic glittering wash. |
| sleigh | Sleigh bells | Portable GM1 tambourine fallback for sleigh bells; replace with a sleigh sample in a DAW. | Small ice-blue sparks scatter across the performer on each shake. |
| strings | Bowed strings | Warm sustained string ensemble with legato melody and chord pads. | A broad silver-blue ribbon bows smoothly across the performer and sustains with the note. |
| pluck | Pizzicato strings | Short plucked string arpeggios, with no bowing swell. | A narrow upright string snaps into light at the note's pitch position, then fades rapidly. |
| brass | Brass section | Brass-section fanfares and warm harmonic responses. | A confident amber fan opens upwards from a narrow attack into a broad sustained chord. |
| piano | Piano | Acoustic grand piano: the quiet solo that brings the orchestra together. | Warm key-like columns run from low notes on the left to high notes on the right; octaves occupy different positions. |
| chime | Christmas chimes | Tubular bells marking the magical arrivals and the final cadence. | A small warm-white bell strike blooms into a soft halo. |
| baton | Conductor's baton | Visual-only gesture; exported as MIDI cue markers, without an instrument sound. | A gold stroke drops through the performer to mark each cue and countdown beat. |

## Storyboard cues

| Time | Scene |
| --- | --- |
| 0:00 | Welcome |
| 0:10 | Percussion |
| 0:30 | Strings |
| 0:46 | Brass and piano |
| 1:02 | Uninvited solo |
| 1:14 | Chaos |
| 1:46 | Silence |
| 1:52 | Quiet piano |
| 2:22 | Ensemble |
| 2:46 | Audience |
| 3:00 | Countdown |
| 3:10 | Finale |
| 3:42 | Bows |
| 3:52 | Farewell |

There is an exact blackout and silence from 1:46 to 1:52. Countdown markers
5, 4, 3, 2, 1 fall at 3:05 through 3:09. The finale starts at 3:10.

## Reuse after remapping

The score refers to instrument roles, never wire positions or physical device addresses.
Use the reviewed seasonal role/fixture assignments in Area Manager to bind new maps.
A new geometry map requires review and suitable fixture assignments; it does not
guarantee the same appearance on every shape. Music and cue timing remain unchanged.

The simulator uses the same Python effect renderer. Any accompanying instrument
video uses illustrative synthetic fixtures, not a scan of a real installation.

## Production details

GM programs and MIDI channels are zero-based in the JSON catalog. Human channel 10
is reserved for percussion. GM1 has no standard sleigh-bell patch: the MIDI uses
tambourine 54 as a portable placeholder; replace it with sleigh samples for the final mix.
A MIDI file carries notes and instructions, not recorded instrument samples.

A note's visual hold/decay differs from the sound's release envelope. The cue manifest
preserves original notes plus the actual MIDI gates so an editor can audit the conversion.
Both the instrumental WAV and narrated WAV have digital zero throughout the blackout; MP3 compression
can introduce tiny pre-echo near boundaries.

SoundFont preview attribution: TimGM6mb, Tim Brechbill (2004), David Bolton (2010),
GPL-2. The SoundFont and synthesizer are external tools and are not bundled.

## Reproduce

From the repository (the MIDI builder uses only the Python standard library):

```bash
python tools/build_symphony.py output/symphony
```

Audio requires NumPy, libfluidsynth, a General MIDI SoundFont and ffmpeg:

```bash
python tools/render_symphony_audio.py output/symphony/The_Great_Christmas_Symphony.mid output/symphony/The_Great_Christmas_Symphony.wav --manifest output/symphony/symphony_score.json --mp3 output/symphony/The_Great_Christmas_Symphony.mp3
```

Instrument video additionally requires Pillow. Render Instrument_Auditions.mid with
instrument_auditions.json first, then run tools/render_symphony_instruments.py --help.

Source and implementation: https://github.com/B-Hartley/twinkly-api-tools/pull/81
Design: https://github.com/B-Hartley/twinkly-api-tools/issues/80

## Verification for this milestone

54 targeted tests passed locally: 36 orchestra tests and 18 Symphony tests. They cover deterministic mapped effects, geometry and wire-order changes, piano register, score/preview parity, independent MIDI parsing, exact note onsets and scene markers, matched note-offs, isolated part alignment, and reproducible build outputs. Two real FluidSynth rendering tests ran locally; they skip where the optional synthesis dependencies are unavailable.

The lossless Symphony listening master is 48 kHz stereo, exactly 11,520,000 frames (240.000 seconds), with digital zero throughout 106–112 seconds and no clipped samples. Its peak is -1.5 dBFS. The sampler is 1440×900, 15 fps, 1,080 frames and 72.000 seconds, with aligned audio. It uses the same Python effect renderer and audition note data as the integration, on illustrative synthetic bushes and panes.

GitHub Actions contains an orchestral regression workflow. Local verification is not a claim that hosted CI or physical hardware has passed.

## MIDI and mixing details

The format 1 file uses 500 ticks per quarter and 500,000 microseconds per quarter, so one tick represents one millisecond. There are 13 tracks: conductor/time metadata plus twelve roles. Melodic roles have separate channels. All six percussion tracks share human MIDI channel 10; per-channel pan and volume affect all six. Individual percussion audio_gain values in the catalog are suggested DAW mix gains, not independent MIDI channel faders.

Melodic note pitches pass through unchanged. Percussion score pitches can encode visual gestures and are mapped to each instrument's standard drum note for sound. Baton gestures create markers only. Coincident same-pitch duplicates merge and a retrigger ends its predecessor before the new note-on. Blackouts omit incoming notes and cut crossing notes. No duplicate merging or gate shortening is needed for this composition.

Piano mapping spans MIDI 36–96, keeping low octaves visibly distinct. Piano and pizzicato use the available fixture axis on narrow panes and linear strings. Sparkle follows normalized geometry and cue identity, preserving its spatial character when wire order changes. A sparse or differently shaped physical map can still limit visual detail.

## Technical references

- MIDI Association, General MIDI: https://midi.org/general-midi
- Mido, Standard MIDI Files and timing: https://mido.readthedocs.io/en/stable/files/midi.html
- FluidSynth, sample-clock MIDI playback: https://www.fluidsynth.org/api/settings_player.html

## Narrated soundtrack milestone

The complete narration adds 25 short cues (87 spoken words) using the stock
Daniel synthetic voice. The final mix, aligned music/voice stems, subtitles,
original voice takes and cue sheet are distributed in the narrated audio pack.
The 240-second score and musical event times are unchanged. MIDI remains the
editable composition; show playback uses one mixed MP3/WAV file.

The WAV and MP3 both decode to exactly 240.000 seconds. The WAV measures
-21.3 LUFS integrated and -1.5 dBTP, with 15.6 LU of loudness range. Music is
lowered smoothly by 9 dB beneath speech. All takes fit their cue windows;
only Five uses a pitch-preserving speed adjustment (1.15x). Estimated spoken
onsets for the countdown align to 185, 186, 187, 188 and 189 seconds. The
complete final spoken recording ends at 236.710 seconds, before the final
cadence at 237 seconds. The six-second blackout is digital silence, and the
190-222-second finale is free of narration.

Seventy targeted tests passed locally at this milestone: 36 orchestra and
34 Symphony tests, with none skipped. The audio tests cover actual synthesis,
bounded voice fitting, cue alignment, silence, exact duration and exact PCM
stem reconstruction. Independent speech recognition of the voice takes
matched all 87 script words after punctuation normalization. This automated
check does not replace listening to the mix or rehearsing on the speaker.
CI now installs NumPy, SciPy, FFmpeg, FluidSynth and the test SoundFont and
fails early if the audio dependencies are unavailable.

See the [audio release record](christmas-symphony-audio-release.json) for
checksums and measurements and the [audio handoff](christmas-symphony-audio-handoff.md)
for reproduction and installation. This audio milestone does not remove the
Symphony live-playback guard, install the audio on Home Assistant or claim a
successful hardware rehearsal.
