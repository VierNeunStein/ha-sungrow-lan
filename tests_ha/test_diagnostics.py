"""Tests of the diagnostics download."""

from __future__ import annotations

import json

from custom_components.sungrow_lan.const import CONF_WALLBOX_UNIT
from custom_components.sungrow_lan.diagnostics import async_get_config_entry_diagnostics
from homeassistant.core import HomeAssistant

from .conftest import HOST, PORT, FakeNetwork, devices, inverter_entry, setup_entry


async def test_diagnostics(hass: HomeAssistant, network: FakeNetwork) -> None:
    """The diagnostics show what the devices answered, without address or serial numbers."""
    network.add(HOST, PORT, 1, devices.hybrid())
    network.add(HOST, PORT, 3, devices.wallbox())
    entry = inverter_entry(**{CONF_WALLBOX_UNIT: 3})
    await setup_entry(hass, entry)

    result = await async_get_config_entry_diagnostics(hass, entry)
    text = json.dumps(result)
    for secret in (HOST, devices.HYBRID_SERIAL, devices.WALLBOX_SERIAL):
        assert secret not in text

    assert result["entry"]["data"]["host"] == "**REDACTED**"
    assert result["connection"]["port"] == PORT
    main = result["devices"]["main"]
    assert main["identity"]["model"] == "SH10RT-20"
    assert main["identity"]["serial"] == "**REDACTED**"
    assert "battery" in main["capabilities"]
    assert main["values"]["pv_power"] == 6100
    assert main["counters"]["total_pv_energy"] == {"value": 12345.6, "rejected": 0}
    assert result["devices"]["wallbox"]["identity"]["model"] == "AC011E-01"
