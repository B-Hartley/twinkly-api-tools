"""Tests for the released soundtrack and installation validation."""
import ast
import asyncio
import hashlib
import importlib.util
import pathlib
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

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


class PreflightReadinessTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        source = ROOT / "custom_components/twinkly_area_state/show_preview.py"
        tree = ast.parse(source.read_text(encoding="utf-8"))
        node = next(n for n in tree.body if isinstance(n, ast.AsyncFunctionDef)
                    and n.name == "websocket_symphony_preflight")
        node.decorator_list = []

        class StripImports(ast.NodeTransformer):
            def visit_ImportFrom(self, node):
                return None

        node = StripImports().visit(node)
        self.audio = Mock(return_value={"status": "verified", "reason": None})
        namespace = {"DOMAIN": "twinkly_area_state", "HomeAssistantError": RuntimeError,
                     "build_timeline": lambda plan: ([], 240),
                     "preview_context": lambda hass, **kw: {"show": self.show},
                     "installed_audio_diagnostics": self.audio}
        exec(compile(ast.Module(body=[node], type_ignores=[]),
                     str(source), "exec"), namespace)
        self.handler = namespace["websocket_symphony_preflight"]
        score = SimpleNamespace(season=SimpleNamespace(
            controllers={"controller": SimpleNamespace(count=4)}), skipped=[])
        self.plan = {"targets": ["front"], "speaker": "media_player.test",
                     "soundtrack": {"available": True, "duration": 240},
                     "_prepared_orchestra": score,
                     "_season_identity": ("Christmas_2027", 3, "map", "physical")}
        self.show = SimpleNamespace(_lifecycle_lock=asyncio.Lock(), guard=Mock(),
                                    task=None, _symphony_plan=AsyncMock(return_value=self.plan))
        self.speaker = SimpleNamespace(state="idle", attributes={})
        self.hass = SimpleNamespace(
            states={"media_player.test": self.speaker},
            config=SimpleNamespace(path=lambda name: "/config/" + name),
            async_add_executor_job=AsyncMock(side_effect=lambda fn, *args: fn(*args)))
        self.connection = SimpleNamespace(send_result=Mock(), send_error=Mock())

    async def check(self, **options):
        self.connection.send_result.reset_mock()
        await self.handler(self.hass, self.connection, {
            "id": 1, "include_house": False, "include_car": False, **options})
        self.connection.send_error.assert_not_called()
        return self.connection.send_result.call_args.args[1]

    async def test_verified_audio_reports_active_revision_and_eligible_rehearsal(self):
        result = await self.check(audio_base="https://ha.example/local/shows")
        self.assertEqual(result["active_season"], "Christmas_2027")
        self.assertEqual(result["season_revision"], 3)
        self.assertTrue(result["audible_rehearsal_available"])
        self.assertFalse(result["live_released"])
        self.audio.assert_called_once_with("/config/www", "https://ha.example/local/shows")

    async def test_unverified_audio_does_not_block_silent_rehearsal(self):
        for status in ("not_checked", "invalid"):
            self.audio.return_value = {"status": status, "reason": "Not verified"}
            result = await self.check()
            self.assertFalse(result["audible_rehearsal_available"])
            self.assertTrue(result["silent_rehearsal_available"])
            self.assertEqual(result["installed_audio"]["status"], status)

    async def test_readiness_honours_reviewed_output_and_house_selection(self):
        output = self.plan["_output_profile"] = dict(
            brightness_pct=4, symphony_house=False, audio=True, volume=0.1, offset_ms=0)
        result = await self.check()
        self.assertEqual(result["output_profile"], output)
        self.assertFalse(result["silent_rehearsal_available"])
        self.assertTrue(result["audible_rehearsal_available"])
        self.plan["_output_profile"] = dict(brightness_pct=4, symphony_house=False, audio=False)
        result = await self.check()
        self.assertTrue(result["silent_rehearsal_available"])
        self.assertFalse(result["audible_rehearsal_available"])
        self.plan["_output_profile"].update(symphony_house=True, house_brightness_pct=5)
        result = await self.check()
        self.assertFalse(result["silent_rehearsal_available"])
        self.assertFalse(result["audible_rehearsal_available"])

    async def test_verified_file_does_not_override_speaker_or_release_gate(self):
        for attributes in ({"is_volume_muted": True}, {"group_members": ["a", "b"]}):
            self.speaker.attributes = attributes
            self.assertFalse((await self.check())["audible_rehearsal_available"])
        self.speaker.attributes = {}
        self.speaker.state = "playing"
        self.assertFalse((await self.check())["audible_rehearsal_available"])
        self.speaker.state = "idle"
        self.plan["soundtrack"]["available"] = False
        self.assertFalse((await self.check())["audible_rehearsal_available"])
