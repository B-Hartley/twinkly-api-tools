"""Exercise platform setup, service lifetime, retry and unload in Home Assistant."""

import json
from unittest.mock import AsyncMock

from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.storage import Store
from homeassistant.setup import async_setup_component
import pytest

from custom_components.twinkly_area_state.const import DOMAIN
from custom_components.twinkly_area_state.runtime import preview_context
from custom_components.twinkly_area_state.services import ACTION_SCHEMAS
from conftest import DEVICE, GESTALT, OFFLINE, SECOND


async def test_actions_without_entry(hass, query):
    assert await async_setup_component(hass, DOMAIN, {})
    assert preview_context(hass) is None
    assert set(hass.services.async_services()[DOMAIN]) == set(ACTION_SCHEMAS)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "refresh_movies", {}, blocking=True)
    query.assert_not_awaited()


async def test_network_retry_with_archive(hass, entry, query):
    query.return_value = OFFLINE
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert preview_context(hass, allow_offline=False) is None
    assert preview_context(hass)["store"].key == f"{DOMAIN}.states"
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "refresh_movies", {}, blocking=True)
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("invalid_list", [False, True])
async def test_setup_error(hass, entry, query, invalid_list):
    if invalid_list:
        hass.config_entries.async_update_entry(entry, data={"devices_json": "bad"})
    query.return_value = {"ok": True, "data": {"number_of_led": 6}}
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert preview_context(hass) is None
    assert query.await_count == int(not invalid_list)


async def test_maintenance(hass, entry, query):
    await Store(hass, 1, f"{DOMAIN}.maintenance.{entry.entry_id}").async_save(
        {"enabled": True}
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data["maintenance"].enabled
    assert not hass.states.async_entity_ids("light")
    assert len(hass.states.async_entity_ids("button")) == 5
    assert await hass.config_entries.async_unload(entry.entry_id)
    query.assert_not_awaited()


@pytest.mark.parametrize("second_is_invalid", [False, True])
async def test_partial_discovery_and_reload(
    hass, entry, query, caplog, second_is_invalid
):
    hass.config_entries.async_update_entry(
        entry, unique_id=None, data={"devices_json": json.dumps([DEVICE, SECOND])}
    )

    await Store(hass, 1, f"{DOMAIN}.identities.{entry.entry_id}").async_save(
        {
            "identities": {
                SECOND["ip"]: {
                    "name": SECOND["name"],
                    "mac": "001122334466",
                    "width": 3,
                }
            }
        }
    )

    def device_response(session, ip, endpoint, **kw):
        if ip == SECOND["ip"]:
            return {"ok": True, "data": {}} if second_is_invalid else OFFLINE
        data = {
            "/xled/v1/gestalt": GESTALT,
            "/xled/v1/login": {
                "authentication_token": "YWJjZGVmZ2g=",
                "challenge-response": "answer",
            },
            "/xled/v1/verify": {},
            "/xled/v1/application/group": {"group": {"mode": "none"}},
            "/xled/v1/movies": {"movies": []},
        }
        return {"ok": True, "data": data[endpoint]}

    query.side_effect = device_response
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert entry.unique_id == DOMAIN
    other = entry.runtime_data["discovery"]["controllers"][1]
    assert other["stage"] == ("identity" if second_is_invalid else "gestalt")
    assert other["identity_source"] == ("unknown" if second_is_invalid else "cached")
    assert other["placeholder"] is not second_is_invalid
    assert len(hass.states.async_entity_ids("light")) == (1 if second_is_invalid else 2)
    assert len([c for c in query.await_args_list if c.args[2].endswith("gestalt")]) == 2
    from homeassistant.helpers import entity_registry as er

    registry = er.async_get(hass)
    entities = er.async_entries_for_config_entry(registry, entry.entry_id)
    assert entities
    assert all(entity.unique_id and entity.has_entity_name for entity in entities)
    assert len({(entity.domain, entity.unique_id) for entity in entities}) == len(
        entities
    )
    ctx = entry.runtime_data
    assert set(ctx["actions"]) == set(ACTION_SCHEMAS)
    assert preview_context(hass) is ctx
    handler = ctx["actions"]["refresh_movies"] = AsyncMock()
    await hass.services.async_call(DOMAIN, "refresh_movies", {}, blocking=True)
    handler.assert_awaited_once()
    await hass.services.async_call(DOMAIN, "rescan_controllers", {}, blocking=True)
    await hass.async_block_till_done()
    assert entry.runtime_data is not ctx
    assert ctx["visitor"].unsubscribe is None
    assert entry.runtime_data["visitor"].unsubscribe is not None
    new_handler = entry.runtime_data["actions"]["refresh_movies"] = AsyncMock()
    await hass.services.async_call(DOMAIN, "refresh_movies", {}, blocking=True)
    new_handler.assert_awaited_once()
    handler.assert_awaited_once()
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert hass.services.has_service(DOMAIN, "refresh_movies")
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "refresh_movies", {}, blocking=True)
    assert not [r for r in caplog.records if r.levelname == "ERROR"]


async def test_entry_removal_forgets_credentials_but_retains_maps(hass, entry):
    tokens = Store(hass, 1, f"{DOMAIN}.cloud.{entry.entry_id}", private=True)
    maps = Store(hass, 1, f"{DOMAIN}.states")
    await tokens.async_save({"access_token": "test"})
    await maps.async_save({"garden": "map"})
    await hass.config_entries.async_remove(entry.entry_id)
    assert await tokens.async_load() is None
    assert await maps.async_load() == {"garden": "map"}


async def test_action_descriptions(hass):
    from homeassistant.helpers.service import async_get_all_descriptions

    assert await async_setup_component(hass, DOMAIN, {})
    descriptions = (await async_get_all_descriptions(hass))[DOMAIN]
    assert set(descriptions) == set(ACTION_SCHEMAS)
    for action, schema in ACTION_SCHEMAS.items():
        assert descriptions[action]["name"]
        assert descriptions[action]["description"]
        assert set(descriptions[action].get("fields", {})) == set(schema.schema), action
