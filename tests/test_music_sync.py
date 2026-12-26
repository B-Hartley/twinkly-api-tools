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
        self.feed.accept(packet, 0)
        for name in ("", music.ICICLES, *music.BASS_LIGHTS):
            for effect in music.EFFECTS:
                for value in range(256):
                    frame = self.feed.render(effect, self.points, 4, 0, value, name)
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
            self.assertEqual(pulse(11.6), bytes([5, 2, 1]) * 16)
        feed.accept(packet(0), 12)
        self.assertEqual(max(feed.peaks), 0)

    def test_beat_travel_and_retrigger(self):
        feed = music.MusicSync()
        def send(t, bass, peak=0):
            bands = bytes([bass]*4 + [0]*12)
            feed.accept(music.PACKET.pack(b"00002", 100., 100., peak, bands, 0., 0.), t)
        points = ((0, 0.), (8, .5), (15, 1.))
        def brightest(t, name):
            frame = feed.render(music.SPECTRUM, points, 3, t, 255, name)
            return max(range(3), key=lambda i: sum(frame[i*3:i*3+3]))
        send(0, 0)
        send(.1, 160)
        self.assertEqual(feed.beat_count, 1)
        self.assertEqual([brightest(t, "Presents") for t in (.1,.22,.34)], [2,1,0])
        send(.2, 210, 1)
        for i in range(3, 31):
            send(i / 10, 210, 1)
        self.assertEqual(feed.beat_count, 1)
        self.assertLess(feed.levels[0], .35)
        send(3.1, 0)
        send(3.2, 200)
        self.assertEqual(feed.beat_count, 2)
        self.assertEqual(brightest(3.2, "Presents"), 0)

    def test_individual_presents_and_early_frame(self):
        spec = importlib.util.spec_from_file_location("panes", path.with_name("panes.py"))
        panes = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(panes)
        groups = panes.pane_indices("presents", 150)
        points = music.positions({}, 150)
        for role, band in enumerate((13, 7, 1)):
            feed = music.MusicSync()
            bands = bytes(255 if i == band else 0 for i in range(16))
            feed.accept(music.PACKET.pack(b"00002", 0., 0., 1, bands, 0., 0.), 1.)
            frame = feed.render(music.SPECTRUM, points, 3, .98, 255, "Presents", groups)
            for i, indices in enumerate(groups):
                pixels = frame[indices[0]*3:(indices[-1]+1)*3]
                self.assertEqual(max(pixels), 255 if role == i else 5)
            tips = feed.render(music.SPECTRUM, points, 4, .98, 255, music.ICICLES)
            self.assertEqual(max(tips), 255)

    def test_tree_contiguous_fill_and_release(self):
        feed = music.MusicSync()
        # Alternate sides and reverse physical height in wire order.
        pts = tuple((band, y / 20) for y in reversed(range(21)) for band in (0, 15))
        def lit_rows(t, value):
            feed.accept(music.PACKET.pack(b"00002", 0., value, 0, bytes([value])*16, 0., 0.), t)
            frame = feed.render(music.SPECTRUM, pts, 4, t, 255, "Conservatory Tree")
            rows = [frame[i:i+8] for i in range(0, len(frame), 8)][::-1]
            self.assertTrue(all(row[:4] == row[4:] for row in rows))
            lit = [max(row) == 255 for row in rows]
            self.assertEqual(lit, sorted(lit, reverse=True))
            return sum(lit)
        self.assertEqual(lit_rows(0, 0), 0)
        self.assertEqual(lit_rows(.05, 255), 21)
        a = lit_rows(.15, 0)
        b = lit_rows(.25, 0)
        self.assertTrue(21 > a > b > 0)
        self.assertEqual(lit_rows(.65, 0), 0)


