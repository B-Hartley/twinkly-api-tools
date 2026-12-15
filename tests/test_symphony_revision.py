"""Keep the declared Symphony revision tied to the shipped rendering sources."""
import hashlib
from pathlib import Path
import sys
import types
import unittest

ROOT = Path(__file__).resolve().parents[1] / "custom_components/twinkly_area_state"
package = types.ModuleType("_symphony_revision_tests")
package.__path__ = [str(ROOT)]
sys.modules[package.__name__] = package
from _symphony_revision_tests.symphony_revision import (
    RENDER_SOURCES, current_revision, require_current_revision, revision_status,
)


class RevisionTests(unittest.TestCase):
    def test_declared_sources_match_git_content_identifiers(self):
        for name, expected in RENDER_SOURCES.items():
            with self.subTest(source=name):
                source = (ROOT / name).read_bytes()
                header = f"blob {len(source)}\0".encode()
                self.assertEqual(hashlib.sha1(header + source, usedforsecurity=False).hexdigest(),
                                 expected, f"Update Symphony revision deliberately for {name}")

    def test_manifest_is_detached_and_malformed_manifest_is_not_current(self):
        manifest = current_revision()
        profile = {"show_revision": manifest}
        self.assertEqual(revision_status(profile), "current")
        require_current_revision(profile)
        manifest["render_sources"]["orchestra.py"] = "changed"
        self.assertEqual(revision_status(profile), "changed")
        self.assertNotEqual(current_revision()["render_sources"]["orchestra.py"], "changed")
        for bad in (None, [], {}, {"schema": 1}, dict(current_revision(), schema=True),
                    dict(current_revision(), schema=1.0)):
            self.assertEqual(revision_status({"show_revision": bad}), "changed")
        self.assertEqual(revision_status({}), "unpinned")


    def test_frozen_release_sources_are_exact_and_independent(self):
        from _symphony_revision_tests.symphony_history import (
            _V1_MANIFEST, historical_renderer, archived_renderer_status,
        )
        folder = ROOT / "symphony_releases" / "v1_0_0"
        for name, expected in _V1_MANIFEST["render_sources"].items():
            with self.subTest(source=name):
                source = (folder / name).read_bytes()
                header = f"blob {len(source)}\0".encode()
                self.assertEqual(hashlib.sha1(header + source, usedforsecurity=False).hexdigest(),
                                 expected)
        renderer = historical_renderer({"show_revision": _V1_MANIFEST})
        self.assertEqual(renderer.draft_score().duration_ms, 240000)
        from _symphony_revision_tests import symphony_preview
        self.assertIsNot(renderer, symphony_preview)
        self.assertEqual(renderer.house_timeline(), symphony_preview.house_timeline())
        self.assertEqual(archived_renderer_status({}), "unpinned")
        with self.assertRaisesRegex(ValueError, "No bundled historical renderer"):
            historical_renderer({"show_revision": {"module": "os"}})
        with self.assertRaisesRegex(ValueError, "No bundled historical renderer"):
            historical_renderer({"show_revision": dict(_V1_MANIFEST, schema=True)})
