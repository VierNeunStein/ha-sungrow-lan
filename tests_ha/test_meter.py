"""Tests of the estimated meter reading: entering it, counting on, correcting and removing it."""

from __future__ import annotations

from typing import Any

from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sungrow_lan.const import CONF_DEVICE_TYPE, CONF_TLS, CONF_UNIT_ID, DOMAIN
from homeassistant.components.sensor import SensorStateClass
from homeassistant.const import CONF_HOST, CONF_PORT, CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from .conftest import HOST, PORT, FakeNetwork, devices, entity_id, inverter_entry, setup_entry, state_of

HYBRID = devices.HYBRID_SERIAL
IMPORT = "grid_import_meter_reading"
EXPORT = "grid_export_meter_reading"
IMPORT_REGISTER = 13037  # 3456.7 kWh in devices.hybrid


async def _step(hass: HomeAssistant, entry: MockConfigEntry, step: str) -> dict[str, Any]:
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU
    return await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": step})


async def _submit(hass: HomeAssistant, result: dict[str, Any], user_input: dict[str, Any]) -> None:
    result = await hass.config_entries.options.async_configure(result["flow_id"], user_input)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()


def _suggested(result: dict[str, Any]) -> dict[str, Any]:
    return {str(key): (key.description or {}).get("suggested_value") for key in result["data_schema"].schema}


async def test_meter_reading(hass: HomeAssistant, network: FakeNetwork) -> None:
    """An entered reading counts on, survives other changes, and can be corrected and removed."""
    registers = network.add(HOST, PORT, 1, devices.hybrid())
    entry = inverter_entry()
    await setup_entry(hass, entry)
    assert entity_id(hass, HYBRID, IMPORT) is None

    result = await _step(hass, entry, "meter_reading")
    assert _suggested(result) == {IMPORT: None, EXPORT: None}
    await _submit(hass, result, {IMPORT: 20000})
    state = hass.states.get(entity_id(hass, HYBRID, IMPORT))
    assert float(state.state) == 20000
    assert state.attributes["state_class"] == SensorStateClass.TOTAL
    assert state.attributes["entered_reading"] == 20000
    assert "estimated" in state.attributes["friendly_name"]
    assert entity_id(hass, HYBRID, EXPORT) is None

    # 1.2 kWh more on the device's counter.
    registers.u32(IMPORT_REGISTER, 34579)
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert state_of(hass, HYBRID, IMPORT) == "20001.2"

    # Another option leaves the reading alone, and so does saving the form unchanged.
    saved = entry.options[IMPORT]
    await _submit(hass, await _step(hass, entry, "interval"), {CONF_SCAN_INTERVAL: 30})
    assert entry.options == {CONF_SCAN_INTERVAL: 30, IMPORT: saved}
    result = await _step(hass, entry, "meter_reading")
    assert _suggested(result) == {IMPORT: 20001.2, EXPORT: None}
    await _submit(hass, result, {IMPORT: 20001.2, EXPORT: 500})
    assert entry.options[IMPORT] == saved
    assert state_of(hass, HYBRID, IMPORT) == "20001.2"
    assert float(state_of(hass, HYBRID, EXPORT)) == 500

    # Correct one, remove the other.
    await _submit(hass, await _step(hass, entry, "meter_reading"), {IMPORT: 20000.5})
    assert state_of(hass, HYBRID, IMPORT) == "20000.5"
    assert entity_id(hass, HYBRID, EXPORT) is None
    assert entry.options[CONF_SCAN_INTERVAL] == 30


async def test_energy_used_while_home_assistant_was_off(hass: HomeAssistant, network: FakeNetwork) -> None:
    """What the device counted during a downtime is included."""
    registers = network.add(HOST, PORT, 1, devices.hybrid())
    entry = inverter_entry()
    await setup_entry(hass, entry)
    await _submit(hass, await _step(hass, entry, "meter_reading"), {IMPORT: 20000})
    await hass.config_entries.async_unload(entry.entry_id)
    registers.u32(IMPORT_REGISTER, 34577)
    await setup_entry(hass, entry)
    assert float(state_of(hass, HYBRID, IMPORT)) == 20001


async def test_no_grid_counter(hass: HomeAssistant, network: FakeNetwork) -> None:
    """Without grid counters (the iHomeManager has them, or no answer) there is nothing to count with."""
    network.add(HOST, PORT, 1, devices.hybrid(meter=False))
    entry = inverter_entry()
    await setup_entry(hass, entry)
    result = await _step(hass, entry, "meter_reading")
    assert (result["type"], result["reason"]) == (FlowResultType.ABORT, "no_grid_counter")
    await hass.config_entries.async_unload(entry.entry_id)
    result = await _step(hass, entry, "meter_reading")
    assert (result["type"], result["reason"]) == (FlowResultType.ABORT, "no_grid_counter")


async def test_meter_taken_over(hass: HomeAssistant, network: FakeNetwork) -> None:
    """When an iHomeManager takes over the grid meter, the inverter's frozen counter gives no estimate."""
    registers = network.add(HOST, PORT, 1, devices.hybrid())
    entry = inverter_entry()
    await setup_entry(hass, entry)
    await _submit(hass, await _step(hass, entry, "meter_reading"), {IMPORT: 20000})
    registers.s32(13010, 0x7FFFFFFF)
    for _ in range(10):
        await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert state_of(hass, HYBRID, "total_grid_import_energy") == "3456.7"
    assert state_of(hass, HYBRID, IMPORT) == "unknown"
    result = await _step(hass, entry, "meter_reading")
    assert (result["type"], result["reason"]) == (FlowResultType.ABORT, "no_grid_counter")


async def test_home_manager(hass: HomeAssistant, network: FakeNetwork) -> None:
    """The iHomeManager's own grid counters carry the reading."""
    network.add(HOST, PORT, 247, devices.home_manager())
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_DEVICE_TYPE: "home_manager", CONF_HOST: HOST, CONF_PORT: PORT, CONF_UNIT_ID: 247, CONF_TLS: False},
    )
    await setup_entry(hass, entry)
    await _submit(hass, await _step(hass, entry, "meter_reading"), {IMPORT: 1000, EXPORT: 2000})
    assert float(state_of(hass, f"{entry.entry_id}_main", IMPORT)) == 1000
    assert float(state_of(hass, f"{entry.entry_id}_main", EXPORT)) == 2000


async def test_wallbox_has_only_the_interval(hass: HomeAssistant, network: FakeNetwork) -> None:
    """A wallbox has no grid counters, so its options go straight to the interval."""
    network.add(HOST, PORT, 248, devices.wallbox())
    entry = inverter_entry(
        unique_id=devices.WALLBOX_SERIAL, **{CONF_DEVICE_TYPE: "wallbox", CONF_UNIT_ID: 248, CONF_TLS: True}
    )
    await setup_entry(hass, entry)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert (result["type"], result["step_id"]) == (FlowResultType.FORM, "interval")
