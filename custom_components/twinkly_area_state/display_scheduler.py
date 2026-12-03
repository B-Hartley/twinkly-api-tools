"""Manage native movies without taking ownership of off or realtime groups."""
import asyncio
import logging
from dataclasses import asdict
from datetime import datetime
from time import monotonic
from zoneinfo import ZoneInfo

from .display_profile import DisplayProfile

_LOGGER = logging.getLogger(__name__)
BUSY = {"preparing", "ready", "starting", "running", "stopping"}


class DisplayScheduler:
    def __init__(self, hass, ctx, store):
        self.hass, self.ctx, self.store = hass, ctx, store
        self.profiles = {}
        self.runtime = {}
        self.task = None

    async def load(self):
        data = await self.store.async_load() or {}
        for key, value in data.items():
            try:
                self.profiles[key] = DisplayProfile(**value)
            except (TypeError, ValueError):
                _LOGGER.warning("Ignoring invalid display profile: %s", key)

    def groups(self):
        for group in self.ctx.get("virtual_groups", []):
            for entity in group.entities:
                if getattr(entity, "show_key", "") == getattr(entity, "entity_id", None) and len(group.members) > 1 and entity.entity_id.startswith("light.twinkly_"):
                    # Only the aggregate entity, never individual windows or bushes.
                    if getattr(entity, "_attr_unique_id", "").startswith("physical_group_"):
                        yield entity.entity_id, group

    def profile(self, key):
        return self.profiles.get(key, DisplayProfile())

    def now(self):
        return datetime.now(ZoneInfo(self.hass.config.time_zone))

    def idle(self):
        show = self.ctx["show"]
        return (show.status not in BUSY and not (show.task and not show.task.done())
                and not self.ctx["maintenance"].enabled
                and not getattr(self.ctx.get("mapping"), "enabled", False))

    def state(self, key):
        return self.runtime.setdefault(key, {"next": 0, "until": 0, "override": 0,
                                             "hour": None, "mode": "off"})

    async def configure(self, call):
        key = call.data["entity_id"]
        if key not in dict(self.groups()):
            raise ValueError("Expected a discovered physical group")
        profile = DisplayProfile(**{**asdict(self.profile(key)), **call.data["profile"]})
        updated = {**self.profiles, key: profile}
        await self.store.async_save({k: asdict(v) for k, v in updated.items()})
        self.profiles = updated
        self.state(key)["next"] = 0

    def manual(self, key, brightness=False, off=False):
        state = self.state(key)
        if off:
            state.update(until=0, override=0, next=0, mode="off")
        elif brightness:
            state["override"] = monotonic() + self.profile(key).override_minutes * 60

    async def flourish(self, call=None):
        if not self.idle():
            return False
        target = call.data.get("entity_id") if call else None
        now = self.now()
        started = False
        for key, group in self.groups():
            p = self.profile(key)
            if (target is None or target == key) and p.enabled and p.permits_flourish(now) and group.native_effect:
                self.state(key).update(until=monotonic() + p.flourish_seconds, next=0)
                started = True
        return started

    async def tick(self):
        show = self.ctx["show"]
        # Serialize with preparation/start/stop, but never hold the lock across sleeps.
        async with show._lifecycle_lock:
            if not self.idle():
                return
            now, clock = self.now(), monotonic()
            for key, group in self.groups():
                p, state = self.profile(key), self.state(key)
                if not p.enabled or not group.native_effect or group.active or group.error:
                    state.update(until=0, next=0, mode="off")
                    continue
                if not self.idle():
                    return
                hour = (now.date(), now.hour)
                if p.hourly_flourish and p.permits_flourish(now) and state["hour"] != hour:
                    state["hour"] = hour
                    if now.minute == 0:
                        state.update(until=clock + p.hourly_seconds, next=0)
                exciting = clock < state["until"] and p.permits_flourish(now)
                mode = "flourish" if exciting else "normal"
                changed = mode != state["mode"]
                current = group.native_effect
                effect = current
                if changed or clock >= state["next"]:
                    effect = p.next_movie(group.movies, current, exciting) or current
                level = (p.flourish_brightness if exciting else p.brightness(now))
                brightness = group.native_brightness if not exciting and clock < state["override"] else round(level * 255 / 100)
                try:
                    # Group method rechecks state inside the controller lock.
                    applied = await group.scheduled_movie(current, effect, brightness)
                    if applied:
                        if changed or clock >= state["next"]:
                            state["next"] = clock + (p.flourish_movie_seconds if exciting else p.movie_seconds)
                        state["mode"] = mode
                except Exception:
                    _LOGGER.exception("Display scheduler failed for %s", key)
                    state["next"] = clock + 60

    async def run(self):
        while True:
            try:
                await self.tick()
            except Exception:
                _LOGGER.exception("Display scheduler tick failed")
            await asyncio.sleep(5)

    def start(self):
        self.task = self.hass.async_create_background_task(self.run(), "Twinkly display scheduler")

    async def close(self):
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
            self.task = None
