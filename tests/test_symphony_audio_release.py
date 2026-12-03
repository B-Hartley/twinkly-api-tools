"""Tests for the released soundtrack and installation validation."""
import hashlib
import importlib.util
import pathlib
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("audio_release", ROOT / "custom_components/twinkly_area_state/symphony_audio_release.py")
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)
ASSET = ROOT / "assets/symphony" / release.FILENAME
URL = "https://ha.example/local/shows/" + release.FILENAME


class ReleasedAudioTests(unittest.TestCase):
    def test_repository_asset(self):
        self.assertEqual(ASSET.stat().st_size, release.BYTES)
        with ASSET.open("rb") as stream:
            self.assertEqual(hashlib.file_digest(stream, "sha256").hexdigest(), release.SHA256)

    def test_installed_asset_and_wrong_audio(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            folder = root / "shows"
            folder.mkdir()
            target = folder / release.FILENAME
            with self.assertRaisesRegex(ValueError, "Install"):
                release.verify_installed_audio(root, URL)
            target.write_bytes(ASSET.read_bytes())
            self.assertTrue(release.verify_installed_audio(root, URL))
            with target.open("r+b") as stream:
                stream.seek(512)
                original = stream.read(1)
                stream.seek(512)
                stream.write(bytes([original[0] ^ 1]))
            with self.assertRaisesRegex(ValueError, "checksum"):
                release.verify_installed_audio(root, URL)
            target.write_bytes(b"wrong track")
            with self.assertRaisesRegex(ValueError, "size"):
                release.verify_installed_audio(root, URL)

    def test_reject_invalid_url(self):
        for url in (URL+"?x=1", URL+"#fragment",
                    "https://ha.example/media/"+release.FILENAME,
                    "https://ha.example/local/%2e%2e/"+release.FILENAME,
                    "file:///local/shows/"+release.FILENAME):
            with self.subTest(url=url), self.assertRaises(ValueError):
                release.verify_installed_audio(".", url)
