"""Offline season editing and show ownership tests; no HA or device traffic."""
import ast
import asyncio
import base64
import copy
import hashlib
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import AsyncMock, Mock, patch

ROOT = Path(__file__).resolve().parents[1] / "custom_components/twinkly_area_state"
package = types.ModuleType("_orchestra_season_tests")
package.__path__ = [str(ROOT)]
sys.modules[package.__name__] = package
storage = types.ModuleType("homeassistant.helpers.storage")
storage.Store = object
with patch.dict(sys.modules, {"homeassistant.helpers.storage": storage}):
    # patch.dict restores sys.modules on exit. Keep the actual modules used
    # by the library so later patches cannot target a second import.
    from _orchestra_season_tests import orchestra_seasons, symphony_revision
    from _orchestra_season_tests.orchestra_seasons import SeasonLibrary, render_archived_preview
    from _orchestra_season_tests.symphony import draft_score
    from _orchestra_season_tests.symphony_revision import current_revision
    from _orchestra_season_tests.symphony_history import soundtrack_chunk, AUDIO_CHUNK_BYTES
    from _orchestra_season_tests.symphony_output import approved_output


class Store:
    def __init__(self):
        self.data = None
        self.saves = 0

    async def async_load(self):
        return copy.deepcopy(self.data)

    async def async_save(self, data):
        self.data = copy.deepcopy(data)
        self.saves += 1


class SeasonLifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.geometry = {
            "maps": {"fixture": {"source": "2d", "count": 4,
                                  "points": [(0, 0), (0, 1), (1, 0), (1, 1)]}},
            "aliases": {},
        }
        self.roles = {track.role: "fixture" for track in draft_score().tracks}
        self.show = types.SimpleNamespace(
            _lifecycle_lock=asyncio.Lock(), guard=Mock(), prepared=None,
            task=None, status="idle")
        self.ctx = {"store": Store(), "show": self.show}
        self.library = SeasonLibrary.__new__(SeasonLibrary)
        self.library.ctx = self.ctx
        self.library.store = Store()
        self.library.lock = asyncio.Lock()
        # Physical topology validation has its own tests; hold it stable here.
        self.library._physical = Mock(return_value="test-physical-fingerprint")
        self.ctx["orchestra_seasons"] = self.library
        await self.library.save("season", self.roles, self.geometry)
        await self.library.review("season", self.geometry, 1)
        await self.library.activate("season", self.geometry, 1)

        self.hass = types.SimpleNamespace(
            async_add_executor_job=AsyncMock(side_effect=lambda func, *args: func(*args)))
        self.connection = types.SimpleNamespace(send_result=Mock(), send_error=Mock())
        self.ctx["entry_id"] = "entry"
        namespace = {
            "preview_context": lambda hass: self.ctx,
            "DOMAIN": "twinkly_area_state", "SeasonLibrary": SeasonLibrary,
            "render_archived_preview": render_archived_preview,
            "soundtrack_chunk": soundtrack_chunk,
            "HomeAssistantError": RuntimeError,
            "preview_targets": lambda: set(),
            "loaded_preview_data": lambda ctx, archive, required: self.geometry,
            "preview_geometry": lambda ctx, archive: self.geometry,
        }
        tree = ast.parse((ROOT / "show_preview.py").read_text())
        handler = next(node for node in tree.body
                       if isinstance(node, ast.AsyncFunctionDef)
                       and node.name == "websocket_orchestra_seasons")
        handler.decorator_list = []
        handler.body = [node for node in handler.body
                        if not isinstance(node, (ast.Import, ast.ImportFrom))]
        exec(compile(ast.Module(body=[handler], type_ignores=[]),
                     str(ROOT / "show_preview.py"), "exec"), namespace)
        self.handler = namespace["websocket_orchestra_seasons"]

    async def call(self, action):
        await self.handler(self.hass, self.connection, {
            "id": 1, "action": action, "name": "season",
            "revision": 1, "roles": self.roles,
        })

    async def test_mutations_reject_preparing_ready_running_and_stopping(self):
        before = await self.library.list()
        stored_before = copy.deepcopy(self.library.store.data)
        for status in ("preparing", "ready", "starting", "running", "stopping"):
            for action in ("save", "review", "activate"):
                with self.subTest(status=status, action=action):
                    self.library.store.data = copy.deepcopy(stored_before)
                    self.show.status = status
                    self.show.prepared = {} if status == "ready" else None
                    self.show.task = Mock(done=lambda: False) if status == "running" else None
                    self.connection.send_result.reset_mock()
                    self.connection.send_error.reset_mock()
                    await self.call(action)
                    self.connection.send_result.assert_not_called()
                    self.connection.send_error.assert_called_once()
                    self.assertEqual(await self.library.list(), before)

    async def test_task_and_prepared_ownership_apply_even_before_status_update(self):
        before = await self.library.list()
        stored_before = copy.deepcopy(self.library.store.data)
        for prepared, task in (({}, None), (None, Mock(done=lambda: False))):
            with self.subTest(prepared=prepared is not None):
                self.library.store.data = copy.deepcopy(stored_before)
                self.show.prepared, self.show.task = prepared, task
                self.connection.send_error.reset_mock()
                await self.call("save")
                self.connection.send_error.assert_called_once()
        self.assertEqual((await self.library.list())["active"], "season")

    async def test_waiting_mutation_rechecks_ownership_after_prepare_takes_lock(self):
        before = await self.library.list()
        await self.show._lifecycle_lock.acquire()
        mutation = asyncio.create_task(self.call("save"))
        try:
            await asyncio.sleep(0)
            self.assertFalse(mutation.done(), "Season save must wait for preparation")
            self.show.prepared = {}
            self.show.status = "ready"
        finally:
            self.show._lifecycle_lock.release()
            await mutation
        self.connection.send_error.assert_called_once()
        self.assertEqual(await self.library.list(), before)

    async def test_mutation_holds_lifecycle_lock_through_storage_write(self):
        entered, release = asyncio.Event(), asyncio.Event()
        original = self.library.store.async_save

        async def slow_save(data):
            entered.set()
            await release.wait()
            await original(data)

        self.library.store.async_save = slow_save
        mutation = asyncio.create_task(self.call("save"))
        try:
            await asyncio.wait_for(entered.wait(), 1)
            self.assertTrue(self.show._lifecycle_lock.locked())
            prepare = asyncio.create_task(self.show._lifecycle_lock.acquire())
            await asyncio.sleep(0)
            self.assertFalse(prepare.done(), "Prepare must wait for season persistence")
        finally:
            release.set()
            await mutation
        await prepare
        self.show._lifecycle_lock.release()
        self.connection.send_result.assert_called_once()
        saved = await self.library.list()
        self.assertEqual(saved["profiles"]["season"]["revision"], 2)
        self.assertIsNone(saved["active"])

    async def test_idle_mutations_still_work_and_finished_task_does_not_block(self):
        self.show.task = Mock(done=lambda: True)
        for action in ("review", "activate", "save"):
            self.connection.send_result.reset_mock()
            await self.call(action)
            self.connection.send_result.assert_called_once()
        self.connection.send_error.assert_not_called()
        self.assertEqual(self.show.guard.call_count, 3)

    async def test_finished_or_failed_show_must_release_retained_resources(self):
        before = await self.library.list()
        stored_before = copy.deepcopy(self.library.store.data)
        self.show.task = Mock(done=lambda: True)
        for status in ("finished", "error"):
            for owner in ("lights", "house_lights", "audio"):
                for action in ("save", "review", "activate"):
                    with self.subTest(status=status, owner=owner, action=action):
                        self.library.store.data = copy.deepcopy(stored_before)
                        self.show.status = status
                        self.show.lights = types.SimpleNamespace(_owned=set())
                        self.show.house_lights = types.SimpleNamespace(_owned=set())
                        self.show._pending_audio_cleanup = None
                        if owner == "audio":
                            self.show._pending_audio_cleanup = {"speaker": "media_player.test"}
                        else:
                            getattr(self.show, owner)._owned.add("retained-resource")
                        self.connection.send_result.reset_mock()
                        self.connection.send_error.reset_mock()
                        await self.call(action)
                        self.connection.send_result.assert_not_called()
                        self.connection.send_error.assert_called_once()
                        self.assertEqual(await self.library.list(), before)

    async def test_released_completed_session_can_change_seasons(self):
        self.show.task = Mock(done=lambda: True)
        self.show.lights = types.SimpleNamespace(_owned=set())
        self.show.house_lights = types.SimpleNamespace(_owned=set())
        self.show._pending_audio_cleanup = None
        for status in ("finished", "error"):
            self.show.status = status
            self.connection.send_result.reset_mock()
            await self.call("activate")
            self.connection.send_result.assert_called_once()
        self.connection.send_error.assert_not_called()

    async def test_maintenance_or_mapping_guard_blocks_storage_change(self):
        before = await self.library.list()
        self.show.guard.side_effect = RuntimeError("Mapping is in progress")
        await self.call("save")
        self.connection.send_error.assert_called_once_with(1, "season_error", "Mapping is in progress")
        self.assertEqual(await self.library.list(), before)

    async def test_list_remains_available_during_owned_show(self):
        self.show.status = "running"
        self.show.task = Mock(done=lambda: False)
        self.show.guard.side_effect = AssertionError("Listing must stay read-only")
        await self.show._lifecycle_lock.acquire()
        try:
            await self.call("list")
        finally:
            self.show._lifecycle_lock.release()
        self.connection.send_result.assert_called_once_with(1, await self.library.list())
        self.connection.send_error.assert_not_called()

    async def test_mutation_rejects_incomplete_setup(self):
        del self.ctx["show"]
        before = await self.library.list()
        await self.call("save")
        self.connection.send_error.assert_called_once()
        self.assertEqual(await self.library.list(), before)


    async def test_assessment_matches_reviewed_active_profile_without_saving(self):
        before = await self.library.list()
        saves = self.library.store.saves
        await self.call("assess")
        self.connection.send_error.assert_not_called()
        report = self.connection.send_result.call_args.args[1]
        self.assertEqual(report["status"], "matches_reviewed")
        self.assertTrue(report["active"])
        self.assertTrue(report["geometry_matches"])
        self.assertTrue(report["physical_matches"])
        self.assertEqual(report["mapped_leds"], 4)
        self.assertEqual(await self.library.list(), before)
        self.assertEqual(self.library.store.saves, saves)

    async def test_assessment_detects_changed_geometry_and_physical_binding(self):
        self.geometry["maps"]["fixture"]["points"] = [(0, 0), (0, 1), (2, 0), (2, 1)]
        self.library._physical.return_value = "changed"
        report = await self.library.assess("season", self.geometry, 1)
        self.assertEqual(report["status"], "changed")
        self.assertFalse(report["geometry_matches"])
        self.assertFalse(report["physical_matches"])
        self.assertEqual((await self.library.list())["active"], "season")

    async def test_assessment_reports_missing_or_incomplete_fixture(self):
        self.geometry["maps"]["fixture"]["source"] = "3d-projection"
        report = await self.library.assess("season", self.geometry, 1)
        self.assertEqual(report["status"], "blocked")
        self.assertTrue(all(r["status"] == "map_missing"
                            for r in report["roles"] if r["fixture"]))
        self.geometry["maps"].clear()
        report = await self.library.assess("season", self.geometry, 1)
        self.assertEqual(report["status"], "blocked")
        self.assertTrue(all(r["status"] == "fixture_missing"
                            for r in report["roles"] if r["fixture"]))

    async def test_assessment_detects_new_overlap_between_saved_selections(self):
        self.geometry["maps"]["other"] = copy.deepcopy(self.geometry["maps"]["fixture"])
        self.geometry["aliases"]["combined"] = ["other"]
        bindings = dict(self.roles)
        bindings["kick"] = "combined"
        await self.library.save("new_season", bindings, self.geometry)
        self.geometry["aliases"]["combined"] = ["fixture", "other"]
        report = await self.library.assess("new_season", self.geometry, 1)
        self.assertEqual(report["status"], "blocked")
        self.assertEqual(next(r for r in report["roles"] if r["role"] == "kick")["status"], "overlap")
        self.assertEqual(next(r for r in report["roles"] if r["role"] == "snare")["status"], "overlap")
        self.assertEqual((await self.library.list())["active"], "season")

    async def test_new_draft_assessment_does_not_activate_or_review(self):
        await self.library.save("new_season", self.roles, self.geometry)
        report = await self.library.assess("new_season", self.geometry, 1)
        self.assertEqual(report["status"], "needs_review")
        self.assertFalse(report["reviewed"])
        self.assertFalse(report["active"])
        self.assertEqual((await self.library.list())["active"], "season")

    async def test_assessment_requires_current_revision(self):
        with self.assertRaisesRegex(ValueError, "reload"):
            await self.library.assess("season", self.geometry, 2)


    async def test_archive_survives_new_season_geometry_and_is_not_in_listing(self):
        first = await self.library.archived_profile("season", 1)
        original = render_archived_preview(first, 180, 1, 0.5)
        self.geometry["maps"]["fixture"]["points"] = [(0, 0), (0, 1), (2, 0), (2, 1)]
        await self.library.save("next_season", self.roles, self.geometry)
        old = await self.library.archived_profile("season", 1)
        new = await self.library.archived_profile("next_season", 1)
        self.assertEqual(render_archived_preview(old, 180, 1, 0.5), original)
        self.assertNotEqual(render_archived_preview(new, 180, 1, 0.5)["points"], original["points"])
        listing = await self.library.list()
        self.assertEqual(listing["active"], "season")
        for profile in listing["profiles"].values():
            self.assertTrue(profile["archive_available"])
            self.assertNotIn("preview_geometry", profile)

    async def test_legacy_archive_backfill_preserves_approval_and_revision(self):
        self.library.store.data["profiles"]["season"].pop("preview_geometry")
        before = await self.library.list()
        result = await self.library.archive("season", self.geometry, 1)
        self.assertTrue(result["archive_available"])
        self.assertTrue(result["reviewed"])
        self.assertEqual(result["revision"], 1)
        self.assertEqual((await self.library.list())["active"], before["active"])
        saves = self.library.store.saves
        await self.library.archive("season", self.geometry, 1)
        self.assertEqual(self.library.store.saves, saves)

    async def test_legacy_archive_refuses_changed_geometry_or_physical_binding(self):
        self.library.store.data["profiles"]["season"].pop("preview_geometry")
        before = copy.deepcopy(self.library.store.data)
        changed = copy.deepcopy(self.geometry)
        changed["maps"]["fixture"]["points"][0] = (0.1, 0.1)
        with self.assertRaisesRegex(ValueError, "Geometry changed"):
            await self.library.archive("season", changed, 1)
        self.library._physical.return_value = "changed"
        with self.assertRaisesRegex(ValueError, "Physical mapping changed"):
            await self.library.archive("season", self.geometry, 1)
        self.assertEqual(self.library.store.data, before)

    async def test_archive_revision_and_fingerprint_are_checked(self):
        with self.assertRaisesRegex(ValueError, "Profile changed"):
            await self.library.archived_profile("season", 2)
        profile = await self.library.archived_profile("season", 1)
        profile["preview_geometry"]["maps"]["fixture"]["points"][0] = [0.1, 0.1]
        with self.assertRaisesRegex(ValueError, "fingerprint"):
            render_archived_preview(profile, 0, 1, 0.5)

    async def test_archived_preview_does_not_acquire_live_show_or_read_current_maps(self):
        self.show.status = "running"
        self.show.task = Mock(done=lambda: False)
        self.show.guard.side_effect = AssertionError("Preview must not guard live output")
        self.geometry.clear()
        before = copy.deepcopy(self.library.store.data)
        await self.show._lifecycle_lock.acquire()
        try:
            await self.handler(self.hass, self.connection, {
                "id": 1, "action": "preview", "name": "season", "revision": 1,
                "start_frame": 0, "count": 1, "brightness": 0.5})
        finally:
            self.show._lifecycle_lock.release()
        self.connection.send_error.assert_not_called()
        report = self.connection.send_result.call_args.args[1]
        self.assertEqual(report["season_name"], "season")
        self.assertEqual(report["season_revision"], 1)
        self.assertEqual(report["role_bindings"]["kick"], {"fixture":"fixture","leaves":["fixture"]})
        self.assertEqual(len(report["frames"]), 1)
        self.assertEqual(self.library.store.data, before)


    async def test_show_revision_pinning_and_mismatch_are_read_only(self):
        stored = self.library.store.data["profiles"]["season"]
        self.assertEqual(stored["show_revision"], current_revision())
        stored["show_revision"]["soundtrack"]["sha256"] = "different"
        before = copy.deepcopy(self.library.store.data)
        listing = await self.library.list()
        self.assertEqual(listing["profiles"]["season"]["revision_status"], "changed")
        report = await self.library.assess("season", self.geometry, 1)
        self.assertEqual(report["status"], "changed")
        self.assertTrue(report["geometry_matches"])
        self.assertEqual(report["revision_status"], "changed")
        archived = await self.library.archived_profile("season", 1)
        with self.assertRaisesRegex(ValueError, "show revision changed"):
            render_archived_preview(archived, 0, 1, 0.5)
        for operation in (self.library.review, self.library.activate):
            with self.assertRaisesRegex(ValueError, "show revision changed"):
                await operation("season", self.geometry, 1)
        self.assertEqual(self.library.store.data, before)

    async def test_legacy_preview_is_labelled_and_requires_explicit_new_draft(self):
        del self.library.store.data["profiles"]["season"]["show_revision"]
        old = await self.library.archived_profile("season", 1)
        self.assertIn("unpinned", render_archived_preview(old, 0, 1, 0.5)["fidelity"])
        self.assertEqual((await self.library.list())["profiles"]["season"]["revision_status"],
                         "unpinned")
        for operation in (self.library.review, self.library.activate):
            with self.assertRaisesRegex(ValueError, "unpinned"):
                await operation("season", self.geometry, 1)
        self.assertNotIn("show_revision", self.library.store.data["profiles"]["season"])
        draft = await self.library.save("new_season", self.roles, self.geometry)
        self.assertFalse(draft["reviewed"])
        self.assertEqual(draft["revision_status"], "current")
        await self.library.review("new_season", self.geometry, 1)
        await self.library.activate("new_season", self.geometry, 1)
        self.assertEqual((await self.library.list())["active"], "new_season")
        self.assertNotIn("show_revision", self.library.store.data["profiles"]["season"])


    async def test_same_season_save_retains_exact_previous_revision(self):
        first = await self.library.archived_profile("season", 1)
        original = render_archived_preview(first, 180, 1, 0.5)
        self.geometry["maps"]["fixture"]["points"] = [(0, 0), (0, 1), (2, 0), (2, 1)]
        draft = await self.library.save("season", self.roles, self.geometry, 1)
        self.assertEqual(draft["revision"], 2)
        self.assertFalse(draft["reviewed"])
        self.assertEqual(await self.library.archived_profile("season", 1), first)
        new = await self.library.archived_profile("season", 2)
        self.assertEqual(render_archived_preview(first, 180, 1, 0.5), original)
        self.assertNotEqual(render_archived_preview(new, 180, 1, 0.5)["points"],
                            original["points"])
        listing = await self.library.list()
        self.assertIsNone(listing["active"])
        self.assertEqual(listing["profiles"]["season"]["revision"], 2)
        earlier = listing["history"]["season"][0]
        self.assertEqual(earlier["revision"], 1)
        self.assertTrue(earlier["reviewed"])
        self.assertEqual(earlier["show_revision"], first["show_revision"])
        self.assertNotIn("preview_geometry", earlier)
        before = copy.deepcopy(self.library.store.data)
        for operation in (self.library.review, self.library.activate, self.library.archive):
            with self.assertRaises(ValueError):
                await operation("season", self.geometry, 1)
        with self.assertRaisesRegex(ValueError, "Profile changed"):
            await self.library.save("season", self.roles, self.geometry, 1)
        self.assertEqual(self.library.store.data, before)

    async def test_history_retention_limit_refuses_save_without_pruning(self):
        before = copy.deepcopy(self.library.store.data)
        saves = self.library.store.saves
        with patch("_orchestra_season_tests.orchestra_seasons.MAX_HISTORICAL_REVISIONS", 0):
            with self.assertRaisesRegex(ValueError, "history limit reached"):
                await self.library.save("season", self.roles, self.geometry, 1)
        self.assertEqual(self.library.store.data, before)
        self.assertEqual(self.library.store.saves, saves)
        self.assertEqual((await self.library.list())["active"], "season")

    async def test_historical_revision_preview_is_read_only_during_show(self):
        await self.library.save("season", self.roles, self.geometry, 1)
        self.show.status = "running"
        self.show.guard.side_effect = AssertionError("No live guard on archived preview")
        self.geometry.clear()
        before = copy.deepcopy(self.library.store.data)
        await self.handler(self.hass, self.connection, {
            "id": 1, "action": "preview", "name": "season", "revision": 1,
            "start_frame": 0, "count": 1, "brightness": 0.5})
        self.connection.send_error.assert_not_called()
        self.assertEqual(self.connection.send_result.call_args.args[1]["season_revision"], 1)
        self.assertEqual(self.library.store.data, before)

    async def test_multiple_previous_drafts_and_legacy_maps_are_preserved(self):
        legacy = self.library.store.data["profiles"]["season"]
        legacy.pop("show_revision")
        legacy.pop("preview_geometry")
        await self.library.save("season", self.roles, self.geometry, 1)
        await self.library.save("season", self.roles, self.geometry, 2)
        history = (await self.library.list())["history"]["season"]
        self.assertEqual([item["revision"] for item in history], [2, 1])
        self.assertFalse(history[1]["archive_available"])
        self.assertEqual(history[1]["revision_status"], "unpinned")
        with self.assertRaisesRegex(ValueError, "No saved geometry"):
            await self.library.archived_profile("season", 1)
        self.assertEqual((await self.library.archived_profile("season", 2))["revision"], 2)


    async def test_frozen_historical_renderer_preserves_frames_when_current_release_changes(self):
        profile = await self.library.archived_profile("season", 1)
        expected = render_archived_preview(profile, 2850, 2, 0.5)
        with patch.object(symphony_revision, "SCORE_VERSION", "future"):
            self.assertNotEqual(profile["show_revision"], current_revision())
            self.assertEqual(orchestra_seasons.archived_renderer_status(profile), "historical")
            with patch.object(orchestra_seasons, "compile_preview",
                       side_effect=AssertionError("Historical preview used current compiler")), \
                    patch.object(orchestra_seasons, "preview_chunk",
                          side_effect=AssertionError("Historical preview used current renderer")):
                result = render_archived_preview(profile, 2850, 2, 0.5)
            for key in ("frames", "points", "leaves", "acts", "house_timeline",
                        "countdown_markers", "fps", "duration_ms"):
                self.assertEqual(result[key], expected[key], key)
            self.assertEqual(result["revision_status"], "changed")
            self.assertEqual(result["preview_status"], "historical")
            self.assertIn("historical renderer", result["fidelity"])
            summary = (await self.library.list())["profiles"]["season"]
            self.assertEqual(summary["revision_status"], "changed")
            self.assertEqual(summary["preview_status"], "historical")
            for operation in (self.library.review, self.library.activate):
                with self.assertRaisesRegex(ValueError, "show revision changed"):
                    await operation("season", self.geometry, 1)
            profile["preview_geometry"]["maps"]["fixture"]["points"][0] = [0.1, 0.1]
            with self.assertRaisesRegex(ValueError, "fingerprint"):
                render_archived_preview(profile, 0, 1, 0.5)

    async def test_unrecognized_historical_manifest_cannot_select_a_renderer(self):
        profile = await self.library.archived_profile("season", 1)
        profile["show_revision"]["render_sources"]["orchestra.py"] = "untrusted"
        with self.assertRaisesRegex(ValueError, "show revision changed"):
            render_archived_preview(profile, 0, 1, 0.5)

    async def test_review_confirms_output_and_retains_it_only_for_that_revision(self):
        output = dict(brightness_pct=5, symphony_house=True, house_brightness_pct=12,
                      audio=True, volume=0.1, offset_ms=-125)
        async def request(action, **params):
            self.connection.send_result.reset_mock()
            self.connection.send_error.reset_mock()
            await self.handler(self.hass, self.connection, dict(
                id=1, action=action, name="new", roles=self.roles, **params))

        await request("save", output_profile=output)
        self.connection.send_error.assert_not_called()
        draft = self.connection.send_result.call_args.args[1]
        self.assertEqual(draft["output_profile"], output)
        self.assertNotIn("output_approval", draft)
        for supplied in ({}, {"output_profile": dict(output, volume=0.2)}):
            await request("review", revision=1, **supplied)
            self.connection.send_error.assert_called_once()
            self.assertFalse((await self.library.list())["profiles"]["new"]["reviewed"])
        await request("review", revision=1, output_profile=output)
        self.connection.send_error.assert_not_called()
        reviewed = self.connection.send_result.call_args.args[1]
        self.assertEqual(approved_output("new", reviewed), output)
        await request("activate", revision=1)
        self.connection.send_error.assert_not_called()
        self.assertEqual((await self.library.list())["active"], "new")
        await request("save", revision=1)
        saved = await self.library.list()
        self.assertIsNone(approved_output("new", saved["profiles"]["new"]))
        self.assertEqual(approved_output("new", saved["history"]["new"][0]), output)
        self.assertFalse(saved["profiles"]["new"]["reviewed"])
        self.assertIsNone(saved["active"])

    async def test_output_approval_cannot_follow_edited_settings_or_other_season(self):
        output = dict(brightness_pct=3, symphony_house=False, audio=False)
        await self.library.save("new", self.roles, self.geometry, output_profile=output)
        reviewed = await self.library.review("new", self.geometry, 1, output)
        with self.assertRaisesRegex(ValueError, "unapproved"):
            approved_output("other", reviewed)
        stored = self.library.store.data["profiles"]["new"]
        stored["output_profile"]["brightness_pct"] = 6
        with self.assertRaisesRegex(ValueError, "unapproved"):
            await self.library.activate("new", self.geometry, 1)
        self.assertEqual((await self.library.assess("new", self.geometry, 1))["status"], "blocked")
        self.assertEqual((await self.library.list())["active"], "season")

    async def test_output_validation_blocks_unsupported_or_malformed_settings(self):
        settings = dict(brightness_pct=1, symphony_house=False, audio=False)
        for changes in (dict(audio=0), dict(symphony_house=1), dict(symphony_car=True),
                        dict(brightness_pct=11), dict(brightness_pct=True), dict(brightness_pct=0),
                        dict(house_brightness_pct=4), dict(symphony_house=True, house_brightness_pct=26),
                        dict(audio=True, volume=float("nan"), offset_ms=0), dict(audio=True),
                        dict(audio=True, volume=-1, offset_ms=0), dict(audio=True, volume=1, offset_ms=2001),
                        dict(audio_base="https://example.invalid")):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                await self.library.save("bad", self.roles, self.geometry, output_profile=dict(settings, **changes))
        self.assertNotIn("bad", (await self.library.list())["profiles"])

    async def test_historical_audio_is_bounded_verified_and_independent_of_devices(self):
        await self.library.save("season", self.roles, self.geometry, 1)
        profile = await self.library.archived_profile("season", 1)
        expected = profile["show_revision"]["soundtrack"]
        self.ctx.pop("show")
        self.ctx["store"].async_load = AsyncMock(side_effect=AssertionError("Unexpected live map read"))
        data = bytearray()
        with patch.object(symphony_revision, "SCORE_VERSION", "future"):
            summary = (await self.library.list())["history"]["season"][0]
            self.assertTrue(summary["bundled_audio"])
            for offset in range(0, expected["bytes"], AUDIO_CHUNK_BYTES):
                await self.handler(self.hass, self.connection, dict(
                    id=1, action="soundtrack", name="season", revision=1, offset=offset))
                self.connection.send_error.assert_not_called()
                part = self.connection.send_result.call_args.args[1]
                self.assertEqual((part["season_name"], part["season_revision"]), ("season", 1))
                self.assertEqual((part["sha256"], part["offset"]), (expected["sha256"], offset))
                chunk = base64.b64decode(part["data"], validate=True)
                self.assertLessEqual(len(chunk), AUDIO_CHUNK_BYTES)
                data.extend(chunk)
        self.assertEqual(len(data), expected["bytes"])
        self.assertEqual(hashlib.sha256(data).hexdigest(), expected["sha256"])
        for offset in (True, -1, 1, expected["bytes"]):
            with self.assertRaisesRegex(ValueError, "offset"):
                soundtrack_chunk(profile, offset)
        profile["show_revision"]["soundtrack"]["filename"] = "../other.mp3"
        for invalid in (profile, {}):
            with self.assertRaisesRegex(ValueError, "No bundled soundtrack"):
                soundtrack_chunk(invalid, 0)
