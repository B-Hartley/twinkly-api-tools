"""Bounded local history for completed or interrupted Symphony rehearsals."""
import logging

_LOGGER = logging.getLogger(__name__)
HISTORY_LIMIT = 10


class RehearsalHistory:
    def __init__(self, store):
        self.store = store
        self.reports = []
        self.storage_error = False

    async def load(self):
        try:
            data = await self.store.async_load() or {}
            reports = data.get("reports", [])
            if isinstance(reports, list):
                self.reports = [dict(r) for r in reports if isinstance(r, dict)
                                and r.get("outcome") in ("finished", "error", "cancelled")
                                and isinstance(r.get("ended_at"), str)][:HISTORY_LIMIT]
        except Exception:
            self.storage_error = True
            _LOGGER.exception("Could not load Symphony rehearsal history")

    async def record(self, report):
        self.reports = [dict(report), *self.reports][:HISTORY_LIMIT]
        try:
            await self.store.async_save({"reports": self.reports})
            self.storage_error = False
        except Exception:
            self.storage_error = True
            _LOGGER.exception("Could not save Symphony rehearsal history")
