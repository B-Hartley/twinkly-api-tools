import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

spec = importlib.util.spec_from_file_location("effect_cache", Path(__file__).resolve().parents[1] / "custom_components/twinkly_area_state/effect_cache.py")
cache = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cache)


class PrivateEffects(unittest.TestCase):
    def test_migration(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            old = root / "www" / cache.NAME
            new = root / cache.NAME
            old.mkdir(parents=True)
            ident = "00000000-0000-0000-0000-000000000001"
            name = ident + ".json"
            (old / "index.json").write_text(json.dumps({"version": 1, "effects": [{"id": ident, "file": name}]}))
            (old / name).write_text('{"rgb":"abc"}')
            link = old / "other"
            link.symlink_to(old / name)
            with self.assertLogs("effect_cache"):
                cache.migrate(root)
            self.assertTrue(old.exists())
            link.unlink()
            cache.migrate(root)
            cache.migrate(root)
            self.assertFalse(old.exists())
            self.assertEqual(cache.read_asset(new, name), {"rgb": "abc"})
            for bad in ("../index.json", "/etc/passwd", "note.json"):
                with self.assertRaises(ValueError):
                    cache.read_asset(new, bad)
            (new / name).unlink()
            (new / name).symlink_to(new / "index.json")
            with self.assertRaises(ValueError):
                cache.read_asset(new, name)
