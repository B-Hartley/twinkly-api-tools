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
