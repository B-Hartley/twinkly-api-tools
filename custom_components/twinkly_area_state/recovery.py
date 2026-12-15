"""Last-resort recovery; never replay a performance."""
import asyncio
import logging
from math import ceil, isfinite
from time import time, monotonic
from .recovery_policy import (
    eligible, discovery_candidates, reload_blocker, transport_failure_threshold_met,
    DISCOVERY_PROBE_INTERVAL, RELOAD_COOLDOWN,
)
from .realtime import standalone_member

_LOGGER = logging.getLogger(__name__)


class Recovery:
    def __init__(self, hass, ctx, scheduler, store, entry_id, *, query=None):
        self.hass, self.ctx, self.scheduler = hass, ctx, scheduler
        self.store, self.entry_id = store, entry_id
        self.last_attempt = None
        self.outcome = "never"
        self.storage_error = False
        self.task = None
        self.query = query
        self.closed = False
        self.next_probe = 0
        self.probe_index = 0
        self.last_probe = None
        self.identity_mismatches = set()

    async def load(self):
        try:
            data = await self.store.async_load()
            if data is None:
                data = {}
            if not isinstance(data, dict):
                raise ValueError("Invalid recovery record")
            value = data.get("last_attempt")
            if value is not None and (type(value) not in (int, float)
                                      or not isfinite(value) or value < 0):
                raise ValueError("Invalid recovery timestamp")
            outcome = data.get("outcome", "never")
            if outcome not in ("never", "attempted", "reloaded", "failed",
                               "cancelled", "storage_failed"):
                raise ValueError("Invalid recovery outcome")
            self.last_attempt = float(value) if value is not None else None
            self.outcome = outcome
            self.storage_error = False
        except Exception:
            # Do not prevent normal integration setup. If the previous
            # cooldown is unknown, wait a complete cooldown before retrying.
            self.last_attempt = time()
            self.outcome = "storage_failed"
            self.storage_error = True
            _LOGGER.exception("Cannot load Twinkly recovery cooldown; reload deferred")

    def candidates(self, *, own_wire_lock=False):
        if self.closed or self.query is None:
            return []
        return [row for row in discovery_candidates(
            self.ctx, self.scheduler, monotonic(), time(), self.last_attempt,
            own_wire_lock=own_wire_lock)
            if row["ip"] not in self.identity_mismatches]

    def diagnostics(self):
        """Read-only snapshot of recovery policy, not a controller heartbeat."""
        clock, wall = monotonic(), time()
        blocker = ("closed" if self.closed else reload_blocker(
            self.ctx, self.scheduler, clock, wall, self.last_attempt))
        cooldown = (0 if self.last_attempt is None else
                    max(0, ceil(RELOAD_COOLDOWN - (wall - self.last_attempt)))
                    if isfinite(self.last_attempt) else None)
        return {"last_attempt": self.last_attempt, "outcome": self.outcome,
                "storage_error": self.storage_error, "last_discovery_probe": self.last_probe,
                "reload_blocker": blocker, "cooldown_remaining_seconds": cooldown,
                "transport_failure_threshold_met": transport_failure_threshold_met(
                    self.scheduler, clock),
                "discovery_probe_candidates": len(self.candidates()) if blocker is None else 0}

    def consider(self):
        if self.closed or (self.task is not None and not self.task.done()):
            return
        if eligible(self.ctx, self.scheduler, monotonic(), time(), self.last_attempt):
            # A hass-level task is not owned by the scheduler being unloaded.
            self.task = self.hass.async_create_task(self.reload())
        elif monotonic() >= self.next_probe and self.candidates():
            self.task = self.hass.async_create_task(self.probe_discovery())

    async def probe_discovery(self):
        """One read-only, bounded probe per interval; never authenticate here."""
        candidates = self.candidates()
        if not candidates or monotonic() < self.next_probe:
            return
        row = candidates[self.probe_index % len(candidates)]
        self.probe_index += 1
        ip = row["ip"]
        async with self.ctx["lock"]:
            current = next((item for item in self.candidates(own_wire_lock=True)
                            if item["ip"] == ip), None)
            if current is None or monotonic() < self.next_probe:
                return
            self.next_probe = monotonic() + DISCOVERY_PROBE_INTERVAL
            outcome = "unreachable"
            try:
                reply = await asyncio.wait_for(
                    self.query(self.ctx["soak_session"], ip, "/xled/v1/gestalt"),
                    timeout=10)
                if reply.get("ok"):
                    member = standalone_member(current, reply["data"], {"mode": "none"})
                    known_mac = current.get("mac")
                    if known_mac and member["mac"] != known_mac:
                        self.identity_mismatches.add(ip)
                        outcome = "identity_mismatch"
                    else:
                        outcome = "responsive"
            except (ValueError, TypeError, KeyError, AttributeError):
                outcome = "invalid_identity"
            except asyncio.TimeoutError:
                outcome = "unreachable"
            except Exception:
                outcome = "probe_failed"
                _LOGGER.debug("Twinkly discovery probe failed", exc_info=True)
            self.last_probe = {"controller": current["name"], "outcome": outcome,
                               "checked_at": time()}
        self.scheduler.notify()
        if outcome == "responsive":
            await self.reload(discovery_ip=ip)

    async def close(self):
        self.closed = True
        # Self-initiated reload must finish writing its persisted outcome.
        if (self.task is not None and not self.task.done()
                and self.task is not asyncio.current_task()
                and not self.ctx.get("recovery_reloading")):
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)

    def reload_eligible(self, discovery_ip):
        if self.closed:
            return False
        if discovery_ip is None:
            return eligible(self.ctx, self.scheduler, monotonic(), time(), self.last_attempt)
        return any(row["ip"] == discovery_ip for row in self.candidates())

    def publish(self):
        # A successful reload replaces the recovery instance. Its persisted
        # pre-reload stamp remains valid even if the final outcome write fails.
        entry = self.hass.config_entries.async_get_entry(self.entry_id)
        current = getattr(entry, "runtime_data", {})
        recovery = current.get("recovery", self)
        recovery.last_attempt = self.last_attempt
        recovery.outcome = self.outcome
        recovery.storage_error = self.storage_error
        if self.last_probe is not None:
            recovery.last_probe = dict(self.last_probe)
        recovery.scheduler.notify()

    async def persist_outcome(self):
        try:
            await self.store.async_save({"last_attempt": self.last_attempt, "outcome": self.outcome})
            self.storage_error = False
        except Exception:
            self.storage_error = True
            _LOGGER.exception("Cannot persist Twinkly recovery outcome; cooldown retained")
        finally:
            self.publish()

    async def reload(self, *, discovery_ip=None):
        async with self.ctx["show"]._lifecycle_lock:
            if not self.reload_eligible(discovery_ip):
                return
            stamp = time()
            # Save before attempting reload. Failure to persist prohibits reload.
            try:
                await self.store.async_save({"last_attempt": stamp, "outcome": "attempted"})
            except Exception:
                self.last_attempt = stamp
                self.outcome = "storage_failed"
                self.storage_error = True
                _LOGGER.exception("Cannot persist Twinkly reload cooldown; reload suppressed")
                self.publish()
                return
            self.storage_error = False
            if not self.reload_eligible(discovery_ip):
                self.last_attempt = stamp
                self.outcome = "cancelled"
                await self.persist_outcome()
                return
            self.last_attempt = stamp
            self.outcome = "attempted"
            self.ctx["recovery_reloading"] = True
        # Never hold the lifecycle lock during unloading: Show.stop needs it.
        try:
            ok = await self.hass.config_entries.async_reload(self.entry_id)
            self.outcome = "reloaded" if ok else "failed"
        except asyncio.CancelledError:
            self.outcome = "cancelled"
            raise
        except Exception:
            self.outcome = "failed"
            _LOGGER.exception("Twinkly automatic reload failed")
        finally:
            self.ctx["recovery_reloading"] = False
            await self.persist_outcome()
