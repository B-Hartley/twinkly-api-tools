"""Verify the first physical rehearsal cannot enable unrelated outputs."""
import ast
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1] / "custom_components/twinkly_area_state"
tree = ast.parse((ROOT / "show.py").read_text())
gate = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
            and node.name == "validate_symphony_rehearsal")
ns = {"HomeAssistantError": RuntimeError}
exec(compile(ast.Module(body=[gate], type_ignores=[]), str(ROOT / "show.py"), "exec"), ns)
validate = ns["validate_symphony_rehearsal"]


class SilentRehearsalGateTests(unittest.TestCase):
    def test_silent_and_audible_low_power(self):
        for brightness in (1, 2, 10):
            for audio in (False, True):
                validate(dict(audio=audio, brightness_pct=brightness,
                              symphony_house=False, symphony_car=False))

    def test_reject_unsafe_or_ambiguous_settings(self):
        baseline = dict(audio=False, brightness_pct=2,
                        symphony_house=False, symphony_car=False)
        for changes in (dict(audio=None), dict(audio=0),
                        dict(symphony_house=True), dict(symphony_car=True),
                        dict(brightness_pct=0), dict(brightness_pct=11),
                        dict(brightness_pct=True), dict(brightness_pct=2.5)):
            with self.subTest(changes=changes), self.assertRaises(RuntimeError):
                validate({**baseline, **changes})

    def test_missing_audio_is_not_silent(self):
        with self.assertRaises(RuntimeError):
            validate(dict(brightness_pct=2))

    def test_explicit_house_rehearsal_has_separate_cap(self):
        baseline = dict(audio=False, brightness_pct=5, symphony_house=True,
                        symphony_car=False)
        for level in (1, 10, 25):
            validate(dict(baseline, house_brightness_pct=level))
        for level in (None, 0, 26, 100, True, 2.5):
            with self.subTest(level=level), self.assertRaises(RuntimeError):
                validate(dict(baseline, house_brightness_pct=level))
        with self.assertRaises(RuntimeError):
            validate(dict(baseline, house_brightness_pct=10, symphony_car=True))


    def test_independent_headlight_advance_bounds(self):
        baseline = dict(audio=False, brightness_pct=2, symphony_car=False)
        validate(dict(baseline, guest_advance_ms=1200, farewell_advance_ms=3000))
        for key in ("guest_advance_ms", "farewell_advance_ms"):
            for value in (-1, 3001, True, 1.5, "1000", None):
                with self.subTest(key=key, value=value), self.assertRaises(RuntimeError):
                    validate(dict(baseline, **{key: value}))
        with self.assertRaises(RuntimeError):
            validate(dict(baseline, symphony_car=True, guest_advance_ms=1200))

