"""State owned by one Area Manager config entry."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, TypedDict

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store

from .const import DOMAIN

if TYPE_CHECKING:
    import asyncio
    from collections.abc import Awaitable, Callable

    from aiohttp import ClientSession
    from homeassistant.core import ServiceCall

    from .cloud_session import CloudSession
    from .connectivity import Probe
    from .display_scheduler import DisplayScheduler
    from .light import CombinedBush, Group
    from .maintenance import Maintenance
    from .orchestra_seasons import SeasonLibrary
    from .parallel import ControllerBatch
    from .recovery import Recovery
    from .rehearsal_history import RehearsalHistory
    from .show import Show
    from .soak import NetworkSoak
    from .visitor import VisitorColours


class RuntimeData(TypedDict, total=False):
    """Platform state is populated progressively and released on unload."""

    entry_id: str
    devices: list[dict[str, str]]
    store: Store
    lock: asyncio.Lock
    controller_batch: ControllerBatch
    soak_session: ClientSession
    startup_probes: dict[str, Probe]
    maintenance: Maintenance
    cloud: CloudSession
    show: Show
    rehearsal_history: RehearsalHistory
    soak: NetworkSoak
    visitor: VisitorColours
    display_scheduler: DisplayScheduler
    recovery: Recovery
    actions: dict[str, Callable[[ServiceCall], Awaitable[None]]]
    virtual_groups: list[Group]
    combined_bushes: list[CombinedBush]
    discovery: dict[str, Any]
    discovery_retry_since: float
    orchestra_seasons: SeasonLibrary
    recovery_reloading: bool
    unloading: bool
    unload_errors: list[str]


TwinklyConfigEntry = ConfigEntry[RuntimeData]


@callback
def preview_context(
    hass: HomeAssistant, *, allow_offline: bool = True
) -> RuntimeData | None:
    """Allow archive reads while retrying, without exposing stale live handles."""
    entries = hass.config_entries.async_entries(DOMAIN)
    if len(entries) != 1:
        return None
    entry: TwinklyConfigEntry = entries[0]
    if entry.disabled_by is not None:
        return None
    if entry.state is ConfigEntryState.LOADED and not entry.runtime_data.get(
        "unloading"
    ):
        return entry.runtime_data
    if allow_offline and entry.state is ConfigEntryState.SETUP_RETRY:
        return {"entry_id": entry.entry_id, "store": Store(hass, 1, f"{DOMAIN}.states")}
    return None
