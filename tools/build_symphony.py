"""Build the original Symphony MIDI, editable parts and shared cue manifests.

Run from any directory; this deliberately loads the pure music/light modules
without importing the Home Assistant integration's __init__.py.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
import hashlib
import importlib
import json
from pathlib import Path
import sys
import types

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = "_twinkly_symphony_offline"


def modules():
    if PACKAGE not in sys.modules:
        package = types.ModuleType(PACKAGE)
        package.__path__ = [str(ROOT / "custom_components/twinkly_area_state")]
        sys.modules[PACKAGE] = package
    return {name: importlib.import_module(PACKAGE + "." + name)
            for name in ("orchestra", "orchestra_score", "orchestra_instruments",
                         "orchestra_preview", "symphony", "orchestra_midi")}


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def score_manifest(score, loaded, *, title, acts=()):
    midi = loaded["orchestra_midi"]
    return {
        "schema_version": 1,
        "score_version": "1.0.0",
        "title": title,
        "duration_ms": score.duration_ms,
        "tempo_bpm": 120,
        "time_signature": [4, 4],
        "midi_ppqn": midi.DIVISION,
        "seed": score.seed,
        "coordinate_space": "fixture-local normalized XY; bind reviewed seasonal geometry separately",
        "blackouts": list(score.blackouts),
        "acts": [{"at_ms": at, "label": label} for at, label in acts],
        "countdown": [{"at_ms": at, "digit": digit} for at, digit in score.countdown],
        "tracks": [
            {
                "role": track.role, "preset": track.preset, "required": track.required,
                "notes": [asdict(note) for note in track.notes],
                "midi_notes": [asdict(note) for note in midi.sounding_notes(track, score)],
            } for track in score.tracks
        ],
        "notes": [
            "Source note onsets drive music and mapped light effects.",
            "Light envelopes and musical release tails are intentionally different.",
            "MIDI repeated pitches are gated at the next attack; zero velocity is silent.",
            "Six percussion tracks share MIDI channel 10; changing its pan or volume affects all six.",
            "Sleigh bells use a portable General MIDI tambourine fallback.",
            "Conductor gestures are visual-only MIDI markers.",
            "No fixture assignments, household maps, device addresses or credentials are included.",
        ],
    }


def audition_score(loaded):
    """Twelve six-second slots: two musical bars and two seconds of release."""
    catalog = loaded["orchestra_instruments"].INSTRUMENTS
    preview = loaded["orchestra_preview"]
    Note = loaded["orchestra"].Note
    Score, Track = loaded["orchestra_score"].Score, loaded["orchestra_score"].Track
    tracks, acts = [], []
    for index, (role, instrument) in enumerate(catalog.items()):
        offset = index * 6000
        notes = tuple(Note(n.at_ms + offset, n.velocity, n.pitch, n.duration_ms,
                           f"audition-{role}-{i}")
                      for i, n in enumerate(preview.audition_notes(role, bpm=120)))
        tracks.append(Track(role, role, notes, role != "baton"))
        acts.append((offset, instrument.name))
    return Score(len(catalog) * 6000, tuple(tracks), seed=2027), tuple(acts)


def build(output, *, parts=True, auditions=True):
    loaded = modules()
    composition, midi = loaded["symphony"], loaded["orchestra_midi"]
    catalog = loaded["orchestra_instruments"]
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    score = composition.draft_score()
    midi_path = output / "The_Great_Christmas_Symphony.mid"
    midi_path.write_bytes(midi.export_midi(score))
    manifest = score_manifest(score, loaded, title=midi.TITLE, acts=composition.ACTS)
    manifest["midi_file"] = midi_path.name
    manifest["midi_sha256"] = hashlib.sha256(midi_path.read_bytes()).hexdigest()
    write_json(output / "symphony_score.json", manifest)
    write_json(output / "instrument_library.json", catalog.instrument_manifest())
    (output / "scene_cues.csv").write_text(
        "at_ms,at_seconds,scene\n" + "".join(
            f'{at},{at / 1000:.3f},"{label}"\n' for at, label in composition.ACTS),
        encoding="utf-8")
    if parts:
        directory = output / "midi_parts"
        directory.mkdir(exist_ok=True)
        for track in score.tracks:
            (directory / (track.role + ".mid")).write_bytes(midi.export_midi(
                score, roles=(track.role,), title=midi.TITLE + " - " + track.role))
    if auditions:
        demonstration, acts = audition_score(loaded)
        demo_path = output / "Instrument_Auditions.mid"
        demo_path.write_bytes(midi.export_midi(demonstration, title="Christmas Orchestra - Instrument Auditions",
                                             scene_markers=acts))
        demo_manifest = score_manifest(demonstration, loaded, title="Instrument auditions", acts=acts)
        demo_manifest["midi_file"] = demo_path.name
        demo_manifest["midi_sha256"] = hashlib.sha256(demo_path.read_bytes()).hexdigest()
        write_json(output / "instrument_auditions.json", demo_manifest)
        directory = output / "instrument_phrases"
        directory.mkdir(exist_ok=True)
        for role, instrument in catalog.INSTRUMENTS.items():
            local = loaded["orchestra_score"].Score(
                6000, (loaded["orchestra_score"].Track(role, role,
                    loaded["orchestra_preview"].audition_notes(role, bpm=120)),),
                seed=2027)
            (directory / (role + ".mid")).write_bytes(midi.export_midi(
                local, title=instrument.name + " - audition", scene_markers=()))
    note_count = sum(len(track.notes) for track in score.tracks)
    sounding = sum(len(midi.sounding_notes(track, score)) for track in score.tracks)
    lines = [
        "# The Great Christmas Symphony",
        "",
        "Original orchestral Christmas switch-on score, version 1.0.0.",
        "",
        f"Duration: {score.duration_ms / 1000:.3f} seconds. Tempo: 120 BPM. Meter: 4/4.",
        f"Source events: {note_count}; sounding MIDI notes: {sounding}.",
        "",
        "## Open the score",
        "",
        "- Open The_Great_Christmas_Symphony.mid in a DAW or a General MIDI player.",
        "- There is one conductor/time track plus twelve separate role tracks.",
        "- The baton track contains visual cue markers and makes no sound.",
        "- MIDI parts retain the original four-minute time origin for alignment.",
        "- The 72-second Instrument_Auditions.mid introduces each role in six-second slots.",
        "- instrument_phrases contains individual six-second demonstrations.",
        "- Import the file's 120 BPM tempo map; avoid automatically time-stretching it.",
        "",
        "The audio preview, when supplied, is an instrumental SoundFont mock-up.",
        "It contains no narration. The opening includes space for the conductor's voice.",
        "The final show still needs production voicing, mixing and a hardware rehearsal.",
        "",
        "## Instrument library",
        "",
        "| Role | Instrument | Sound | Light behaviour |",
        "| --- | --- | --- | --- |",
    ]
    for role, instrument in catalog.INSTRUMENTS.items():
        lines.append(f"| {role} | {instrument.name} | {instrument.sound} | {instrument.visual} |")
    lines.extend([
        "", "## Storyboard cues", "",
        "| Time | Scene |", "| --- | --- |",
    ])
    for at, label in composition.ACTS:
        lines.append(f"| {at // 60000}:{at // 1000 % 60:02d} | {label} |")
    lines.extend([
        "",
        "There is an exact blackout and silence from 1:46 to 1:52. Countdown markers",
        "5, 4, 3, 2, 1 fall at 3:05 through 3:09. The finale starts at 3:10.",
        "",
        "## Reuse after remapping",
        "",
        "The score refers to instrument roles, never wire positions or physical device addresses.",
        "Use the reviewed seasonal role/fixture assignments in Area Manager to bind new maps.",
        "A new geometry map requires review and suitable fixture assignments; it does not",
        "guarantee the same appearance on every shape. Music and cue timing remain unchanged.",
        "",
        "The simulator uses the same Python effect renderer. Any accompanying instrument",
        "video uses illustrative synthetic fixtures, not a scan of a real installation.",
        "",
        "## Production details",
        "",
        "GM programs and MIDI channels are zero-based in the JSON catalog. Human channel 10",
        "is reserved for percussion. GM1 has no standard sleigh-bell patch: the MIDI uses",
        "tambourine 54 as a portable placeholder; replace it with sleigh samples for the final mix.",
        "A MIDI file carries notes and instructions, not recorded instrument samples.",
        "",
        "A note's visual hold/decay differs from the sound's release envelope. The cue manifest",
        "preserves original notes plus the actual MIDI gates so an editor can audit the conversion.",
        "The lossless listening WAV has digital zero throughout the blackout; MP3 compression",
        "can introduce tiny pre-echo near boundaries.",
        "",
        "SoundFont preview attribution: TimGM6mb, Tim Brechbill (2004), David Bolton (2010),",
        "GPL-2. The SoundFont and synthesizer are external tools and are not bundled.",
        "",
        "## Reproduce",
        "",
        "From the repository (the MIDI builder uses only the Python standard library):",
        "",
        "```bash",
        "python tools/build_symphony.py output/symphony",
        "```",
        "",
        "Audio requires NumPy, libfluidsynth, a General MIDI SoundFont and ffmpeg:",
        "",
        "```bash",
        "python tools/render_symphony_audio.py output/symphony/The_Great_Christmas_Symphony.mid output/symphony/The_Great_Christmas_Symphony.wav --manifest output/symphony/symphony_score.json --mp3 output/symphony/The_Great_Christmas_Symphony.mp3",
        "```",
        "",
        "Instrument video additionally requires Pillow. Render Instrument_Auditions.mid with",
        "instrument_auditions.json first, then run tools/render_symphony_instruments.py --help.",
        "",
        "Source and implementation: https://github.com/B-Hartley/twinkly-api-tools/pull/81",
        "Design: https://github.com/B-Hartley/twinkly-api-tools/issues/80",
        "",
    ])
    (output / "README.md").write_text("\n".join(lines), encoding="utf-8")
    result = {"directory": str(output.resolve()), "duration_ms": score.duration_ms,
              "role_tracks": len(score.tracks), "source_events": note_count,
              "sounding_notes": sounding, "midi_sha256": manifest["midi_sha256"]}
    print(json.dumps(result, indent=2))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--no-parts", action="store_true")
    parser.add_argument("--no-auditions", action="store_true")
    args = parser.parse_args()
    build(args.output, parts=not args.no_parts, auditions=not args.no_auditions)


if __name__ == "__main__":
    main()
