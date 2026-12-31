import importlib.util
from pathlib import Path
import unittest

MODULE = Path(__file__).resolve().parents[1] / "custom_components/twinkly_area_state/countdown.py"
spec = importlib.util.spec_from_file_location("landing_digits", MODULE)
digits = importlib.util.module_from_spec(spec)
spec.loader.exec_module(digits)


class LandingDigits(unittest.TestCase):
    def test_frames(self):
        for columns in (10, 14, 15, 21):
            for width in (3, 4):
                with self.subTest(columns=columns, width=width):
                    points = [{"x": i % columns, "y": i // columns} for i in range(210)]
                    layout = {"source": "2d", "coordinates": points}
                    frames = digits.countdown_patterns(layout, 210, width)
                    self.assertEqual(list(frames), [f"Countdown {n}" for n in range(30, 0, -1)])
                    self.assertEqual(len(set(frames.values())), 30)
                    gold = bytes((255, 190, 65)).rjust(width, b"\0")
                    for frame in frames.values():
                        self.assertEqual(len(frame), 210 * width)
                        pixels = [frame[i:i+width] for i in range(0, len(frame), width)]
                        self.assertEqual(set(pixels), {bytes(width), gold})
                    for n in range(10, 31):
                        frame = frames[f"Countdown {n}"]
                        for side in (0, 1):
                            self.assertTrue(any(frame[i*width+width-1] for i, p in enumerate(points)
                                                if (2*p["x"] >= columns-1) == side))
                    layout["coordinates"] = points[::-1]
                    reversed_frames = digits.countdown_patterns(layout, 210, width)
                    for name, frame in frames.items():
                        self.assertEqual(reversed_frames[name], b"".join(
                            frame[i:i+width] for i in range(209*width, -1, -width)))
