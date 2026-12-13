"""Tests for the released soundtrack and installation validation."""
import hashlib
import importlib.util
import pathlib
import tempfile
import unittest
from unittest.mock import patch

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


    def test_readiness_does_not_check_without_a_base_url(self):
        with patch.object(release, "verify_installed_audio") as verify:
            result = release.installed_audio_diagnostics(".", "  ")
            self.assertEqual(result["status"], "not_checked")
            self.assertIn("Prepare", result["reason"])
            verify.assert_not_called()

    def test_readiness_distinguishes_missing_wrong_and_verified_file(self):
        base = URL.rsplit("/", 1)[0]
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            folder = root / "shows"
            folder.mkdir()
            target = folder / release.FILENAME
            missing = release.installed_audio_diagnostics(root, base)
            self.assertEqual(missing["status"], "invalid")
            self.assertIn("Install", missing["reason"])
            target.write_bytes(b"wrong track")
            wrong = release.installed_audio_diagnostics(root, base)
            self.assertEqual(wrong["status"], "invalid")
            self.assertIn("size", wrong["reason"])
            target.write_bytes(ASSET.read_bytes())
            self.assertEqual(release.installed_audio_diagnostics(root, base+"/"),
                             {"status": "verified", "reason": None})
            with target.open("r+b") as stream:
                original = stream.read(1)
                stream.seek(0)
                stream.write(bytes([original[0] ^ 1]))
            corrupt = release.installed_audio_diagnostics(root, base)
            self.assertEqual(corrupt["status"], "invalid")
            self.assertIn("checksum", corrupt["reason"])

    def test_readiness_invalid_url_and_storage_error_are_reported(self):
        self.assertEqual(release.installed_audio_diagnostics(".", "file:///local/shows")["status"], "invalid")
        with patch.object(release, "verify_installed_audio", side_effect=OSError("private path")):
            result = release.installed_audio_diagnostics(".", "https://ha.example/local/shows")
            self.assertEqual(result, {"status": "invalid", "reason": "Cannot read the installed soundtrack"})
