"""Narration production checks using short synthetic fixtures, never TTS."""
import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import unittest
import wave


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "mix_symphony_narration", ROOT / "tools" / "mix_symphony_narration.py")
MIX = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MIX)
HAS_AUDIO = (importlib.util.find_spec("numpy") is not None
             and importlib.util.find_spec("scipy") is not None
             and shutil.which("ffmpeg") is not None)


def manifest():
    return {"duration_ms": 4000, "blackouts": [[2000, 2500]], "cues": [
        {"id": "welcome", "start_ms": 200, "end_ms": 1500, "text": "Welcome.", "kind": "narration"},
        {"id": "countdown_1", "start_ms": 3000, "end_ms": 3800, "text": "One!", "kind": "countdown"},
    ]}


def tone(milliseconds, *, amplitude=0.2, frequency=440):
    import numpy as np

    t = np.arange(MIX._frames(milliseconds)) / MIX.RATE
    signal = amplitude * np.sin(2 * np.pi * frequency * t)
    edge = min(len(signal) // 2, MIX._frames(10))
    signal[:edge] *= np.linspace(0, 1, edge)
    signal[-edge:] *= np.linspace(1, 0, edge)
    return np.stack((signal, signal), axis=1).astype(np.float32)


def voiced_fixture(milliseconds=500, leading=180, trailing=200):
    import numpy as np

    return np.concatenate((np.zeros((MIX._frames(leading), 2), dtype=np.float32),
                           tone(milliseconds),
                           np.zeros((MIX._frames(trailing), 2), dtype=np.float32)))


def write_wav(path, audio):
    import numpy as np

    MIX._write_pcm(path, np.rint(audio * 32767).astype(np.int16))


def pcm(path):
    import numpy as np

    with wave.open(str(path)) as source:
        return (source.getframerate(), source.getnframes(),
                np.frombuffer(source.readframes(source.getnframes()), dtype="<i2").reshape(-1, 2))


class ManifestTests(unittest.TestCase):
    def test_valid_script_and_reserved_blackout(self):
        duration, blackouts, cues = MIX.validate_manifest(manifest())
        self.assertEqual(duration, 4000)
        self.assertEqual(blackouts, ((2000, 2500),))
        self.assertEqual(len(cues), 2)

    def test_rejects_overlap_path_ids_and_blackout_speech(self):
        variants = []
        overlap = manifest()
        overlap["cues"][1]["start_ms"] = 1000
        variants.append(overlap)
        path = manifest()
        path["cues"][0]["id"] = "../welcome"
        variants.append(path)
        blackout = manifest()
        blackout["cues"][0]["end_ms"] = 2100
        variants.append(blackout)
        duplicate = manifest()
        duplicate["cues"][1]["id"] = "welcome"
        variants.append(duplicate)
        for value in variants:
            with self.subTest(value=value), self.assertRaises(ValueError):
                MIX.validate_manifest(value)


@unittest.skipUnless(HAS_AUDIO, "NumPy, SciPy and ffmpeg are required")
class MixerTests(unittest.TestCase):
    def test_trim_retains_consonant_padding_and_complete_signal(self):
        source = voiced_fixture()
        trimmed, report = MIX.trim_surrounding_silence(source)
        first, last = MIX.activity(trimmed)
        self.assertGreaterEqual(first, MIX._frames(49))
        self.assertGreaterEqual(len(trimmed) - last, MIX._frames(89))
        self.assertGreater(report["removed_leading_ms"], 100)
        self.assertGreater(report["removed_trailing_ms"], 100)
        self.assertGreater(last - first, MIX._frames(495))

    def test_bounded_pitch_preserving_speedup_can_fit(self):
        source = voiced_fixture(960, 50, 90)
        cue = {"id": "fit", "start_ms": 0, "end_ms": 1000, "kind": "narration"}
        result, speed, _ = MIX.fit_clip(source, cue)
        self.assertGreater(speed, 1)
        self.assertLessEqual(speed, 1.15)
        self.assertLessEqual(len(result), MIX._frames(1000))
        # FFT measures retained pitch, independently of the tempo implementation.
        import numpy as np
        active = result[MIX._frames(150):MIX._frames(650), 0]
        spectrum = np.abs(np.fft.rfft(active * np.hanning(len(active))))
        frequency = np.fft.rfftfreq(len(active), 1 / MIX.RATE)[np.argmax(spectrum)]
        self.assertAlmostEqual(frequency, 440, delta=4)

    def test_overlong_recording_is_rejected_without_truncation(self):
        cue = {"id": "too_long", "start_ms": 0, "end_ms": 500, "kind": "narration"}
        with self.assertRaisesRegex(MIX.ClipFitError, "shorten or re-record"):
            MIX.fit_clip(voiced_fixture(900), cue)

    def test_near_unity_tempo_handles_filter_block_rounding(self):
        cue = {"id": "rounding", "start_ms": 0, "end_ms": 900, "kind": "narration"}
        result, speed, _ = MIX.fit_clip(voiced_fixture(761, 50, 90), cue)
        self.assertLessEqual(len(result), MIX._frames(900))
        self.assertLessEqual(speed, 1.15)

    def test_nearby_cues_do_not_double_music_attenuation(self):
        import numpy as np

        envelope = MIX.duck_envelope(MIX._frames(2500), [
            (MIX._frames(500), MIX._frames(1200)),
            (MIX._frames(900), MIX._frames(1500)),
        ])
        self.assertAlmostEqual(float(envelope[MIX._frames(1000)]), 10 ** (-9 / 20), places=6)
        self.assertAlmostEqual(float(envelope[0]), 1)
        self.assertAlmostEqual(float(envelope[-1]), 1)
        self.assertLess(float(np.max(np.abs(np.diff(envelope)))), 0.001)

    def test_countdown_detected_onset_aligns_to_target(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_wav(root / "countdown_1.wav", voiced_fixture(450))
            score = manifest()
            score["cues"] = score["cues"][1:]
            result = MIX.prepare_cues(score, root)
            report = result[0][2]
            self.assertAlmostEqual(report["detected_onset_ms"], 3000, places=5)
            self.assertLess(report["placed_start_ms"], 3000)
            self.assertGreaterEqual(report["fit_margin_ms"], 0)
            self.assertEqual(report["playback_speed"], 1)

    def test_full_mix_exact_stem_sum_blackout_duration_and_subtitles(self):
        import numpy as np

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            music = root / "source.wav"
            write_wav(music, tone(4000, amplitude=0.25, frequency=220))
            write_wav(root / "welcome.wav", voiced_fixture())
            write_wav(root / "countdown_1.wav", voiced_fixture(450))
            script = root / "script.json"
            script.write_text(json.dumps(manifest()))
            report = MIX.mix_show(music, script, root, root / "output", make_mp3=False)
            output = root / "output"
            rate, frames, mixed = pcm(output / "christmas_symphony.wav")
            _, _, voice = pcm(output / "christmas_symphony_voice.wav")
            _, _, ducked = pcm(output / "christmas_symphony_music.wav")
            self.assertEqual((rate, frames), (48000, 192000))
            self.assertTrue(np.array_equal(mixed.astype(np.int32),
                                          voice.astype(np.int32) + ducked.astype(np.int32)))
            self.assertFalse(mixed[96000:120000].any())
            self.assertFalse(mixed[-1].any())
            self.assertGreater(float(np.max(np.abs(voice))), 0)
            self.assertLessEqual(report["wav_loudness"]["true_peak_dbfs"], -1)
            self.assertEqual(report["cue_count"], 2)
            subtitles = (output / "christmas_symphony.srt").read_text()
            self.assertIn("00:00:03,000 -->", subtitles)
            self.assertIn("One!", subtitles)

    def test_rejects_mismatched_music_clock(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_wav(root / "source.wav", tone(3999))
            write_wav(root / "welcome.wav", voiced_fixture())
            write_wav(root / "countdown_1.wav", voiced_fixture(450))
            script = root / "script.json"
            script.write_text(json.dumps(manifest()))
            with self.assertRaisesRegex(ValueError, "expected exactly"):
                MIX.mix_show(root / "source.wav", script, root, root / "output", make_mp3=False)

    def test_rejects_overwriting_instrumental_input(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            script = root / "script.json"
            script.write_text(json.dumps(manifest()))
            with self.assertRaisesRegex(ValueError, "must not replace"):
                MIX.mix_show(root / "christmas_symphony.wav", script, root, root, make_mp3=False)


if __name__ == "__main__":
    unittest.main()
