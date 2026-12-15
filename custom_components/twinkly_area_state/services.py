"""Register the action contract once, independently of controller availability."""

import voluptuous as vol
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError

from .const import DOMAIN
from .show import SHOW_VARIANTS

EMPTY_SCHEMA = vol.Schema({})
STATE_NAME = vol.All(str, vol.Match(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$"))
SHOW_SCHEMA = vol.Schema(
    {
        # Omitted Start fields must inherit the prepared session, not schema defaults.
        vol.Optional("variant"): vol.In((*SHOW_VARIANTS, "symphony")),
        vol.Optional("audio"): bool,
        vol.Optional("audio_base"): str,
        vol.Optional("brightness_pct"): vol.All(
            vol.Coerce(int), vol.Range(min=0, max=100)
        ),
        vol.Optional("symphony_house"): bool,
        vol.Optional("symphony_car"): bool,
        vol.Optional("guest_advance_ms"): vol.All(int, vol.Range(min=0, max=3000)),
        vol.Optional("farewell_advance_ms"): vol.All(int, vol.Range(min=0, max=3000)),
        vol.Optional("house_brightness_pct"): vol.All(
            vol.Coerce(int), vol.Range(min=0, max=100)
        ),
        vol.Optional("volume"): vol.All(vol.Coerce(float), vol.Range(min=0, max=1)),
        vol.Optional("offset_ms"): vol.All(
            vol.Coerce(int), vol.Range(min=-2000, max=2000)
        ),
    }
)

COUNTDOWN_SCHEMA = vol.Schema(
    {
        key: validator
        for key, validator in SHOW_SCHEMA.schema.items()
        if str(key) in {"audio", "audio_base", "brightness_pct", "volume", "offset_ms"}
    }
)

ACTION_SCHEMAS = {
    "capture_layout_diagnostics": EMPTY_SCHEMA,
    "capture_groups": vol.Schema(
        {vol.Optional("group_uid"): str, vol.Optional("overwrite", default=False): bool}
    ),
    "replace_group_reference": vol.Schema({vol.Required("confirmation"): str}),
    "capture_3d_maps": EMPTY_SCHEMA,
    "import_3d_maps": vol.Schema(
        {
            vol.Optional("overwrite", default=False): bool,
            vol.Optional("allow_unverified", default=False): bool,
            vol.Optional("confirmation", default=""): str,
        }
    ),
    "verify_archives": EMPTY_SCHEMA,
    "save_state": vol.Schema({vol.Required("name"): STATE_NAME}),
    "restore_state": vol.Schema({vol.Required("name"): STATE_NAME}),
    "office_window_plan": vol.Schema(
        {
            vol.Required("name"): STATE_NAME,
            vol.Required("left"): str,
            vol.Required("right"): str,
        }
    ),
    "refresh_movies": EMPTY_SCHEMA,
    "rescan_controllers": EMPTY_SCHEMA,
    "verify_cloud_session": EMPTY_SCHEMA,
    "resume_movie": EMPTY_SCHEMA,
    "start_network_soak": vol.Schema(
        {
            vol.Optional("duration_minutes", default=60): vol.All(
                vol.Coerce(int), vol.In([15, 30, 60, 120])
            ),
            vol.Optional("interval_seconds", default=5): vol.All(
                vol.Coerce(int), vol.Range(min=2, max=60)
            ),
        }
    ),
    "stop_network_soak": EMPTY_SCHEMA,
    "configure_display": vol.Schema(
        {vol.Required("entity_id"): str, vol.Required("profile"): dict}
    ),
    "clear_brightness_override": vol.Schema({vol.Required("entity_id"): str}),
    "display_flourish": vol.Schema(
        {vol.Optional("entity_id"): str, vol.Optional("flourish"): str}
    ),
    "stop_display_flourish": vol.Schema({vol.Optional("entity_id"): str}),
    "match_visitor_colours": EMPTY_SCHEMA,
    "test_visitor_speaker": EMPTY_SCHEMA,
    "visitor_button": EMPTY_SCHEMA,
    "prepare_christmas_show": SHOW_SCHEMA,
    "prepare_countdown": COUNTDOWN_SCHEMA,
    "start_prepared_show": EMPTY_SCHEMA,
    "start_christmas_show": SHOW_SCHEMA,
    "start_countdown": COUNTDOWN_SCHEMA,
    "start_countdown_test": COUNTDOWN_SCHEMA,
    "stop_countdown_test": EMPTY_SCHEMA,
    "stop_christmas_show": EMPTY_SCHEMA,
}


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Resolve the current entry for each call, including after a reload."""

    async def handle(call: ServiceCall) -> None:
        entries = hass.config_entries.async_loaded_entries(DOMAIN)
        if len(entries) != 1 or entries[0].runtime_data.get("unloading"):
            raise ServiceValidationError(
                "Twinkly Area Manager is unavailable. Check the integration status and retry."
            )
        handler = entries[0].runtime_data["actions"][call.service]
        try:
            await handler(call)
        except ValueError as exc:
            raise ServiceValidationError(str(exc)) from exc

    for name, schema in ACTION_SCHEMAS.items():
        hass.services.async_register(DOMAIN, name, handle, schema=schema)