class TestFrontMusic(unittest.TestCase):
    def setUp(self):
        self.feed = music.MusicSync()
        spec = importlib.util.spec_from_file_location("panes", path.with_name("panes.py"))
        self.panes = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.panes)

    def send(self, t, band):
        bands = bytes(255 if i == band else 0 for i in range(16))
        self.feed.accept(music.PACKET.pack(b"00002", 0., 0., 0, bands, 0., 0.), t)

    def test_pane_route(self):
        stops = []
        self.send(0, 5)
        for name in music.WINDOWS:
            panes = self.panes.pane_indices(name, 210)
            points = music.front_points(name, [(1, j/210) for j in range(210)], panes)
            slots = [points[p[0]][0] for p in panes]
            stops.extend(slots)
            self.assertEqual(slots, sorted(slots, reverse=min(slots) >= 7))
            for pane in panes:
                self.assertEqual({points[j][0] for j in pane}, {points[pane[0]][0]})
                self.assertEqual(points[pane[0]][1], 0)
                self.assertEqual(points[pane[-1]][1], 1)
            frame = self.feed.render(music.SPECTRUM, points, 4, 0, 255, name, panes)
            self.assertEqual(len(frame), 840)
            self.assertEqual(frame[::4], bytes(210))
        self.assertEqual(sorted(stops), list(range(17)))

    def test_bass_direction_and_paired_bushes(self):
        def pixel(name, t):
            return self.feed.render(music.SPECTRUM, [(0, 0)], 3, t, 255, name)
        self.send(0, 1)
        self.assertEqual(pixel("Front Left Top", 0), pixel("Front Left Bottom", 0))
        self.assertGreater(max(pixel("Front Left Top", 0)), max(pixel("BackL Bush", 0)))
        self.send(.25, -1)
        self.send(.5, 2)
        self.assertLess(max(pixel("Front Left Top", .5)), max(pixel("BackL Bush", .5)))
        panes = self.panes.pane_indices("front right", 600)
        points = music.front_points("front right", [(0, 0)]*600, panes)
        self.assertEqual([points[p[0]][0] for p in panes], [1, 2])

    def test_roof_drop_tree_and_loss(self):
        self.send(0, 1)
        points = [(0, 0.), (0, 1.)]
        def roof(t):
            return self.feed.render(music.SPECTRUM, points, 3, t, 255, "Icicles")
        self.assertLess(sum(roof(0)[:3]), sum(roof(0)[3:]))
        self.assertGreater(sum(roof(.33)[:3]), sum(roof(.33)[3:]))
        tree = self.feed.render(music.SPECTRUM, points, 3, 0, 255, "Light Tree")
        self.assertGreater(sum(tree[:3]), sum(tree[3:]))
        for name in (*music.WINDOWS, *music.BUSHES, "Light Tree", "Icicles"):
            self.assertEqual(self.feed.render(music.SPECTRUM, points, 3, 2, 255, name),
                             bytes([5, 2, 1])*2)

    def window(self, name, t=0):
        panes = self.panes.pane_indices(name, 210)
        points = music.front_points(name, [(0, j/210) for j in range(210)], panes)
        frame = self.feed.render(music.SPECTRUM, points, 3, t, 255, name, panes)
        return [[tuple(frame[j*3:j*3+3]) for j in pane] for pane in panes]

    def test_physical_frequency_order(self):
        for band, expected in [
            (1, {"lounge": [0, 1], "master bedroom": [0]}),
            (3, {"lounge": [1, 2], "master bedroom": [1]}),
            (6, {"landing": [1]}),
            (9, {"bar": [1, 2], "office left": [1]}),
            (15, {"office right": [2]}),
        ]:
            self.feed = music.MusicSync()
            self.send(0, band)
            for name in music.WINDOWS:
                active = [i for i, pane in enumerate(self.window(name))
                          if any(max(pixel) > 10 for pixel in pane)]
                self.assertEqual(active, expected.get(name, []), (band, name))

    def test_cross_floor_fill_and_peak_release(self):
        self.send(0, 1)
        white = (255, 255, 255)
        self.assertEqual(self.window("master bedroom")[0][-1], white)
        self.assertNotIn(white, self.window("lounge")[0])
        self.send(.17, -1)
        self.assertEqual(self.window("master bedroom", .17)[0][-1], white)
        self.assertEqual(self.window("master bedroom", .17)[0][0], (5, 2, 1))
        self.assertGreater(self.window("lounge", .17)[0][0][1], 200)
        self.send(.65, -1)
        self.assertIn(white, self.window("lounge", .65)[0])
        self.assertNotIn(white, self.window("master bedroom", .65)[0])
        self.send(1., -1)
        self.assertNotIn(white, self.window("lounge", 1.)[0])

    def test_window_headroom_and_treble_trim(self):
        def sample(t, level):
            self.feed.accept(music.PACKET.pack(
                b"00002", 0., 0., 0, bytes([level])*16, 0., 0.), t)
            return self.feed.bar_levels

        bars = sample(0, 128)
        self.assertTrue(all(.5 < v < .65 for v in bars[:7]))
        self.assertTrue(all(.35 < v < .48 for v in bars[7:]))
        for tick in range(1, 301):
            bars = sample(tick / 25, 128)
        self.assertTrue(all(.15 < v < .35 for v in bars))
        burst = sample(20, 255)
        self.assertGreater(burst[0], .95)
        self.assertTrue(.85 < burst[-1] < .95)
        self.assertLess(max(sample(20.25, 0)), .06)


class TrackColours(unittest.TestCase):
    def test_track_changes_only(self):
        feed = music.MusicSync()
        self.assertTrue(feed.change_track("First", None))
        initial = feed.palette
        for title, artist in [("First", "A"), (" FIRST ", "a"), (None,None), ("First",None)]:
            self.assertFalse(feed.change_track(title, artist))
            self.assertEqual(feed.palette, initial)
        for title, artist in [("First","B"), ("Second","B"), ("First","A")]:
            self.assertTrue(feed.change_track(title,artist))
            self.assertNotEqual(feed.palette,initial)
            initial = feed.palette

    def test_shared_gradient_and_fixed_override(self):
        feed = music.MusicSync()
        feed.accept(music.PACKET.pack(b"00002", 0., 255., 1, bytes([255])*16, 0., 0.), 1.)
        points = [(0,0.), (0,.45), (0,1.)]
        def frame(name, panes=None):
            return feed.render(music.SPECTRUM, points, 3, 1., 255, name, panes)
        original = frame("Light Tree")
        feed.options["presents"] = "Neon"
        gifts = frame("Presents", [[0],[1],[2]])
        self.assertEqual(len({gifts[i:i+3] for i in range(0,9,3)}), 3)
        for palette in music.RAMPS:
            feed.palette = palette
            tree = frame("Conservatory Tree")
            self.assertEqual(tree, frame("Light Tree"))
            self.assertNotEqual(tree[:3],tree[3:6])
            self.assertEqual(tree[-3:],bytes([255]*3))
            self.assertEqual(gifts,frame("Presents", [[0],[1],[2]]))
        feed.options["front"] = "Classic"
        self.assertEqual(original, frame("Light Tree"))
