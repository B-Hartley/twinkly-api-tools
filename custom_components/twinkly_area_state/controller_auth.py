"""Shared local controller challenge/verify handshake, independent of Home Assistant.

Callers own serialization, timeout and retry policy. Never replay a challenge
or verify request, never expose response credentials in error messages.
"""
import base64
import os
from math import isfinite
from time import monotonic


def login_fields(data):
    """Validate all credentials and the advertised lifetime before verification."""
    if not isinstance(data, dict):
        raise ValueError("Invalid authentication response")
    token = data.get("authentication_token")
    answer = data.get("challenge-response")
    if not isinstance(token, str) or not token.strip() or not isinstance(answer, str) or not answer.strip():
        raise ValueError("Invalid authentication response")
    try:
        raw = data.get("authentication_token_expires_in", 14400)
        if isinstance(raw, bool):
            raise ValueError("Invalid lifetime")
        lifetime = float(raw)
    except (ValueError, TypeError, OverflowError):
        raise ValueError("Invalid authentication lifetime") from None
    if not isfinite(lifetime) or lifetime <= 0:
        raise ValueError("Invalid authentication lifetime")
    return token, answer, lifetime


async def authenticate_controller(request, *, clock=monotonic):
    """Issue a fresh challenge; return token and conservative monotonic expiry."""
    started = clock()
    challenge = base64.b64encode(os.urandom(32)).decode("ascii")
    data = await request("/xled/v1/login", method="POST", payload={"challenge": challenge})
    token, answer, lifetime = login_fields(data)
    expiry = started + lifetime - min(30, lifetime / 2)
    await request("/xled/v1/verify", method="POST", token=token,
                  payload={"challenge-response": answer})
    if clock() >= expiry:
        raise ValueError("Authentication session expired during verification")
    return token, expiry


async def authenticate_query(query, session, ip, *, clock=monotonic):
    """Adapter for the integration's structured HTTP query responses."""
    async def request(path, **kwargs):
        response = await query(session, ip, path, **kwargs)
        if not isinstance(response, dict) or not response.get("ok"):
            error = response.get("error") if isinstance(response, dict) else None
            raise ValueError(str(error or "Authentication request failed"))
        return response.get("data")
    return await authenticate_controller(request, clock=clock)
