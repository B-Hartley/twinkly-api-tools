"""Read-only network soak, including configured controllers not discovered as groups."""
import asyncio
import base64
import os
import csv
from datetime import datetime, timezone
import logging
from math import isfinite
from pathlib import Path
from time import monotonic

from homeassistant.exceptions import HomeAssistantError

_LOGGER = logging.getLogger(__name__)
ENDPOINTS = (
    ("gestalt", "/xled/v1/gestalt"),
    ("mode", "/xled/v1/led/mode"),
    ("brightness", "/xled/v1/led/out/brightness"),
    ("movies", "/xled/v1/movies"),
)


def classify(error):
    if not error:
        return "ok"
    if any(x in error for x in ("TimeoutError", "timed out", "ClientConnectionError",
                                "ClientConnectorError", "ClientOSError", "ServerDisconnectedError",
                                "ConnectionResetError", "ClientPayloadError", "Cannot connect",
                                "Connection refused", "OSError", "HTTP 502", "HTTP 503", "HTTP 504",
                                "Incomplete or malformed controller JSON")):
        return "network"
    if any(x in error for x in ("HTTP 401", "HTTP 403", "Device code 1101", "Authentication")):
        return "auth"
    if any(x in error for x in ("HTTP 404", "HTTP 405", "HTTP 501")):
        return "unsupported"
    return "api"


