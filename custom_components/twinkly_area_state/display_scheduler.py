"""Manage native movies without taking ownership of off or realtime groups."""
import asyncio
import logging
from dataclasses import asdict
from datetime import datetime
from time import monotonic
from zoneinfo import ZoneInfo

from .display_profile import DisplayProfile
from .flourish_library import DURATIONS, PALETTES, choose, zones_for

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
                if getattr(entity, "entity_id", None) and len(group.members) > 1:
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

    def daylight_blocked(self, key):
        p = self.profile(key)
        if not p.daylight_enabled or self.hass is None:
            self.state(key).pop("daylight_block", None)
            self.state(key).pop("daylight_candidate", None)
            return False
        sensor = self.hass.states.get(p.daylight_sensor)
        try:
            bright = float(sensor.state) >= p.daylight_lux
        except (AttributeError, ValueError, TypeError):
            return self.state(key).get("daylight_block", False)
        state = self.state(key)
        clock = monotonic()
        if "daylight_block" not in state:
            state["daylight_block"] = bright
        if state.get("daylight_candidate") != bright:
            state.update(daylight_candidate=bright, daylight_since=clock)
        if clock - state["daylight_since"] >= p.daylight_minutes * 60:
            state["daylight_block"] = bright
        return state.get("daylight_block", bright)

    def notify(self):
        callback = getattr(self, "status_callback", None)
        if callback:
            callback()

    async def configure(self, call):
        key = call.data["entity_id"]
        if key not in dict(self.groups()):
            raise ValueError("Expected a discovered physical group")
        profile = DisplayProfile(**{**asdict(self.profile(key)), **call.data["profile"]})
        updated = {**self.profiles, key: profile}
        await self.store.async_save({k: asdict(v) for k, v in updated.items()})
        self.profiles = updated
        self.state(key)["next"] = 0
        self.state(key).pop("daylight_candidate", None)
        self.notify()

    def manual(self, key, brightness=False, off=False):
        state = self.state(key)
        if off:
            state.pop("daylight_resume", None)
            state.pop("custom", None)
            state.update(until=0, override=0, next=0, mode="off")
        elif brightness:
            state["override"] = monotonic() + self.profile(key).override_minutes * 60

    async def flourish(self, call=None):
        if not self.idle():
            if call:
                raise ValueError("Flourish unavailable during a show or maintenance")
            return False
        target = call.data.get("entity_id") if call else None
        now = self.now()
        requested = call.data.get("flourish") if call else None
        if requested and requested not in DURATIONS:
            raise ValueError("Unknown custom flourish")
        started = False
        for key, group in self.groups():
            p = self.profile(key)
            if (target is None or target == key) and p.enabled and p.permits_flourish(now) and (group.native_effect or self.state(key).get("custom")) and not self.daylight_blocked(key):
                self.state(key).update(until=monotonic() + p.flourish_seconds, next=0)
                self.state(key)["requested_flourish"] = requested
                started = True
        self.notify()
        if call and not started:
            raise ValueError("Flourish unavailable: check operating hours, daylight, enabled setting and movie playback")
        return started

    async def stop_flourish(self, call):
        target = call.data.get("entity_id")
        for key, group in self.groups():
            if target is None or target == key:
                self.state(key).update(until=0, next=0)
                self.state(key).pop("requested_flourish", None)
        await self.tick()
        self.notify()

    async def tick(self):
        show = self.ctx["show"]
        # Serialize with preparation/start/stop, but never hold the lock across sleeps.
        async with show._lifecycle_lock:
            if not self.idle():
                return
            now, clock = self.now(), monotonic()
            for key, group in self.groups():
                p, state = self.profile(key), self.state(key)
                blocked = self.daylight_blocked(key)
                render = getattr(group, "flourish_render", None)
                if state.get("custom") is not None:
                    if not render or render[0] is not state["custom"]:
                        state.update(custom=None, until=0, next=0)
                        continue
                    if blocked or not p.enabled or not p.permits_flourish(now) or clock >= min(state["custom_end"], state["until"]):
                        level = state["custom_previous_level"] if clock < state["override"] else round(p.brightness(now)*255/100)
                        await group.end_flourish(state["custom"], level, restore=not blocked)
                        state.update(custom=None, next=clock+p.flourish_movie_seconds, mode="daylight" if blocked else "normal")
                        if blocked:
                            state["daylight_resume"] = render[-1][0]
                            state["until"] = 0
                    else:
                        state["mode"] = "flourish"
                    continue
                if blocked and group.native_effect and p.enabled:
                    state["daylight_resume"] = group.native_effect
                    await group.native_off()
                    state.update(until=0, next=0, mode="daylight")
                    continue
                if not p.enabled or group.active or group.native_effect:
                    state.pop("daylight_resume", None)
                if (not blocked and p.enabled and not group.native_effect and not group.active
                        and not group.error and state.get("daylight_resume")):
                    # Only resume a movie that this scheduler suspended, and only
                    # within the normal display day. Never revive an overnight shutdown.
                    movie = state.pop("daylight_resume")
                    if p.morning_start <= now.strftime("%H:%M") < p.evening_end:
                        await group.play_movie(movie, round(p.brightness(now)*255/100))
                        state.update(mode="normal", next=clock+p.movie_seconds)
                        continue
                if not p.enabled or not group.native_effect or group.active or group.error:
                    state.update(until=0, next=0, mode="daylight" if blocked else "off")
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
                if exciting and clock >= state["next"] and hasattr(group, "begin_flourish"):
                    options = {name: zones_for(group, name) for name in p.custom_flourishes}
                    options = {name: zones for name, zones in options.items() if zones}
                    requested = state.pop("requested_flourish", None)
                    name = requested if requested in options else choose(options, state.get("last_flourish"))
                    if name:
                        palette = choose(p.palettes or tuple(PALETTES), state.get("last_palette"))
                        duration = min(DURATIONS[name], state["until"]-clock)
                        previous_level = group.native_brightness
                        try:
                            token = await group.begin_flourish(group.native_effect, name, options[name], PALETTES[palette], duration, round(p.flourish_brightness*255/100))
                        except Exception:
                            _LOGGER.exception("Custom flourish failed for %s", key)
                            state.update(until=0, next=clock+60)
                            continue
                        if token is not None:
                            state.update(custom=token, custom_end=clock+duration,
                                         custom_previous_level=previous_level,
                                         last_flourish=name, last_palette=palette, mode="flourish")
                            continue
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
            self.notify()
            await asyncio.sleep(5)

    def start(self):
        self.task = self.hass.async_create_background_task(self.run(), "Twinkly display scheduler")

    async def close(self):
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
            self.task = None
