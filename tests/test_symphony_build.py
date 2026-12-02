"""Exercise the offline builder and verify all generated files agree."""
import contextlib
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

import mido

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("build_symphony_under_test", ROOT / "tools/build_symphony.py")
builder = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = builder
spec.loader.exec_module(builder)


class BuildTests(unittest.TestCase):
    def test_complete_bundle_has_matching_manifests_and_is_reproducible(self):
        with tempfile.TemporaryDirectory() as directory:
            with contextlib.redirect_stdout(io.StringIO()):
                builder.build(directory)
            base = Path(directory)
            score = json.loads((base / "symphony_score.json").read_text())
            midi = (base / score["midi_file"]).read_bytes()
            self.assertEqual(score["midi_sha256"], hashlib.sha256(midi).hexdigest())
            self.assertEqual(score["duration_ms"], 240000)
            self.assertEqual(sum(len(t["notes"]) for t in score["tracks"]), 1857)
            self.assertEqual(len(list((base / "midi_parts").glob("*.mid"))), 12)
            self.assertEqual(len(list((base / "instrument_phrases").glob("*.mid"))), 12)
            initial = {str(p.relative_to(base)): hashlib.sha256(p.read_bytes()).hexdigest()
                       for p in base.rglob("*") if p.is_file()}
            with contextlib.redirect_stdout(io.StringIO()):
                builder.build(directory)
            self.assertEqual(initial, {str(p.relative_to(base)): hashlib.sha256(p.read_bytes()).hexdigest()
                                       for p in base.rglob("*") if p.is_file()})

    def test_auditions_have_time_locked_parts_and_silent_conductor(self):
        with tempfile.TemporaryDirectory() as directory:
            with contextlib.redirect_stdout(io.StringIO()):
                builder.build(directory, parts=False)
            base = Path(directory)
            manifest = json.loads((base / "instrument_auditions.json").read_text())
            midi = mido.MidiFile(base / "Instrument_Auditions.mid")
            self.assertAlmostEqual(midi.length, 72)
            self.assertEqual(len(midi.tracks), 13)
            self.assertEqual([act["at_ms"] for act in manifest["acts"]], list(range(0, 72000, 6000)))
            for index, track in enumerate(midi.tracks[1:]):
                current, attacks = 0, []
                for message in track:
                    current += message.time
                    if message.type == "note_on" and message.velocity:
                        attacks.append(current)
                if track.name == "baton":
                    self.assertEqual(attacks, [])
                else:
                    self.assertTrue(attacks)
                    self.assertTrue(all(index * 6000 <= at < index * 6000 + 4000 for at in attacks))
            for path in (base / "instrument_phrases").glob("*.mid"):
                self.assertAlmostEqual(mido.MidiFile(path).length, 6)

    def test_pure_modules_do_not_import_home_assistant(self):
        import subprocess
        result = subprocess.run(
            [sys.executable, "-c",
             "import runpy,sys; d=runpy.run_path('tools/build_symphony.py'); d['modules'](); "
             "assert not any(n.startswith('homeassistant') for n in sys.modules)"],
            cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
