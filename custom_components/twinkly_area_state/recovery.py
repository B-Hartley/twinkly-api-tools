"""Last-resort recovery; never replay a performance."""
import asyncio
import logging
from math import isfinite
from time import time, monotonic
from .const import DOMAIN
from .recovery_policy import eligible

_LOGGER = logging.getLogger(__name__)


class Recovery:
    def __init__(self, hass, ctx, scheduler, store, entry_id):
        self.hass, self.ctx, self.scheduler = hass, ctx, scheduler
        self.store, self.entry_id = store, entry_id
        self.last_attempt = None
        self.outcome = "never"
        self.storage_error = False
        self.task = None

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

    def consider(self):
        if self.task is not None and not self.task.done():
            return
        if eligible(self.ctx, self.scheduler, monotonic(), time(), self.last_attempt):
            # A hass-level task is not owned by the scheduler being unloaded.
            self.task = self.hass.async_create_task(self.reload())

    def publish(self):
        # A successful reload replaces the recovery instance. Its persisted
        # pre-reload stamp remains valid even if the final outcome write fails.
        current = self.hass.data.get(DOMAIN, {}).get(self.entry_id, {})
        recovery = current.get("recovery", self)
        recovery.last_attempt = self.last_attempt
        recovery.outcome = self.outcome
        recovery.storage_error = self.storage_error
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

    async def reload(self):
        async with self.ctx["show"]._lifecycle_lock:
            if not eligible(self.ctx, self.scheduler, monotonic(), time(), self.last_attempt):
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
            if not eligible(self.ctx, self.scheduler, monotonic(), time(), self.last_attempt):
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
