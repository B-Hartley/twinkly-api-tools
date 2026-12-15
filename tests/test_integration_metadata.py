"""Validate the metadata Home Assistant reads when exposing integration actions."""
from pathlib import Path
import unittest
import json

import yaml

ROOT = Path(__file__).resolve().parents[1] / "custom_components/twinkly_area_state"


class ServiceMetadataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.services = yaml.safe_load((ROOT / "services.yaml").read_text(encoding="utf-8"))

    def test_every_action_has_a_documented_reference(self):
        reference = (ROOT.parents[1] / "docs/ACTIONS.md").read_text(encoding="utf-8")
        for action in self.services:
            self.assertIn(f"| `{action}` |", reference)

    def test_setup_fields_have_english_help(self):
        strings = json.loads((ROOT / "strings.json").read_text())
        self.assertEqual(strings, json.loads((ROOT / "translations/en.json").read_text()))
        for section in ("config", "options"):
            for step in strings[section]["step"].values():
                self.assertEqual(set(step.get("data", {})), set(step.get("data_description", {})))

    def test_action_and_field_definitions_are_mappings(self):
        self.assertIsInstance(self.services, dict)
        for name, service in self.services.items():
            with self.subTest(service=name):
                self.assertIsInstance(service, dict)
                self.assertIsInstance(service["name"], str)
                self.assertIsInstance(service["description"], str)
                self.assertIsInstance(service.get("fields", {}), dict)
                for field in service.get("fields", {}).values():
                    self.assertIsInstance(field, dict)
                    self.assertIsInstance(field.get("selector", {}), dict)

    def test_clear_override_requires_exact_display_without_profile_changes(self):
        service=self.services["clear_brightness_override"]
        self.assertEqual(set(service["fields"]),{"entity_id"})
        field=service["fields"]["entity_id"]
        self.assertTrue(field["required"])
        self.assertEqual(field["selector"],{"entity":{"domain":"light"}})
        source=(ROOT / "__init__.py").read_text(encoding="utf-8")
        self.assertIn('"clear_brightness_override": scheduler.clear_brightness_override',source)
        unload=source.split("async def async_unload_entry",1)[1]
        self.assertNotIn("hass.services.async_remove", unload)

    def test_overwrite_option_belongs_to_group_capture_not_countdown_stop(self):
        overwrite = self.services["capture_groups"]["fields"]["overwrite"]
        self.assertIs(overwrite["default"], False)
        self.assertEqual(overwrite["selector"], {"boolean": {}})
        self.assertNotIn("overwrite", self.services["stop_countdown_test"].get("fields", {}))


if __name__ == "__main__":
    unittest.main()
