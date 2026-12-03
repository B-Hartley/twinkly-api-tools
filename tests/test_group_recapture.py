import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location(
    "group_reference", Path(__file__).resolve().parents[1] /
    "custom_components/twinkly_area_state/group_reference.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class RecaptureTests(unittest.TestCase):
    def test_targeted_recapture_preserves_backup_and_3d(self):
        old, new = {"members": [1]}, {"members": [2]}
        archives = {"groups": {"a": old, "b": {"untouched": True}},
                    "maps_3d": {"original": [1]}}
        module.recapture_reference(archives, {"a": new}, "a", True, "stamp")
        self.assertEqual(archives["groups"]["a"], new)
        self.assertEqual(archives["groups"]["b"], {"untouched": True})
        self.assertEqual(archives["group_replacement_backups"]["stamp"]["a"], old)
        self.assertEqual(archives["maps_3d"], {"original": [1]})

    def test_default_conflict_is_atomic(self):
        archives = {"groups": {"b": {"old": True}}}
        with self.assertRaisesRegex(ValueError, "differs"):
            module.recapture_reference(archives, {"a": {}, "b": {}}, None, False, "stamp")
        self.assertEqual(archives, {"groups": {"b": {"old": True}}})

    def test_untargeted_or_mismatched_overwrite_refused(self):
        for uid in (None, "b"):
            archives = {"groups": {"a": {"old": True}}}
            with self.assertRaisesRegex(ValueError, "exactly one"):
                module.recapture_reference(archives, {"a": {}}, uid, True, "stamp")
            self.assertEqual(archives, {"groups": {"a": {"old": True}}})

    def test_unchanged_reference_no_backup(self):
        archives = {"groups": {"a": {"same": True}}}
        module.recapture_reference(archives, {"a": {"same": True}}, "a", True, "stamp")
        self.assertNotIn("group_replacement_backups", archives)
