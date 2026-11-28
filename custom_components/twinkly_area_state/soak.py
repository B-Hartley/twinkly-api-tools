"""Read-only network soak; use existing group credentials and shared lock."""
import asyncio
import csv
from datetime import datetime, timezone
import logging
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


def summarize(rows):
    buckets = {}
    for row in rows:
        key = (row["controller"], row["workers"])
        buckets.setdefault(key, []).append(row)
    out = []
    for (name, workers), samples in sorted(buckets.items()):
        good = sorted(r["latency_ms"] for r in samples if r["ok"])
        out.append({"controller": name, "workers": workers, "requests": len(samples),
                    "errors": len(samples)-len(good),
                    "average_ms": round(sum(good)/len(good), 1) if good else None,
                    "p95_ms": good[max(0, (95*len(good)+99)//100-1)] if good else None,
                    "max_ms": max(good) if good else None})
    return out


def write_report(root, filename, rows):
    folder = Path(root)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (folder / filename).open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=["timestamp", "controller", "workers",
                                "endpoint", "latency_ms", "ok", "error"])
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
        # Include configured controllers even if discovery failed; probe gestalt.
        for device in self.ctx["devices"]:
            members.setdefault(device["ip"], (None, device))
        if not members:
            raise HomeAssistantError("No configured controllers")
        self.rows, self.summary = [], []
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

    async def probe(self, group, member, workers, endpoints):
        for label, path in endpoints:
            start = monotonic()
            error = ""
            try:
                if group is None and label != "gestalt":
                    error = "Controller not discovered; authentication unavailable"
                else:
                    token = None
                    if label != "gestalt":
                        # Reuse playback credentials. Authentication is the only POST.
                        # Bypass playback fallback for diagnostic reads, not authentication.
                        await group.ensure_login(member)
                        token = group.tokens[member["mac"]]
                    response = await self.query(group.session if group else self.ctx["soak_session"],
                                                member["ip"], path, token=token)
                    if not response["ok"]:
                        error = str(response.get("error", "Read failed"))[:180]
                        if group and any(x in error for x in ("HTTP 401", "HTTP 403", "Device code 1101")):
                            group.tokens.pop(member["mac"], None)
                            group.expiry.pop(member["mac"], None)
            except Exception as exc:
                error = str(exc)[:180] or type(exc).__name__
            self.rows.append(dict(timestamp=datetime.now(timezone.utc).isoformat(),
                                  controller=member["name"], workers=workers,
                                  endpoint=label, latency_ms=round((monotonic()-start)*1000, 1),
                                  ok=not error, error=error))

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
