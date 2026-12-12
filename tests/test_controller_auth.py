"""Offline tests for the shared authentication handshake."""
import asyncio
import base64
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import AsyncMock

SOURCE = Path(__file__).resolve().parents[1] / "custom_components/twinkly_area_state/controller_auth.py"
spec = importlib.util.spec_from_file_location("shared_auth_test", SOURCE)
auth = importlib.util.module_from_spec(spec)
spec.loader.exec_module(auth)

LOGIN = {"authentication_token": "token", "challenge-response": "proof",
         "authentication_token_expires_in": 3600}


class SharedAuthTests(unittest.IsolatedAsyncioTestCase):
    async def test_challenge_verify_and_conservative_expiry(self):
        request = AsyncMock(side_effect=[LOGIN, {}])
        times = iter([100, 103])
        token, expires = await auth.authenticate_controller(request, clock=lambda: next(times))
        self.assertEqual((token, expires), ("token", 3670))
        self.assertEqual(request.await_count, 2)
        login, verify = request.await_args_list
        self.assertEqual(login.args, ("/xled/v1/login",))
        self.assertEqual(login.kwargs["method"], "POST")
        self.assertEqual(len(base64.b64decode(login.kwargs["payload"]["challenge"])), 32)
        self.assertEqual(verify.args, ("/xled/v1/verify",))
        self.assertEqual(verify.kwargs, {"method": "POST", "token": "token",
                                         "payload": {"challenge-response": "proof"}})

    async def test_invalid_fields_never_send_verify(self):
        variants = [None, [], {}, {**LOGIN, "authentication_token": " "},
                    {**LOGIN, "challenge-response": []}]
        variants += [{**LOGIN, "authentication_token_expires_in": value}
                     for value in (True, False, None, 0, -1, "nan", "inf", {}, "bad")]
        for data in variants:
            with self.subTest(data=data):
                request = AsyncMock(return_value=data)
                with self.assertRaisesRegex(ValueError, "Invalid authentication"):
                    await auth.authenticate_controller(request)
                self.assertEqual(request.await_count, 1)

    async def test_short_session_is_not_extended_past_firmware_expiry(self):
        request = AsyncMock(side_effect=[{**LOGIN, "authentication_token_expires_in": 4}, {}])
        token, expiry = await auth.authenticate_controller(request, clock=lambda: 100)
        self.assertEqual((token, expiry), ("token", 102))

    async def test_expired_during_verification_is_not_returned(self):
        request = AsyncMock(side_effect=[{**LOGIN, "authentication_token_expires_in": 4}, {}])
        times = iter([100, 103])
        with self.assertRaisesRegex(ValueError, "expired during verification"):
            await auth.authenticate_controller(request, clock=lambda: next(times))
        self.assertEqual(request.await_count, 2)

    async def test_verify_failure_never_replays_or_returns_token(self):
        request = AsyncMock(side_effect=[LOGIN, RuntimeError("TimeoutError")])
        with self.assertRaisesRegex(RuntimeError, "TimeoutError"):
            await auth.authenticate_controller(request)
        self.assertEqual(request.await_count, 2)

    async def test_cancelled_verification_propagates(self):
        request = AsyncMock(side_effect=[LOGIN, asyncio.CancelledError()])
        with self.assertRaises(asyncio.CancelledError):
            await auth.authenticate_controller(request)
        self.assertEqual(request.await_count, 2)

    async def test_each_handshake_has_a_fresh_challenge(self):
        request = AsyncMock(side_effect=[LOGIN, {}, LOGIN, {}])
        await auth.authenticate_controller(request)
        await auth.authenticate_controller(request)
        self.assertNotEqual(request.await_args_list[0].kwargs["payload"],
                            request.await_args_list[2].kwargs["payload"])

    async def test_structured_query_adapter_preserves_failure(self):
        query = AsyncMock(side_effect=[{"ok": True, "data": LOGIN},
                                      {"ok": False, "error": "HTTP 403"}])
        with self.assertRaisesRegex(ValueError, "HTTP 403"):
            await auth.authenticate_query(query, object(), "192.0.2.1")
        self.assertEqual(query.await_count, 2)

    async def test_error_does_not_echo_invalid_credential_content(self):
        request = AsyncMock(return_value={**LOGIN, "challenge-response": {"secret": "private-proof"}})
        with self.assertRaises(ValueError) as caught:
            await auth.authenticate_controller(request)
        self.assertNotIn("private-proof", str(caught.exception))
        self.assertNotIn("token", str(caught.exception))

    def test_default_expiry_remains_compatible(self):
        self.assertEqual(auth.login_fields({"authentication_token": "t", "challenge-response": "a"}),
                         ("t", "a", 14400))
