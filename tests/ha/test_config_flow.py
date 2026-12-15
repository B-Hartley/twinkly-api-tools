"""Exercise config and options through Home Assistant's flow managers."""

import json
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.twinkly_area_state.const import DOMAIN
from conftest import DEVICE, GESTALT, INTEGRATION, OFFLINE, SECOND


@pytest.fixture(autouse=True)
def setup_entry():
    with patch(f"{INTEGRATION}.async_setup_entry", return_value=True) as setup:
        yield setup


async def start(hass):
    return await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})


async def options(hass, entry, step="controllers"):
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    assert flow["type"] is FlowResultType.MENU
    return await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": step}
    )


async def test_manual(hass, query, setup_entry):
    form = await start(hass)
    assert form["step_id"] == "manual"
    for invalid in (
        {},
        {"devices_json": "bad"},
        {**DEVICE, "devices_json": "[]"},
        {**DEVICE, "ip": "127.0.0.1"},
    ):
        form = await hass.config_entries.flow.async_configure(form["flow_id"], invalid)
        assert form["errors"] == {"base": "invalid_devices"}
    query.assert_not_awaited()
    for reply, reason in [
        (OFFLINE, "cannot_connect"),
        ({"ok": True, "data": {}}, "invalid_controller"),
        ({"ok": True, "data": []}, "invalid_controller"),
    ]:
        query.return_value = reply
        form = await hass.config_entries.flow.async_configure(form["flow_id"], DEVICE)
        assert form["errors"] == {"base": reason}
    query.return_value = {"ok": True, "data": GESTALT}
    result = await hass.config_entries.flow.async_configure(form["flow_id"], DEVICE)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == DOMAIN
    assert result["data"] == {
        "devices_json": json.dumps([DEVICE]),
        "inventory_explicit": True,
    }
    await hass.async_block_till_done()
    setup_entry.assert_awaited_once()
    for call in query.await_args_list:
        assert call.args[2] == "/xled/v1/gestalt"
        assert not call.kwargs
    assert (await start(hass))["reason"] == "single_instance_allowed"


async def test_multiple_addresses_and_duplicate_mac(hass, query):
    form = await start(hass)
    data = {"devices_json": json.dumps([DEVICE, SECOND])}
    form = await hass.config_entries.flow.async_configure(form["flow_id"], data)
    assert form["errors"] == {"base": "duplicate_controller"}
    query.side_effect = [
        {"ok": True, "data": GESTALT},
        {"ok": True, "data": {**GESTALT, "mac": "001122334456"}},
    ]
    result = await hass.config_entries.flow.async_configure(form["flow_id"], data)
    assert json.loads(result["data"]["devices_json"]) == [DEVICE, SECOND]
    await hass.async_block_till_done()


@pytest.mark.parametrize("manual", [True, False])
async def test_native(hass, query, manual):
    for device in (DEVICE, SECOND):
        MockConfigEntry(
            domain="twinkly", title=device["name"], data={"host": device["ip"]}
        ).add_to_hass(hass)
    form = await start(hass)
    assert form["step_id"] == "native"
    configure = hass.config_entries.flow.async_configure
    if manual:
        form = await configure(form["flow_id"], {"manual_setup": True})
        assert form["step_id"] == "manual"
        query.assert_not_awaited()
        result = await configure(form["flow_id"], DEVICE)
    else:
        form = await configure(form["flow_id"], {"selected_ips": []})
        assert form["errors"] == {"base": "invalid_devices"}
        query.side_effect = [TimeoutError(), {"ok": True, "data": GESTALT}]
        selected = {"selected_ips": [DEVICE["ip"]]}
        form = await configure(form["flow_id"], selected)
        assert form["errors"] == {"base": "cannot_connect"}
        result = await configure(form["flow_id"], selected)
    assert json.loads(result["data"]["devices_json"]) == [DEVICE]
    await hass.async_block_till_done()


async def test_options(hass, entry, query):
    form = await options(hass, entry)
    configure = hass.config_entries.options.async_configure
    form = await configure(form["flow_id"], {"devices_json": "junk"})
    assert form["errors"] == {"base": "invalid_devices"}
    change = {"devices_json": json.dumps([SECOND])}
    form = await configure(form["flow_id"], change)
    assert form["errors"] == {"base": "confirm_removal"}
    query.assert_not_awaited()
    query.return_value = OFFLINE
    form = await configure(form["flow_id"], {**change, "confirm_removal": True})
    assert form["errors"] == {"base": "cannot_connect"}
    query.return_value = {"ok": True, "data": GESTALT}
    form = await configure(form["flow_id"], {**change, "test_only": True})
    assert "Porch (100 LEDs)" in form["description_placeholders"]["results"]
    assert json.loads(entry.data["devices_json"]) == [DEVICE]
    with patch.object(hass.config_entries, "async_schedule_reload") as reload:
        result = await configure(form["flow_id"], {**change, "confirm_removal": True})
        assert result["type"] is FlowResultType.CREATE_ENTRY
        reload.assert_called_once_with(entry.entry_id)
        assert json.loads(entry.data["devices_json"]) == [SECOND]
        form = await options(hass, entry)
        await configure(form["flow_id"], change)
        reload.assert_called_once()


async def test_options_repair_and_maintenance(hass, entry, query):
    hass.config_entries.async_update_entry(entry, data={"devices_json": "broken"})
    entry.runtime_data = {"maintenance": AsyncMock(enabled=True)}
    form = await options(hass, entry)
    data = {"devices_json": json.dumps([DEVICE])}
    form = await hass.config_entries.options.async_configure(form["flow_id"], data)
    assert form["errors"] == {"base": "maintenance"}
    query.assert_not_awaited()
    entry.runtime_data["maintenance"].enabled = False
    with patch.object(hass.config_entries, "async_schedule_reload"):
        result = await hass.config_entries.options.async_configure(
            form["flow_id"], data
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.data["inventory_explicit"]


async def test_cloud_options(hass, entry):
    cloud = AsyncMock()
    entry.runtime_data = {"cloud": cloud}
    form = await options(hass, entry, "cloud")
    configure = hass.config_entries.options.async_configure
    form = await configure(form["flow_id"], {})
    assert form["errors"] == {"base": "cloud_auth_failed"}
    cloud.login.assert_not_awaited()
    cloud.login.side_effect = [HomeAssistantError("failure"), None]
    creds = {"username": "test@example.org", "password": "test-password"}
    form = await configure(form["flow_id"], creds)
    assert form["errors"] == {"base": "cloud_auth_failed"}
    result = await configure(form["flow_id"], creds)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    cloud.login.assert_awaited_with(*creds.values())
    assert not result["data"]
    assert "password" not in entry.data
    form = await options(hass, entry, "cloud")
    await configure(form["flow_id"], {"forget": True})
    cloud.forget.assert_awaited_once_with()
