"""Configure one Area Manager with an explicit local controller inventory."""

from __future__ import annotations

import json

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import selector
from homeassistant.helpers.storage import Store

from .cloud_session import CloudSession
from .connectivity import probe_controllers
from .const import CONF_DEVICES_JSON, CONF_INVENTORY_EXPLICIT, DOMAIN
from .inventory import (
    configured_twinkly_devices,
    removed_controller_ips,
    validate_devices,
)
from .runtime import TwinklyConfigEntry

MULTILINE = selector.TextSelector(selector.TextSelectorConfig(multiline=True))
BOOLEAN = selector.BooleanSelector()


async def _check(
    hass: HomeAssistant, devices: list[dict[str, str]]
) -> tuple[str | None, str]:
    """Reject duplicate identities even if their configured IP addresses differ."""
    probes = await probe_controllers(hass, devices)
    seen = set()
    results = []
    for device in devices:
        probe = probes[device["ip"]]
        if probe.error:
            return probe.error, device["name"]
        if probe.mac in seen:
            return "duplicate_controller", device["name"]
        seen.add(probe.mac)
        results.append(f"{device['name']} ({probe.gestalt['number_of_led']} LEDs)")
    return None, ", ".join(results)


class TwinklyAreaStateConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Select native Twinkly controllers or enter private LAN addresses."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: TwinklyConfigEntry):
        return TwinklyCloudOptionsFlow()

    async def async_step_user(self, user_input=None):
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        self._native = configured_twinkly_devices(
            self.hass.config_entries.async_entries("twinkly")
        )
        if self._native:
            return await self.async_step_native(user_input)
        return await self.async_step_manual(user_input)

    def _create(self, devices):
        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title="Twinkly Area Manager",
            data={
                CONF_DEVICES_JSON: json.dumps(devices),
                CONF_INVENTORY_EXPLICIT: True,
            },
        )

    async def async_step_native(self, user_input=None):
        errors = {}
        detail = ""
        selected = [d["ip"] for d in self._native]
        if user_input is not None:
            if user_input["manual_setup"]:
                return await self.async_step_manual()
            selected = user_input["selected_ips"]
            picked = [d for d in self._native if d["ip"] in selected]
            if not picked or len(picked) != len(selected):
                errors["base"] = "invalid_devices"
            else:
                error, detail = await _check(self.hass, picked)
                if not error:
                    return self._create(picked)
                errors["base"] = error
        options = [
            {"label": f"{d['name']} ({d['ip']})", "value": d["ip"]}
            for d in self._native
        ]
        return self.async_show_form(
            step_id="native",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        "selected_ips", default=selected
                    ): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=options,
                            multiple=True,
                            mode=selector.SelectSelectorMode.LIST,
                        )
                    ),
                    vol.Optional("manual_setup", default=False): BOOLEAN,
                }
            ),
            description_placeholders={"controller": detail},
            errors=errors,
        )

    async def async_step_manual(self, user_input=None):
        errors = {}
        detail = ""
        if user_input is not None:
            try:
                raw = user_input.get(CONF_DEVICES_JSON)
                if raw and (user_input.get("name") or user_input.get("ip")):
                    raise ValueError
                devices = validate_devices(raw or json.dumps([user_input]))
            except (TypeError, ValueError):
                errors["base"] = "invalid_devices"
            else:
                error, detail = await _check(self.hass, devices)
                if not error:
                    return self._create(devices)
                errors["base"] = error
        schema = vol.Schema(
            {
                vol.Optional("name"): selector.TextSelector(),
                vol.Optional("ip"): selector.TextSelector(),
                vol.Optional(CONF_DEVICES_JSON): MULTILINE,
            }
        )
        return self.async_show_form(
            step_id="manual",
            data_schema=self.add_suggested_values_to_schema(schema, user_input),
            description_placeholders={"controller": detail},
            errors=errors,
        )


class TwinklyCloudOptionsFlow(config_entries.OptionsFlow):
    """Edit the inventory or manage the independent, optional cloud session."""

    async def async_step_init(self, user_input=None):
        return self.async_show_menu(
            step_id="init", menu_options=["controllers", "cloud"]
        )

    async def async_step_controllers(self, user_input=None):
        entry = self.config_entry
        errors = {}
        detail = ""
        raw = entry.data.get(CONF_DEVICES_JSON, "")
        try:
            current = validate_devices(raw)
            raw = json.dumps(current, indent=2)
        except (ValueError, TypeError):
            current = []
            raw = ""
        if user_input is not None:
            raw = user_input[CONF_DEVICES_JSON]
            try:
                devices = validate_devices(raw)
            except (ValueError, TypeError):
                errors["base"] = "invalid_devices"
            else:
                # The lock also applies to options opened while the entry is unloaded.
                maintenance = getattr(entry, "runtime_data", {}).get("maintenance")
                if maintenance is None:
                    saved = await Store(
                        self.hass, 1, f"{DOMAIN}.maintenance.{entry.entry_id}"
                    ).async_load()
                    locked = (saved or {}).get("enabled")
                else:
                    locked = maintenance.enabled
                if locked:
                    errors["base"] = "maintenance"
                elif (
                    not user_input["test_only"]
                    and removed_controller_ips(current, devices)
                    and not user_input["confirm_removal"]
                ):
                    errors["base"] = "confirm_removal"
                else:
                    error, detail = await _check(self.hass, devices)
                    if error:
                        errors["base"] = error
                    elif not user_input["test_only"]:
                        changed = self.hass.config_entries.async_update_entry(
                            entry,
                            data={
                                **entry.data,
                                CONF_DEVICES_JSON: json.dumps(devices),
                                CONF_INVENTORY_EXPLICIT: True,
                            },
                        )
                        if changed:
                            self.hass.config_entries.async_schedule_reload(
                                entry.entry_id
                            )
                        return self.async_create_entry(
                            title="", data=dict(entry.options)
                        )
        return self.async_show_form(
            step_id="controllers",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_DEVICES_JSON, default=raw): MULTILINE,
                    vol.Optional("test_only", default=False): BOOLEAN,
                    vol.Optional("confirm_removal", default=False): BOOLEAN,
                }
            ),
            errors=errors,
            description_placeholders={"results": detail},
        )

    async def async_step_cloud(self, user_input=None):
        errors = {}
        if user_input is not None:
            entry = self.config_entry
            cloud = getattr(entry, "runtime_data", {}).get("cloud") or CloudSession(
                self.hass, entry.entry_id
            )
            try:
                if user_input["forget"]:
                    await cloud.forget()
                else:
                    if not user_input.get("username") or not user_input.get("password"):
                        raise HomeAssistantError("Both email and password are required")
                    await cloud.login(user_input["username"], user_input["password"])
                return self.async_create_entry(title="", data=dict(entry.options))
            except HomeAssistantError:
                errors["base"] = "cloud_auth_failed"
        return self.async_show_form(
            step_id="cloud",
            data_schema=vol.Schema(
                {
                    vol.Optional("username"): selector.TextSelector(
                        selector.TextSelectorConfig(
                            type=selector.TextSelectorType.EMAIL
                        )
                    ),
                    vol.Optional("password"): selector.TextSelector(
                        selector.TextSelectorConfig(
                            type=selector.TextSelectorType.PASSWORD
                        )
                    ),
                    vol.Optional("forget", default=False): BOOLEAN,
                }
            ),
            errors=errors,
        )
