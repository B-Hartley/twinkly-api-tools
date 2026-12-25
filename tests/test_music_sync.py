"""Offline packet and renderer checks for the Music Assistant input."""
import importlib.util
from pathlib import Path
import struct
import unittest

path = Path(__file__).resolve().parents[1] / "custom_components/twinkly_area_state/music_sync.py"
spec = importlib.util.spec_from_file_location("music_sync", path)
music = importlib.util.module_from_spec(spec)
spec.loader.exec_module(music)

# Music Assistant 2.11.2 pack_audio_sync_packet, synthetic ramp with one onset.
RAMP = bytes.fromhex("303030303200000000000043000000430100001020304050"
                     "60708090a0b0c0d0e0f000000000af440000fa42")


class TestMusicSync(unittest.TestCase):
    def setUp(self):
        self.feed = music.MusicSync()
        self.points = music.positions({}, 16)

    def test_packet(self):
        self.feed.accept(RAMP, 12)
        self.assertEqual(self.feed.bands, bytes(range(0, 256, 16)))
        self.assertAlmostEqual(self.feed.volume, 128 / 255)
        self.assertEqual(self.feed.hit, 12)
        self.feed.accept(RAMP[:16] + b"\0" + RAMP[17:], 12.1)
        self.assertEqual(self.feed.hit, 12)

    def test_invalid_input_does_not_refresh(self):
        for bad in (b"", RAMP[:-1], RAMP + b"x", b"1" + RAMP[1:],
                    RAMP[:12] + struct.pack("<f", float("nan")) + RAMP[16:]):
            self.feed.accept(bad, 3)
        self.assertEqual(self.feed.received, 0)

    def test_map_and_fallback(self):
        coords = [{"x": 3, "y": 0}, {"x": 1, "y": 3}]
        self.assertEqual(music.positions({"coordinates": coords}, 2), ((15, 0), (0, 1)))
        self.assertEqual(music.positions({"coordinates": coords}, 16), self.points)
        self.assertEqual([p[0] for p in self.points], list(range(16)))

    def test_levels_wire_order_and_loss(self):
        self.feed.accept(RAMP, 10)
        for effect in music.EFFECTS:
            def frame(width, now, value=255):
                return self.feed.render(effect, self.points, width, now, value)
            rgb = frame(3, 10)
            wrgb = frame(4, 10)
            self.assertEqual(len(rgb), 48)
            self.assertEqual(wrgb[::4], bytes(16))
            self.assertEqual(bytes(c for i, c in enumerate(wrgb) if i % 4), rgb)
            self.assertGreater(max(rgb), 64)
            self.assertLessEqual(max(frame(3, 10, 17)), 17)
            self.assertEqual(frame(4, 10, 0), bytes(64))
            self.assertGreater(sum(rgb), sum(frame(3, 10.7)))
            self.assertGreater(sum(frame(3, 10.7)), sum(frame(3, 11)))
            self.feed.stop()
            self.assertEqual(frame(3, 10), frame(3, 11))
            self.feed.accept(RAMP, 10)

    def test_full_brightness_range(self):
        packet = music.PACKET.pack(b"00002\0", 255., 255., 1, bytes([255])*16, 0., 0.)
        for i in range(10):
            self.feed.accept(packet, i / 20)
        for name in ("", music.ICICLES, *music.BASS_LIGHTS):
            for effect in music.EFFECTS:
                for value in range(256):
                    frame = self.feed.render(effect, self.points, 4, .45, value, name)
                    self.assertEqual(max(frame), value)
                    self.assertEqual(frame[::4], bytes(16))
                stale = self.feed.render(effect, self.points, 3, 2, 255, name)
                self.assertEqual(stale, bytes([5, 2, 1]) * 16)

    def test_spectrum_follows_position(self):
        self.feed.accept(RAMP, 10)
        frame = self.feed.render(music.SPECTRUM, ((0, 0), (15, 0)), 3, 10, 64)
        self.assertGreater(sum(frame[3:]), sum(frame[:3]))


class TestEqualiser(unittest.TestCase):
    def test_columns_and_peaks(self):
        feed = music.MusicSync()
        points = music.positions({"coordinates": [
            {"x": x, "y": y} for x in (0, 1) for y in range(8)
        ]}, 16, music.ICICLES)
        self.assertEqual(points[0], (0, .0625))
        self.assertEqual(points[-1], (15, .9375))
        def packet(level):
            return RAMP[:18] + bytes([level]) + bytes(15) + RAMP[34:]
        feed.accept(packet(255), 10)
        frame = feed.render(music.SPECTRUM, points, 4, 10, 255, music.ICICLES)
        self.assertEqual(frame[:4], bytes([0, 10, 255, 31]))
        self.assertEqual(frame[32:], bytes([0, 5, 2, 1]) * 8)
        peak = feed.peaks[0]
        feed.accept(packet(0), 10.2)
        self.assertGreater(peak, feed.levels[0])
        self.assertEqual(peak, feed.peaks[0])
        feed.accept(packet(0), 10.5)
        self.assertLess(feed.peaks[0], peak)
        for name in music.BASS_LIGHTS:
            def pulse(t):
                return feed.render(music.SPECTRUM, points, 3, t, 64, name)
            self.assertEqual(pulse(10.5), pulse(10.5)[:3]*16)
            self.assertGreater(sum(pulse(10.5)), sum(pulse(11.6)))
        feed.accept(packet(0), 12)
        self.assertEqual(max(feed.peaks), 0)
