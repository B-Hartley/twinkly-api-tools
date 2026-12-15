"""Run the actual Home Assistant config and platform lifecycle without hardware."""

import json
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.twinkly_area_state.const import DOMAIN

INTEGRATION = f"custom_components.{DOMAIN}"
DEVICE = {"name": "Garden", "ip": "192.168.1.50"}
SECOND = {"name": "Porch", "ip": "192.168.1.51"}
GESTALT = {"mac": "00:11:22:33:44:55", "number_of_led": 100, "bytes_per_led": 3}
OFFLINE = {"ok": False, "error": "TimeoutError"}


@pytest.fixture(autouse=True)
def enable_component(enable_custom_integrations):
    """Discover the repository's integration."""


@pytest.fixture
def entry(hass):
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={"devices_json": json.dumps([DEVICE]), "inventory_explicit": True},
        unique_id=DOMAIN,
    )
    entry.add_to_hass(hass)
    return entry


@pytest.fixture
def query():
    with patch(
        f"{INTEGRATION}.query", return_value={"ok": True, "data": GESTALT}
    ) as query:
        yield query
