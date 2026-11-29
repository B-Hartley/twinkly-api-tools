#!/usr/bin/env python3
"""Private, read-only investigation of Twinkly cloud effect sources/compiled assets.

Only known cloud paths, no redirects, no controller contact, no compilation,
no account/installation/effect mutations. Authentication is the only POST.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import sys
import urllib.error
import urllib.request
import uuid

from cloud_auth import interactive_login, NoRedirect
from cloud_token_store import renewable_access_token, store_session

BASE = "https://api.twinkly.com"
LIMIT = 64 * 1024 * 1024


def paths(compiled):
    yield "/v4/effects/source"
    if compiled:
        yield "/v3/effects/compiled/" + str(uuid.UUID(compiled))


def fetch(path, token, timeout):
    # Restrict to the confirmed source path or a single explicitly supplied UUID.
    if path != "/v4/effects/source":
        prefix = "/v3/effects/compiled/"
        if not path.startswith(prefix) or str(uuid.UUID(path[len(prefix):])) != path[len(prefix):]:
            raise ValueError("Unsupported effect path")
    req = urllib.request.Request(BASE + path, headers={
        "Authorization": "Bearer " + token, "Accept": "*/*",
        "User-Agent": "twinkly-api-tools-cloud-effects/0.1",
    }, method="GET")
    opener = urllib.request.build_opener(NoRedirect())
    try:
        with opener.open(req, timeout=timeout) as res:
            raw = res.read(LIMIT + 1)
            if len(raw) > LIMIT:
                raise ValueError("Response exceeds 64 MiB limit")
            return res.status, res.headers.get_content_type(), raw
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers.get_content_type(), b""


def describe(value, depth=0):
    """Schema only, never arbitrary values, URLs, IDs or credentials."""
    if depth >= 4:
        return type(value).__name__
    if isinstance(value, dict):
        # Keys may themselves be IDs, so avoid publishing arbitrary keys.
        known = ("items", "effects", "data", "results", "count", "next", "next_page",
                 "id", "name", "title", "type", "source", "compiled", "frames",
                 "fps", "ledCount", "url", "downloadUrl", "content", "payload",
                 "parameters", "definition", "thumbnail", "version")
        return {"fields": {k: describe(value[k], depth + 1) for k in known if k in value},
                "other_key_count": sum(k not in known for k in value)}
    if isinstance(value, list):
        return {"count": len(value), "sample": describe(value[0], depth + 1) if value else None}
    return type(value).__name__


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--login", action="store_true")
    p.add_argument("--compiled", help="One explicitly known effect UUID; GET is unverified")
    p.add_argument("--timeout", type=float, default=20)
    a = p.parse_args()
    if not 0 < a.timeout <= 30:
        p.error("Timeout must be in (0, 30]")
    try:
        endpoints = list(paths(a.compiled))
        if a.login:
            session = interactive_login(timeout=a.timeout, return_session=True)
            token = session["access_token"]
            if session["expires_in"] > 0:
                store_session(session)
        else:
            token = os.environ.get("TWINKLY_CLOUD_TOKEN", "").strip() or renewable_access_token(timeout=a.timeout)
        if not token or len(token) > 4096 or any(c.isspace() for c in token):
            raise ValueError("No valid cached access token; run with --login")
        root = Path("cloud-audits") / ("effects-" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
        root.mkdir(parents=True, exist_ok=False)
        report = {"read_only": True, "requests": []}
        try:
            for i, path in enumerate(endpoints):
                row = {"endpoint": "source" if i == 0 else "compiled", "method": "GET"}
                report["requests"].append(row)
                status, kind, raw = fetch(path, token, a.timeout)
                row.update(status=status, content_type=kind, bytes=len(raw))
                if status == 200:
                    row["sha256"] = hashlib.sha256(raw).hexdigest()
                    filename = row["endpoint"] + "-private.bin"
                    try:
                        value = json.loads(raw)
                    except (ValueError, UnicodeError):
                        row["format"] = "unverified binary"
                    else:
                        filename = row["endpoint"] + "-private.json"
                        row["format"] = "json"
                        row["schema"] = describe(value)
                    (root / filename).write_bytes(raw)
                    row["saved"] = filename
                print(json.dumps(row, indent=2))
                if status in (401, 403, 429):
                    break
        finally:
            (root / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print("Private response files saved to", root)
        print("Share only report.json initially. No effects or lights changed.")
        return 0
    except (ValueError, KeyError, TypeError, OSError, RuntimeError) as exc:
        print("Probe stopped:", type(exc).__name__, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
