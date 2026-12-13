"""Event-driven readiness for phone dashboards and physical show buttons."""
from homeassistant.components.sensor import SensorEntity
from homeassistant.helpers.entity import DeviceInfo

from .const import DOMAIN


async def async_setup_entry(hass, entry, async_add_entities):
    ctx = hass.data[DOMAIN][entry.entry_id]
    entities = [ChristmasShowStatus(entry.entry_id, ctx["show"])]
    if "soak" in ctx:
        entities.append(NetworkSoakStatus(entry.entry_id, ctx["soak"]))
    if "display_scheduler" in ctx:
        entities.append(DisplayStatus(entry.entry_id, ctx["display_scheduler"]))
    async_add_entities(entities)


class ChristmasShowStatus(SensorEntity):
    _attr_has_entity_name = True
    _attr_name = "Christmas show status"
    _attr_icon = "mdi:movie-open-play"
    _attr_should_poll = False

    def __init__(self, entry_id, show):
        self.show = show
        self.entity_id = "sensor.twinkly_christmas_show_status"
        self._attr_unique_id = f"{entry_id}_christmas_show_status"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)}, name="Twinkly Area Manager",
            manufacturer="Community", model="Area capture and verification")

    async def async_added_to_hass(self):
        self.async_on_remove(self.show.add_listener(self.async_write_ha_state))

    @property
    def native_value(self):
        return self.show.status

    @property
    def extra_state_attributes(self):
        prepared = self.show.prepared
        history = getattr(self.show, "ctx", {}).get("rehearsal_history")
        return {
            "programme": self.show.kind,
            "variant": self.show.variant,
            "ready": self.show.status == "ready" and prepared is not None,
            "audio_cleanup_pending": self.show._pending_audio_cleanup is not None,
            "soundtrack": prepared["plan"]["soundtrack"]["file"] if prepared else None,
            "ready_timeout_minutes": 15,
            "last_error": self.show.last_error,
            "rehearsal_report": getattr(self.show, "rehearsal_report", None),
            "rehearsal_history": list(history.reports) if history else [],
            "rehearsal_storage_error": history.storage_error if history else False,
            "live_symphony": getattr(self.show, "live_symphony", None) if self.show.status == "running" else None,
            "house_light_warnings": list(self.show.house_lights.warnings) if self.show.house_lights else [],
        }


class NetworkSoakStatus(SensorEntity):
    _attr_has_entity_name = True
    _attr_name = "Network soak status"
    _attr_icon = "mdi:network-strength-3"
    _attr_should_poll = False

    def __init__(self, entry_id, soak):
        self.soak = soak
        self.entity_id = "sensor.twinkly_network_soak_status"
        self._attr_unique_id = f"{entry_id}_network_soak_status"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)}, name="Twinkly Area Manager",
            manufacturer="Community", model="Area capture and verification")

    async def async_added_to_hass(self):
        self.async_on_remove(self.soak.add_listener(self.async_write_ha_state))

    @property
    def native_value(self):
        return self.soak.status

    @property
    def extra_state_attributes(self):
        s = self.soak
        return {"progress_pct": s.progress, "controllers": s.controller_count,
                "requests": sum(r["requests"] for r in s.summary),
                "errors": sum(r["errors"] for r in s.summary),
                "network_errors": sum(r["network_errors"] for r in s.summary),
                "auth_errors": sum(r["auth_errors"] for r in s.summary),
                "api_errors": sum(r["api_errors"] for r in s.summary),
                "unsupported": sum(r["unsupported"] for r in s.summary),
                "skipped": sum(r["skipped"] for r in s.summary),
                "results": s.summary, "endpoint_results": s.endpoint_summary,
                "report": s.report, "last_error": s.error}