def summarize(rows, by_endpoint=False):
    buckets = {}
    for row in rows:
        key = (row["controller"], row["workers"], row["endpoint"] if by_endpoint else "")
        buckets.setdefault(key, []).append(row)
    out = []
    for (name, workers, endpoint), samples in sorted(buckets.items()):
        good = sorted(r["latency_ms"] for r in samples if r["ok"] and
                      (by_endpoint or r["endpoint"] != "authentication"))
        counts = {kind: sum(r["category"] == kind for r in samples)
                  for kind in ("network", "auth", "unsupported", "api", "skipped")}
        attempted = len(samples) - counts["skipped"]
        out.append({"controller": name, "workers": workers,
                    **({"endpoint": endpoint} if by_endpoint else {}),
                    "requests": attempted, "errors": counts["network"] + counts["auth"] + counts["api"],
                    "network_errors": counts["network"], "auth_errors": counts["auth"],
                    "unsupported": counts["unsupported"], "api_errors": counts["api"],
                    "skipped": counts["skipped"],
                    "average_ms": round(sum(good)/len(good), 1) if good else None,
                    "p95_ms": good[max(0, (95*len(good)+99)//100-1)] if good else None,
                    "max_ms": max(good) if good else None})
    return out


def write_report(root, filename, rows):
    folder = Path(root)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (folder / filename).open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=["timestamp", "controller", "workers",
                                "endpoint", "latency_ms", "ok", "category", "error"])
        writer.writeheader()
        writer.writerows(rows)


class NetworkSoak:
    def __init__(self, hass, ctx, query):
        self.hass, self.ctx, self.query = hass, ctx, query
        self.task = None
        self.status = "idle"
        self.listeners = []
        self.rows = []
        self.progress = 0
        self.report = None
        self.error = None
        self.controller_count = 0
        self.summary = []
        self.endpoint_summary = []
        self.credentials = {}

    def add_listener(self, listener):
        self.listeners.append(listener)
        return lambda: self.listeners.remove(listener)

    def notify(self):
        for listener in tuple(self.listeners):
            listener()

    def idle_guard(self):
        self.ctx["maintenance"].guard()
        if self.ctx["show"].status in ("preparing", "ready", "starting", "running", "stopping"):
            raise HomeAssistantError("Stop or cancel the Christmas programme before network soak")
        if any(g.active for g in self.ctx.get("virtual_groups", [])):
            raise HomeAssistantError("Stop managed realtime lighting before network soak")

    async def start(self, call):
        self.idle_guard()
        if self.ctx["show"]._lifecycle_lock.locked():
            raise HomeAssistantError("A Christmas programme is being started")
        if self.task and not self.task.done():
            raise HomeAssistantError("Network soak already running")
        groups = self.ctx.get("virtual_groups", [])
        members = {m["ip"]: (g, m) for g in groups for m in g.members}
        # Include configured controllers even if discovery failed.
        for device in self.ctx["devices"]:
            members.setdefault(device["ip"], (None, device))
        if not members:
            raise HomeAssistantError("No configured controllers")
        self.rows, self.summary, self.endpoint_summary = [], [], []
        self.credentials.clear()
        self.progress, self.report, self.error = 0, None, None
        self.controller_count = len(members)
        self.status = "running"
        self.task = self.hass.async_create_background_task(
            self.run(list(members.values()), call.data["duration_minutes"]*60,
                     call.data["interval_seconds"]), "Twinkly network soak")
        self.notify()

    async def stop(self, call=None):
        if self.task and not self.task.done():
            if self.status == "running":
                self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
            if self.status == "running":
                self.status = "stopped"
                self.notify()

    def record(self, member, workers, label, start, error="", category=None):
        self.rows.append(dict(timestamp=datetime.now(timezone.utc).isoformat(),
                              controller=member["name"], workers=workers,
                              endpoint=label, latency_ms=round((monotonic()-start)*1000, 1),
                              ok=not error, category=category or classify(error), error=error[:180]))

    def cached_token(self, group, member):
        if group:
            mac = member["mac"]
            return group.tokens.get(mac) if monotonic() < group.expiry.get(mac, 0) else None
        cached = self.credentials.get(member["ip"])
        return cached[0] if cached and monotonic() < cached[1] else None

    async def authenticate(self, group, member):
        # Discovered devices share the production authentication implementation.
        # Only inventory-only controllers need their own diagnostic session.
        if group:
            await group.ensure_login(member)
            return group.tokens[member["mac"]]
        ip = member["ip"]
        session = self.ctx["soak_session"]
        challenge = base64.b64encode(os.urandom(32)).decode("ascii")
        login = await self.query(session, ip, "/xled/v1/login", method="POST",
                                 payload={"challenge": challenge})
        if not login["ok"]:
            raise HomeAssistantError(str(login.get("error", "Authentication login failed")))
        data = login.get("data")
        if not isinstance(data, dict):
            raise HomeAssistantError("Authentication response incomplete")
        token, answer = data.get("authentication_token"), data.get("challenge-response")
        if not isinstance(token, str) or not token or not isinstance(answer, str) or not answer:
            raise HomeAssistantError("Authentication response incomplete")
        try:
            lifetime = float(data.get("authentication_token_expires_in", 14400))
        except (TypeError, ValueError, OverflowError):
            raise HomeAssistantError("Authentication expiry invalid") from None
        if not isfinite(lifetime) or lifetime <= 0:
            raise HomeAssistantError("Authentication expiry invalid")
        verify = await self.query(session, ip, "/xled/v1/verify", method="POST",
                                  payload={"challenge-response": answer}, token=token)
        if not verify["ok"]:
            raise HomeAssistantError(str(verify.get("error", "Authentication verify failed")))
        expiry = monotonic() + max(0, lifetime - 30)
        self.credentials[ip] = (token, expiry)
        return token

    async def probe(self, group, member, workers, endpoints):
        session = self.ctx["soak_session"]
        token = None
        auth_failed = False
        for label, path in endpoints:
            start = monotonic()
            if label != "gestalt" and token is None:
                if auth_failed:
                    self.record(member, workers, label, start, "Authentication unavailable", "skipped")
                    continue
                token = self.cached_token(group, member)
                if token is None:
                    try:
                        token = await self.authenticate(group, member)
                    except Exception as exc:
                        error = str(exc) or type(exc).__name__
                        kind = classify(error)
                        self.record(member, workers, "authentication", start, error,
                                    kind if kind == "network" else "auth")
                        auth_failed = True
                        self.record(member, workers, label, monotonic(), "Authentication unavailable", "skipped")
                        continue
                    self.record(member, workers, "authentication", start)
                # Exclude authentication latency from the endpoint measurement.
                start = monotonic()
            error = ""
            try:
                response = await self.query(session, member["ip"], path,
                                            token=token if label != "gestalt" else None)
                if not response["ok"]:
                    error = str(response.get("error", "Read failed"))
            except Exception as exc:
                error = str(exc) or type(exc).__name__
            category = classify(error)
            if label != "gestalt" and category == "auth":
                self.credentials.pop(member["ip"], None)
                if group:
                    group.tokens.pop(member["mac"], None)
                    group.expiry.pop(member["mac"], None)
                token = None
                auth_failed = True
            self.record(member, workers, label, start, error, category)

    async def run(self, members, duration, interval):
        started = monotonic()
        round_no = 0
        try:
            while monotonic()-started < duration:
                self.idle_guard()
                workers = 1 if round_no % 2 == 0 else 3
                endpoints = ENDPOINTS if round_no % 6 in (0, 1) else ENDPOINTS[:3]
                # Lock each wave, not the entire run. Recheck after acquiring.
                # Diagnostic concurrency is independent of sticky playback fallback.
                for index in range(0, len(members), workers):
                    if monotonic()-started >= duration:
                        break
                    async with self.ctx["lock"]:
                        self.idle_guard()
                        await asyncio.gather(*(self.probe(g, m, workers, endpoints)
                                               for g, m in members[index:index+workers]))
                    self.progress = min(99, int((monotonic()-started)*100/duration))
                    await asyncio.sleep(0)
                self.summary = summarize(self.rows)
                self.endpoint_summary = summarize(self.rows, by_endpoint=True)
                self.notify()
                round_no += 1
                await asyncio.sleep(min(interval, max(0, duration-(monotonic()-started))))
            self.progress = 100
            self.status = "finished"
        except asyncio.CancelledError:
            self.status = "stopped"
        except Exception as exc:
            self.status = "stopped"
            self.error = str(exc)
        finally:
            self.summary = summarize(self.rows)
            self.endpoint_summary = summarize(self.rows, by_endpoint=True)
            self.credentials.clear()
            filename = "soak-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + ".csv"
            try:
                await self.hass.async_add_executor_job(
                    write_report, self.hass.config.path("twinkly_soak_reports"), filename, self.rows)
                self.report = "twinkly_soak_reports/" + filename
            except Exception as exc:
                self.error = "Report write failed: " + str(exc)
                self.status = "error"
                _LOGGER.exception("Network soak report could not be saved")
            self.notify()
