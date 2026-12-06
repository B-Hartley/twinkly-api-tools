"""Serve the public card bundle without modifying user dashboard storage."""
from pathlib import Path
import logging

_LOGGER = logging.getLogger(__name__)
RESOURCE_URL = "/twinkly_area_state/frontend/twinkly-dashboard.js"

async def register_dashboard_assets(hass):
    from homeassistant.components.http import StaticPathConfig
    key = "twinkly_area_state_dashboard_registered"
    if hass.data.get(key):
        return
    bundle = Path(__file__).parent / "frontend" / "twinkly-dashboard.js"
    if not await hass.async_add_executor_job(bundle.is_file):
        _LOGGER.warning("Bundled Twinkly dashboard missing; existing dashboard resources unchanged")
        return
    await hass.http.async_register_static_paths([
        StaticPathConfig(RESOURCE_URL, str(bundle), False)
    ])
    hass.data[key] = True
