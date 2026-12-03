"""Optional real-synth checks for offline audio timing and blackout behaviour."""
import ctypes.util
import importlib.util
from pathlib import Path
import struct
import tempfile
import unittest
import wave


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "render_symphony_audio", ROOT / "tools" / "render_symphony_audio.py")
AUDIO = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(AUDIO)
HAS_RENDERER = (importlib.util.find_spec("numpy") is not None
                and ctypes.util.find_library("fluidsynth") is not None
                and AUDIO.DEFAULT_SOUNDFONT.is_file())


def fixture_midi():
    # Independently specified Format 0 file: 500 ticks/quarter at 500000 us.
    # Piano C4 starts at 500 ms and stops at 1000 ms. A second G4 starts at
    # 1250 ms and crosses the requested [1500, 2000) blackout.
    track = (b"\x00\xff\x51\x03\x07\xa1\x20"  # tempo
             b"\x00\xc0\x00"                    # piano
             b"\x83\x74\x90\x3c\x64"           # +500 note-on
             b"\x83\x74\x80\x3c\x00"           # +500 note-off
             b"\x81\x7a\x90\x43\x64"           # +250 note-on
             b"\x87\x68\x80\x43\x00"           # +1000 note-off
             b"\x85\x6e\xff\x2f\x00")          # +750 end at 3000
    return (b"MThd" + struct.pack(">IHHH", 6, 0, 1, 500)
            + b"MTrk" + struct.pack(">I", len(track)) + track)


class AudioValidationTests(unittest.TestCase):
    def test_rejects_reversed_or_outside_blackouts(self):
        for blackouts in (((2, 1),), ((0, 1001),), ((500, 750), (250, 500))):
            with self.assertRaises(ValueError):
                AUDIO._validate(1000, 48000, blackouts, -1.5, 100)

    def test_rejects_unsafe_output_parameters(self):
        for duration, rate, peak, fade in (
                (False, 48000, -1.5, 0), (1000, 0, -1.5, 0),
                (1000, 48000, 0, 0), (1000, 48000, -1.5, 1001)):
            with self.assertRaises(ValueError):
                AUDIO._validate(duration, rate, (), peak, fade)


@unittest.skipUnless(HAS_RENDERER, "NumPy, FluidSynth and a GM SoundFont required")
class OfflineAudioTests(unittest.TestCase):
    def test_real_midi_timing_blackout_peak_and_exact_length(self):
        import numpy as np

        with tempfile.TemporaryDirectory() as directory:
            source, target = Path(directory) / "timing.mid", Path(directory) / "audio.wav"
            source.write_bytes(fixture_midi())
            report = AUDIO.render_midi(
                source, target, duration_ms=3000, blackouts=((1500, 2000),),
                rate=22050, peak_dbfs=-1.5, fade_out_ms=100)
            with wave.open(str(target)) as wav:
                self.assertEqual((wav.getnchannels(), wav.getsampwidth()), (2, 2))
                self.assertEqual(wav.getnframes(), 66150)
                self.assertEqual(wav.getframerate(), 22050)
                pcm = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2").reshape(-1, 2)
            self.assertFalse(pcm[:round(0.499 * 22050)].any())
            self.assertTrue(pcm[round(0.52 * 22050):22050].any())
            self.assertFalse(pcm[33075:44100].any())
            self.assertFalse(pcm[-1].any())
            expected = round(32767 * 10 ** (-1.5 / 20))
            self.assertLessEqual(abs(int(np.max(np.abs(pcm))) - expected), 1)
            self.assertEqual(report["duration_ms"], 3000)

    def test_deterministic_repeated_offline_render(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "timing.mid"
            source.write_bytes(fixture_midi())
            reports = [AUDIO.render_midi(
                source, Path(directory) / (str(i) + ".wav"), duration_ms=3000,
                blackouts=((1500, 2000),), rate=22050, fade_out_ms=100)
                for i in range(2)]
            self.assertEqual(reports[0]["wav_sha256"], reports[1]["wav_sha256"])


if __name__ == "__main__":
    unittest.main()
