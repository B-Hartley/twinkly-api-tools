"""Read-only controller checks shared by config, options and initial discovery."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .parallel import ControllerBatch
from .realtime import standalone_member


@dataclass(frozen=True)
class Probe:
    """Result of a single controller identity check."""

    gestalt: dict | None = None
    mac: str | None = None
    error: str | None = None
    reason: str = ""

    @property
    def valid(self) -> bool:
        return self.error is None


async def probe_controllers(
    hass: HomeAssistant, devices: list[dict[str, str]]
) -> dict[str, Probe]:
    """Bound requests to three at a time. No authentication or playback changes."""
    from . import query

    session = async_get_clientsession(hass)

    async def check(device: dict[str, str]) -> Probe:
        try:
            async with asyncio.timeout(6):
                result = await query(session, device["ip"], "/xled/v1/gestalt")
        except TimeoutError:
            return Probe(error="cannot_connect", reason="TimeoutError")
        if not result["ok"]:
            return Probe(error="cannot_connect", reason=result["error"])
        data = result["data"]
        if not isinstance(data, dict):
            return Probe(
                error="invalid_controller", reason="Invalid controller response"
            )
        try:
            identity = standalone_member(device, data, {"mode": "none"})
        except ValueError as exc:
            return Probe(error="invalid_controller", reason=str(exc))
        return Probe(gestalt=data, mac=identity["mac"])

    results = await ControllerBatch().run(devices, check)
    return {
        device["ip"]: result for device, result in zip(devices, results, strict=True)
    }
