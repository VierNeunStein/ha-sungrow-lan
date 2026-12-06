"""Diagnostics for Sungrow LAN: what the devices answered, without addresses or serial numbers."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant

from .coordinator import SungrowConfigEntry
from .device import block_id

TO_REDACT = {CONF_HOST, "serial", "unique_id"}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: SungrowConfigEntry) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    coordinator = entry.runtime_data
    client = coordinator.client
    devices: dict[str, Any] = {}
    for slot, device in coordinator.devices.items():
        devices[slot] = {
            "identity": async_redact_data(asdict(device.identity), TO_REDACT),
            "capabilities": sorted(device.capabilities),
            "refused": sorted(device.refused),
            "polls": device.polls,
            "blocks": [block_id(block) for block in device.blocks],
            "values": async_redact_data(dict(device.values), TO_REDACT),
            "raw": dict(device.raw),
            "counters": {
                key: {"value": guard.value, "rejected": guard.rejected} for key, guard in device.counters.items()
            },
        }
    return {
        "entry": {
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": dict(entry.options),
            "unique_id": "**REDACTED**" if entry.unique_id else None,
        },
        "connection": {
            "port": client.port,
            "tls": client.uses_tls,
            "connected": client.connected,
            "requests": client.requests,
            "errors": client.errors,
            "connects": client.connects,
        },
        "devices": devices,
    }
