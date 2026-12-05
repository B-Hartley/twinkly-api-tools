"""Last-resort recovery; never replay a performance."""
import logging
from time import time, monotonic
from .recovery_policy import eligible

_LOGGER = logging.getLogger(__name__)

class Recovery:
    def __init__(self, hass, ctx, scheduler, store, entry_id):
        self.hass, self.ctx, self.scheduler = hass, ctx, scheduler
        self.store, self.entry_id = store, entry_id
        self.last_attempt = None
        self.outcome = "never"
        self.task = None

    async def load(self):
        data = await self.store.async_load() or {}
        value = data.get("last_attempt")
        self.last_attempt = float(value) if type(value) in (int, float) else None
        self.outcome = data.get("outcome", "never")

    def consider(self):
        if self.task is not None and not self.task.done():
            return
        if eligible(self.ctx, self.scheduler, monotonic(), time(), self.last_attempt):
            # A hass-level task is not owned by the scheduler being unloaded.
            self.task = self.hass.async_create_task(self.reload())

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
                _LOGGER.exception("Cannot persist Twinkly reload cooldown; reload suppressed")
                return
            if not eligible(self.ctx, self.scheduler, monotonic(), time(), self.last_attempt):
                self.last_attempt = stamp
                self.outcome = "cancelled"
                await self.store.async_save({"last_attempt": stamp, "outcome": self.outcome})
                return
            self.last_attempt = stamp
            self.outcome = "attempted"
            self.ctx["recovery_reloading"] = True
        # Never hold the lifecycle lock during unloading: Show.stop needs it.
        try:
            ok = await self.hass.config_entries.async_reload(self.entry_id)
            self.outcome = "reloaded" if ok else "failed"
        except Exception:
            self.outcome = "failed"
            _LOGGER.exception("Twinkly automatic reload failed")
        finally:
            self.ctx["recovery_reloading"] = False
            await self.store.async_save({"last_attempt": stamp, "outcome": self.outcome})
            from .const import DOMAIN
            current = self.hass.data.get(DOMAIN, {}).get(self.entry_id, {})
            recovery = current.get("recovery")
            if recovery is not None and recovery is not self:
                recovery.last_attempt = stamp
                recovery.outcome = self.outcome
                recovery.scheduler.notify()
            else:
                self.scheduler.notify()

