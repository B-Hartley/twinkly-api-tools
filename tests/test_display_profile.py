import importlib.util
import pathlib
import sys
import unittest
import types
from datetime import datetime

path = pathlib.Path(__file__).resolve().parents[1] / "custom_components/twinkly_area_state/display_profile.py"
package = types.ModuleType("_display_profile_test")
package.__path__ = [str(path.parent)]
sys.modules[package.__name__] = package
spec = importlib.util.spec_from_file_location("_display_profile_test.display_profile", path)
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)
DisplayProfile = module.DisplayProfile


class DisplayProfileTests(unittest.TestCase):
    def test_default_brightness(self):
        profile = DisplayProfile()
        for hour, minute, expected in [(5, 0, 25), (5, 30, 25), (6, 30, 62),
                                      (7, 30, 100), (12, 0, 100), (16, 0, 100),
                                      (18, 0, 75), (20, 0, 50), (22, 0, 25), (23, 59, 25)]:
            with self.subTest(hour=hour, minute=minute):
                self.assertEqual(profile.brightness(datetime(2026, 12, 3, hour, minute)), expected)

    def test_custom_profile(self):
        p = DisplayProfile(morning_start="06:00", morning_peak="08:00",
                           morning_min=10, morning_max=90)
        self.assertEqual(p.brightness(datetime(2026, 12, 3, 7)), 50)

    def test_invalid_profiles(self):
        for fields in ({"morning_start": "09:00"}, {"evening_end": "25:00"},
                       {"morning_min": 0}, {"flourish_brightness": 101},
                       {"movie_seconds": 0}, {"movies": ["Solid"]},
                       {"flourish_end": "15:00"}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                DisplayProfile(**fields)

    def test_movie_playlists(self):
        p = DisplayProfile(movies=("Movie: A", "Movie: B", "Movie: Missing"),
                           flourish_movies=("Movie: C",))
        catalogue = {"Movie: A": 1, "Movie: B": 2, "Movie: C": 3}
        self.assertEqual(p.next_movie(catalogue, "Movie: A"), "Movie: B")
        self.assertEqual(p.next_movie(catalogue, "Movie: B"), "Movie: A")
        self.assertEqual(p.next_movie(catalogue, "Movie: A", True), "Movie: C")
        self.assertIsNone(p.next_movie({}, None))
        self.assertEqual(DisplayProfile().next_movie(catalogue, "Movie: A"), "Movie: B")

    def test_flourish_window(self):
        p = DisplayProfile()
        self.assertFalse(p.permits_flourish(datetime(2026, 12, 3, 15, 59)))
        self.assertTrue(p.permits_flourish(datetime(2026, 12, 3, 16)))
        self.assertTrue(p.permits_flourish(datetime(2026, 12, 3, 20, 59)))
        self.assertFalse(p.permits_flourish(datetime(2026, 12, 3, 21)))


    def test_daylight_threshold_validation(self):
        self.assertEqual(DisplayProfile(daylight_lux=25).daylight_off_lux, 0)
        self.assertEqual(DisplayProfile(daylight_lux=25, daylight_off_lux=40).daylight_off_lux, 40)
        for value in (24, -1, True, 100001, 40.5):
            with self.subTest(value=value), self.assertRaises(ValueError):
                DisplayProfile(daylight_lux=25, daylight_off_lux=value)

    def test_display_operating_hours_and_flourish_intersection(self):
        p=DisplayProfile(morning_start="06:30",morning_peak="08:00",
                         evening_end="20:00",flourish_end="21:00")
        for hour,minute,expected in [(6,29,False),(6,30,True),(19,59,True),(20,0,False),(23,0,False)]:
            self.assertEqual(p.permits_display(datetime(2026,12,3,hour,minute)),expected)
        self.assertTrue(p.permits_flourish(datetime(2026,12,3,19,59)))
        self.assertFalse(p.permits_flourish(datetime(2026,12,3,20)))

    def test_automatic_start_is_opt_in_and_strict_boolean(self):
        self.assertFalse(DisplayProfile().auto_start)
        self.assertTrue(DisplayProfile(auto_start=True).auto_start)
        for value in ("true",1,0,None):
            with self.assertRaises(ValueError):
                DisplayProfile(auto_start=value)
