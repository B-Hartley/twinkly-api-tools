"""Offline regression tests for read-only network soak."""
import ast
import csv
import importlib.util
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import AsyncMock

SOURCE = Path(__file__).resolve().parents[1] / "custom_components/twinkly_area_state/soak.py"
tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
# Avoid loading Home Assistant in the pure-Python test suite.
tree.body = [n for n in tree.body if not (
    isinstance(n, ast.ImportFrom) and n.module in ("homeassistant.exceptions", "controller_auth"))]
auth_spec = importlib.util.spec_from_file_location("soak_auth", SOURCE.with_name("controller_auth.py"))
auth = importlib.util.module_from_spec(auth_spec)
auth_spec.loader.exec_module(auth)
ns = {"HomeAssistantError": RuntimeError, "authenticate_query": auth.authenticate_query}
exec(compile(tree, str(SOURCE), "exec"), ns)
NetworkSoak = ns["NetworkSoak"]
ENDPOINTS = ns["ENDPOINTS"]
summarize = ns["summarize"]
classify = ns["classify"]


def ok(data=None):
    return {"ok": True, "data": data if data is not None else {}}


def fail(error):
    return {"ok": False, "error": error}


LOGIN = {"authentication_token": "test-token", "challenge-response": "test-answer",
         "authentication_token_expires_in": 3600}


class NetworkSoakTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.query = AsyncMock()
        self.soak = NetworkSoak(None, {"soak_session": object()}, self.query)
        self.device = {"name": "Inventory only", "ip": "192.0.2.1", "mac": "abc"}

    async def test_inventory_controller_authenticates_without_group_and_reuses_token(self):
        self.query.side_effect = [ok(), ok(LOGIN), ok(), ok(), ok(), ok(),
                                  ok(), ok(), ok(), ok()]
        await self.soak.probe(None, self.device, 1, ENDPOINTS)
        await self.soak.probe(None, self.device, 3, ENDPOINTS)
        calls = self.query.await_args_list
        posts = [c for c in calls if c.kwargs.get("method") == "POST"]
        self.assertEqual([c.args[2] for c in posts], ["/xled/v1/login", "/xled/v1/verify"])
        self.assertEqual(posts[1].kwargs["token"], "test-token")
        self.assertEqual(len(self.soak.rows), 9)
        self.assertEqual(sum(r["endpoint"] == "authentication" for r in self.soak.rows), 1)
        self.assertTrue(all(r["ok"] for r in self.soak.rows))
        self.assertNotIn("test-token", str(self.soak.rows))
        self.assertNotIn("test-answer", str(self.soak.rows))

    async def test_existing_group_token_reused_without_login(self):
        group = types.SimpleNamespace(tokens={"abc": "cached"}, expiry={"abc": float("inf")},
                                      ensure_login=AsyncMock())
        self.query.return_value = ok()
        await self.soak.probe(group, self.device, 1, ENDPOINTS)
        group.ensure_login.assert_not_awaited()
        self.assertEqual(self.query.await_count, 4)
        self.assertIsNone(self.query.await_args_list[0].kwargs["token"])
        self.assertEqual(self.query.await_args_list[1].kwargs["token"], "cached")

    async def test_expired_group_token_uses_production_login(self):
        group = types.SimpleNamespace(tokens={}, expiry={})
        async def login(member):
            group.tokens[member["mac"]] = "new"
        group.ensure_login = AsyncMock(side_effect=login)
        self.query.return_value = ok()
        await self.soak.probe(group, self.device, 1, ENDPOINTS)
        group.ensure_login.assert_awaited_once_with(self.device)
        self.assertEqual(self.query.await_count, 4)
        self.assertEqual(self.soak.rows[1]["endpoint"], "authentication")

    async def test_auth_failure_records_one_failure_and_three_skips(self):
        self.query.side_effect = [ok(), fail("HTTP 403")]
        await self.soak.probe(None, self.device, 1, ENDPOINTS)
        self.assertEqual(self.query.await_count, 2)
        result, = summarize(self.soak.rows)
        self.assertEqual(result["auth_errors"], 1)
        self.assertEqual(result["skipped"], 3)
        self.assertEqual(result["requests"], 2)
        self.assertEqual(result["errors"], 1)

    async def test_network_auth_failure_is_not_counted_as_invalid_credentials(self):
        self.query.side_effect = [ok(), fail("HTTP 503")]
        await self.soak.probe(None, self.device, 1, ENDPOINTS)
        result, = summarize(self.soak.rows)
        self.assertEqual(result["network_errors"], 1)
        self.assertEqual(result["auth_errors"], 0)

    async def test_rejected_group_token_is_invalidated_without_replaying_reads(self):
        group = types.SimpleNamespace(tokens={"abc": "cached"}, expiry={"abc": float("inf")},
                                      ensure_login=AsyncMock())
        self.query.side_effect = [ok(), fail("Device code 1101")]
        await self.soak.probe(group, self.device, 1, ENDPOINTS)
        self.assertEqual(self.query.await_count, 2)
        self.assertEqual(group.tokens, {})
        self.assertEqual(group.expiry, {})
        self.assertEqual([r["category"] for r in self.soak.rows], ["ok", "auth", "skipped", "skipped"])

    async def test_bad_auth_expiry_never_caches_token(self):
        self.query.side_effect = [ok(), ok({**LOGIN, "authentication_token_expires_in": "nan"})]
        await self.soak.probe(None, self.device, 1, ENDPOINTS)
        self.assertEqual(self.query.await_count, 2)
        self.assertEqual(self.soak.credentials, {})
        self.assertEqual(self.soak.rows[1]["category"], "auth")

    async def test_unsupported_endpoint_does_not_skip_remaining_reads(self):
        self.query.side_effect = [ok(), ok(LOGIN), ok(), fail("HTTP 404"), ok(), ok()]
        await self.soak.probe(None, self.device, 1, ENDPOINTS)
        result, = summarize(self.soak.rows)
        self.assertEqual(result["unsupported"], 1)
        self.assertEqual(result["errors"], 0)
        self.assertEqual(result["skipped"], 0)
        self.assertEqual(self.query.await_count, 6)

    def test_latency_excludes_authentication_in_controller_summary(self):
        def sample(endpoint, latency, category):
            return {"controller": "A", "workers": 1, "endpoint": endpoint,
                    "latency_ms": latency, "ok": category == "ok", "category": category}
        rows = [sample("authentication", 900, "ok"), sample("mode", 10, "ok"),
                sample("brightness", 20, "ok"), sample("movies", 100, "unsupported")]
        result, = summarize(rows)
        self.assertEqual(result["average_ms"], 15)
        self.assertEqual(result["p95_ms"], 20)
        self.assertEqual(result["requests"], 4)
        auth = next(r for r in summarize(rows, by_endpoint=True) if r["endpoint"] == "authentication")
        self.assertEqual(auth["average_ms"], 900)

    def test_categories_are_distinct(self):
        for error, category in [("HTTP 503", "network"), ("HTTP 401", "auth"),
                                ("HTTP 404", "unsupported"), ("Device code 999", "api"), ("", "ok")]:
            self.assertEqual(classify(error), category)
