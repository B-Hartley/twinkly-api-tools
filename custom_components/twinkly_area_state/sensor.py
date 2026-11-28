"""Event-driven readiness for phone dashboards and physical show buttons."""
from homeassistant.components.sensor import SensorEntity
from homeassistant.helpers.entity import DeviceInfo

from .const import DOMAIN


async def async_setup_entry(hass, entry, async_add_entities):
    ctx = hass.data[DOMAIN][entry.entry_id]
    entities = [ChristmasShowStatus(entry.entry_id, ctx["show"])]
    if "soak" in ctx:
        entities.append(NetworkSoakStatus(entry.entry_id, ctx["soak"]))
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
        return {
            "programme": self.show.kind,
            "variant": self.show.variant,
            "ready": self.show.status == "ready" and prepared is not None,
            "audio_cleanup_pending": self.show._pending_audio_cleanup is not None,
            "soundtrack": prepared["plan"]["soundtrack"]["file"] if prepared else None,
            "ready_timeout_minutes": 15,
            "last_error": self.show.last_error,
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
                "unsupported": sum(r["unsupported"] for r in s.summary),
                "skipped": sum(r["skipped"] for r in s.summary),
                "results": s.summary, "endpoint_results": s.endpoint_summary,
                "report": s.report, "last_error": s.error}
