"""Guard the Home Assistant light group attribute against controller use."""
import ast
import unittest
from pathlib import Path


class LightGroupCompatibility(unittest.TestCase):
    def test_controller_binding_does_not_shadow_home_assistant_group(self):
        path = Path(__file__).resolve().parents[1] / "custom_components/twinkly_area_state/light.py"
        classes = {c.name: c for c in ast.parse(path.read_text()).body if isinstance(c, ast.ClassDef)}
        for name in ("VirtualLight", "PhysicalGroupLight", "PaneLight"):
            with self.subTest(name=name):
                attrs = [n.attr for n in ast.walk(classes[name]) if isinstance(n, ast.Attribute)
                         and isinstance(n.value, ast.Name) and n.value.id == "self"]
                self.assertNotIn("group", attrs)
                self.assertIn("twinkly_group", attrs)