class DisplayStatus(SensorEntity):
    """Expose per-group schedule, actual playback and configuration."""
    _attr_has_entity_name = True
    _attr_name = "Display status"
    _attr_icon = "mdi:string-lights"
    _attr_should_poll = False

    def __init__(self, entry_id, scheduler):
        self.scheduler = scheduler
        self._attr_unique_id = f"{entry_id}_display_status"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)}, name="Twinkly Area Manager",
            manufacturer="Community", model="Area capture and verification")

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.scheduler.status_callback = self.async_write_ha_state

    async def async_will_remove_from_hass(self):
        self.scheduler.status_callback = None
        await super().async_will_remove_from_hass()

    @property
    def native_value(self):
        if self.scheduler.ctx.get("unloading"):
            return "unload_pending"
        return "idle" if self.scheduler.idle() else "suspended"

    @property
    def extra_state_attributes(self):
        from dataclasses import asdict
        from time import monotonic
        scheduler = self.scheduler
        now, clock = scheduler.now(), monotonic()
        from .flourish_library import DURATIONS, PALETTES, zones_for
        recovery = scheduler.ctx.get("recovery")
        # Discovery is a snapshot, not a live heartbeat. During maintenance
        # report suspension rather than presenting old devices as managed.
        discovery = scheduler.ctx.get("discovery", {"status": "not_scanned"})
        if scheduler.ctx["maintenance"].enabled:
            discovery = {**discovery, "status": "maintenance"}
        return {"discovery": discovery,
                "startup_configuration": scheduler.startup_configuration(),
                "unloading": bool(scheduler.ctx.get("unloading")),
                "unload_errors": list(scheduler.ctx.get("unload_errors", [])),
                "recovery": {"last_attempt": recovery.last_attempt, "outcome": recovery.outcome,
                             "storage_error": recovery.storage_error,
                             "last_discovery_probe": recovery.last_probe} if recovery else {}, "displays": {
            key: {
                "mode": scheduler.state(key)["mode"],
                "movie": group.native_effect,
                "active_flourish": scheduler.state(key).get("last_flourish") if getattr(group, "flourish_render", None) else None,
                "active_palette": scheduler.state(key).get("last_palette") if getattr(group, "flourish_render", None) else None,
                "group_uid": (next(iter({m.get("uid") for m in group.members})) if group.members and len({m.get("uid") for m in group.members}) == 1 else None),
                "available_flourishes": [name for name in DURATIONS if zones_for(group, name)],
                "available_palettes": list(PALETTES),
                "daylight_blocked": scheduler.state(key).get("daylight_block", scheduler.state(key).get("daylight_candidate", False)),
                "flourish_allowed_now": scheduler.profile(key).permits_flourish(now),
                "brightness_pct": round(group.native_brightness * 100 / 255) if group.native_effect else (scheduler.profile(key).flourish_brightness if getattr(group, "flourish_render", None) else None),
                "schedule_kind": scheduler.profile(key).schedule_kind(now),
                "active_schedule": asdict(scheduler.profile(key).schedule_for(now)),
                "within_display_hours": scheduler.profile(key).permits_display(now),
                "manual_off_today": scheduler.manual_hold_active(key, now),
                "startup_storage_status": scheduler.hold_storage_status,
                "startup": scheduler.startup_diagnostics(key, group, now, clock),
                "playback": scheduler.playback_diagnostics(key, group, clock),
                "scheduled_brightness_pct": scheduler.profile(key).brightness(now),
                "next_movie_seconds": max(0, round(scheduler.state(key)["next"] - clock)),
                "flourish_remaining_seconds": max(0, round(scheduler.state(key)["until"] - clock)),
                "override_remaining_seconds": max(0, round(scheduler.state(key)["override"] - clock)),
                "available_movies": sorted(group.movies),
                "communication_failures": scheduler.state(key).get("communication_failures", 0),
                "retry_seconds": max(0, round(scheduler.state(key).get("retry_at", 0)-clock)),
                "transport_failure_seconds": max(0, round(clock-scheduler.state(key)["transport_failure_since"])) if "transport_failure_since" in scheduler.state(key) else 0,
                "controller_health": group.controller_health() if hasattr(group, "controller_health") else [],
                "stream_recovery": getattr(group, "_stream_recovery", None),
                "topology_changed": bool(getattr(group, "_stream_topology_changed", None)),
                "profile_status": scheduler.profile_status(key),
                "profile": asdict(scheduler.profile(key)),
            } for key, group in scheduler.groups()
        }}
