"""Tests of the sensors: values, units, energy counters and their protection."""

from __future__ import annotations

from datetime import datetime

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, mock_restore_cache_with_extra_data

from custom_components.sungrow_lan.const import CONF_DEVICE_TYPE, CONF_TLS, CONF_UNIT_ID, CONF_WALLBOX_UNIT, DOMAIN
from custom_components.sungrow_lan.profiles import PROFILES
from custom_components.sungrow_lan.sensor import describe
from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
from homeassistant.components.sensor.const import (
    DEVICE_CLASS_STATE_CLASSES,
    DEVICE_CLASS_UNITS,
    NON_NUMERIC_DEVICE_CLASSES,
    UNIT_CONVERTERS,
)
from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT, CONF_HOST, CONF_PORT, STATE_UNKNOWN, EntityCategory
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .conftest import HOST, PORT, FakeNetwork, devices, entity_id, inverter_entry, setup_entry, state_of

HYBRID = devices.HYBRID_SERIAL
STRING = devices.STRING_SERIAL
WALLBOX = devices.WALLBOX_SERIAL


@pytest.mark.parametrize("kind", sorted(PROFILES))
def test_descriptions_are_valid(kind: str) -> None:
    """Every value has a unit, device class and state class that Home Assistant accepts."""
    for field in PROFILES[kind].fields:
        if not field.entity:
            continue
        description = describe(field)
        device_class = description.device_class
        if device_class in NON_NUMERIC_DEVICE_CLASSES:
            assert description.native_unit_of_measurement is None, field.key
            assert description.state_class is None, field.key
            continue
        if device_class is not None:
            assert description.native_unit_of_measurement in DEVICE_CLASS_UNITS[device_class], field.key
            if description.state_class is not None:
                assert description.state_class in DEVICE_CLASS_STATE_CLASSES[device_class], field.key
        if description.suggested_unit_of_measurement is not None:
            assert description.suggested_unit_of_measurement in UNIT_CONVERTERS[device_class].VALID_UNITS, field.key


async def test_hybrid_values(hass: HomeAssistant, network: FakeNetwork) -> None:
    """The values of the hybrid inverter, with the signs of the energy dashboard."""
    network.add(HOST, PORT, 1, devices.hybrid())
    await setup_entry(hass, inverter_entry())
    expected = {
        "running_state": "running",
        "pv_power": "6100",
        "mppt1_voltage": "620.3",
        "mppt1_current": "5.2",
        "mppt1_power": "3226",
        "active_power": "3600",
        "load_power": "1450",
        # Exporting 2150 W: negative grid power, positive export.
        "grid_power": "-2150",
        "grid_import_power": "0",
        "grid_export_power": "2150",
        # Charging 2500 W: negative battery power, positive charge power.
        "battery_power": "-2500",
        "battery_charge_power": "2500",
        "battery_discharge_power": "0",
        "battery_level": "65.5",
        "battery_state_of_health": "100.0",
        "battery_temperature": "21.5",
        "battery_capacity": "16.0",
        "battery_stored_energy": "10.48",
        "grid_frequency": "49.98",
        "inverter_temperature": "41.2",
        "phase_c_voltage": "229.8",
        "daily_pv_energy": "25.3",
        "total_pv_energy": "12345.6",
        "daily_direct_consumption_energy": "8.7",
        "total_grid_import_energy": "3456.7",
        "total_grid_export_energy": "5678.9",
        "total_battery_charge_energy": "2500.0",
        "total_battery_discharge_energy": "2345.6",
        "ems_mode": "self_consumption",
        "battery_forced_command": "stop",
        "max_soc": "100.0",
        "min_soc": "5.0",
    }
    actual = {key: state_of(hass, HYBRID, key) for key in expected}
    assert actual == expected
    # The SH-RT family has no third or fourth MPP tracker.
    assert entity_id(hass, HYBRID, "mppt3_voltage") is None
    assert entity_id(hass, HYBRID, "mppt4_voltage") is None


async def test_energy_sensors_fit_the_energy_dashboard(hass: HomeAssistant, network: FakeNetwork) -> None:
    """Lifetime counters are kWh energy sensors with the state class total_increasing."""
    network.add(HOST, PORT, 1, devices.hybrid())
    await setup_entry(hass, inverter_entry())
    for key in (
        "total_pv_energy",
        "total_grid_import_energy",
        "total_grid_export_energy",
        "total_battery_charge_energy",
        "total_battery_discharge_energy",
    ):
        state = hass.states.get(entity_id(hass, HYBRID, key))
        assert state.attributes["device_class"] == SensorDeviceClass.ENERGY, key
        assert state.attributes["state_class"] == SensorStateClass.TOTAL_INCREASING, key
        assert state.attributes[ATTR_UNIT_OF_MEASUREMENT] == "kWh", key
    power = hass.states.get(entity_id(hass, HYBRID, "pv_power"))
    assert power.attributes["device_class"] == SensorDeviceClass.POWER
    assert power.attributes["state_class"] == SensorStateClass.MEASUREMENT


async def test_diagnostic_and_hidden_entities(
    hass: HomeAssistant, network: FakeNetwork, entity_registry: er.EntityRegistry
) -> None:
    """Settings are diagnostic entities; rarely needed values start disabled."""
    network.add(HOST, PORT, 1, devices.hybrid())
    await setup_entry(hass, inverter_entry())
    capacity = entity_registry.async_get(entity_id(hass, HYBRID, "battery_capacity"))
    assert capacity.entity_category is EntityCategory.DIAGNOSTIC
    firmware = entity_registry.async_get(entity_id(hass, HYBRID, "dsp_firmware"))
    assert firmware.disabled_by is er.RegistryEntryDisabler.INTEGRATION


async def test_meter_of_someone_else(hass: HomeAssistant, network: FakeNetwork) -> None:
    """Without its own meter (an iHomeManager has it) the inverter offers no grid values."""
    network.add(HOST, PORT, 1, devices.hybrid(meter=False))
    await setup_entry(hass, inverter_entry())
    for key in ("grid_power", "load_power", "total_grid_import_energy"):
        assert entity_id(hass, HYBRID, key) is None, key
    assert state_of(hass, HYBRID, "pv_power") == "6100"
    # What the house used directly from the PV is still counted by the inverter.
    assert state_of(hass, HYBRID, "daily_direct_consumption_energy") == "8.7"
    assert state_of(hass, HYBRID, "battery_stored_energy") == "10.48"


async def test_string_inverter(hass: HomeAssistant, network: FakeNetwork) -> None:
    """A string inverter: no battery, its meter has the opposite sign of the energy dashboard."""
    network.add(HOST, PORT, 1, devices.string_inverter())
    await setup_entry(hass, inverter_entry(unique_id=STRING))
    assert state_of(hass, STRING, "grid_power") == "-1200"
    assert state_of(hass, STRING, "grid_export_power") == "1200"
    assert state_of(hass, STRING, "total_pv_energy") == "9876.5"
    assert state_of(hass, STRING, "running_state") == "running"
    assert entity_id(hass, STRING, "battery_level") is None


async def test_home_manager(hass: HomeAssistant, network: FakeNetwork) -> None:
    """An iHomeManager: grid power positive while importing, battery positive while discharging."""
    network.add(HOST, PORT, 247, devices.home_manager())
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_DEVICE_TYPE: "home_manager", CONF_HOST: HOST, CONF_PORT: PORT, CONF_UNIT_ID: 247, CONF_TLS: False},
    )
    await setup_entry(hass, entry)
    device_id = f"{entry.entry_id}_main"
    assert state_of(hass, device_id, "grid_power") == "-1500"
    assert state_of(hass, device_id, "grid_export_power") == "1500"
    assert state_of(hass, device_id, "battery_power") == "810"
    assert state_of(hass, device_id, "battery_discharge_power") == "810"
    assert state_of(hass, device_id, "battery_level") == "85.0"
    assert state_of(hass, device_id, "ems_mode") == "self_consumption"
    assert state_of(hass, device_id, "charger_status") == "standby"


async def test_house_energy(hass: HomeAssistant, network: FakeNetwork) -> None:
    """The iHomeManager balances its grid counters with the inverter's counters."""
    network.add(HOST, PORT, 1, devices.hybrid())
    network.add(HOST, PORT + 1, 247, devices.home_manager())
    inverter = inverter_entry()
    await setup_entry(hass, inverter)
    home_manager = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_DEVICE_TYPE: "home_manager",
            CONF_HOST: HOST,
            CONF_PORT: PORT + 1,
            CONF_UNIT_ID: 247,
            CONF_TLS: False,
        },
    )
    await setup_entry(hass, home_manager)
    device_id = f"{home_manager.entry_id}_main"
    # PV 12345.6 + import 184.5 + discharge 2345.6 - charge 2500.0 - export 3453.6
    state = hass.states.get(entity_id(hass, device_id, "total_house_energy"))
    assert (state.state, state.attributes[ATTR_UNIT_OF_MEASUREMENT]) == ("8922.1", "kWh")
    assert state.attributes["state_class"] == SensorStateClass.TOTAL
    # Without the inverter, a term is missing: no value instead of a jump.
    await hass.config_entries.async_unload(inverter.entry_id)
    await home_manager.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert state_of(hass, device_id, "total_house_energy") == "unavailable"
    # An inverter has no such value.
    assert entity_id(hass, HYBRID, "total_house_energy") is None


async def test_wallbox(hass: HomeAssistant, network: FakeNetwork) -> None:
    """Wallbox energy in kWh, and its local-time timestamps in the right time zone."""
    network.add(HOST, PORT, 1, devices.hybrid())
    network.add(HOST, PORT, 3, devices.wallbox())
    await setup_entry(hass, inverter_entry(**{CONF_WALLBOX_UNIT: 3}))
    assert state_of(hass, WALLBOX, "charging_status") == "charging"
    assert state_of(hass, WALLBOX, "charging_power") == "11000"
    total = hass.states.get(entity_id(hass, WALLBOX, "total_energy"))
    assert (total.state, total.attributes[ATTR_UNIT_OF_MEASUREMENT]) == ("1234.567", "kWh")
    assert state_of(hass, WALLBOX, "session_energy") == "7.854"
    assert state_of(hass, WALLBOX, "phase_b_current") == "15.9"
    start = dt_util.parse_datetime(state_of(hass, WALLBOX, "session_start"))
    assert start == datetime(2026, 12, 6, 7, 30, tzinfo=dt_util.get_default_time_zone())
    assert state_of(hass, WALLBOX, "session_end") == STATE_UNKNOWN


async def test_counter_glitch_is_ignored(hass: HomeAssistant, network: FakeNetwork) -> None:
    """A lifetime counter that reads zero for a moment keeps its value."""
    registers = network.add(HOST, PORT, 1, devices.hybrid())
    entry = inverter_entry()
    await setup_entry(hass, entry)
    registers.u32(13003, 0)
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert state_of(hass, HYBRID, "total_pv_energy") == "12345.6"


async def test_counter_restored_after_restart(
    hass: HomeAssistant, network: FakeNetwork, entity_registry: er.EntityRegistry
) -> None:
    """After a restart a counter that first reads zero shows its last value, then counts on."""
    registers = network.add(HOST, PORT, 1, devices.hybrid())
    registers.u32(13003, 0)
    entry = inverter_entry()
    entry.add_to_hass(hass)
    entity_registry.async_get_or_create(
        "sensor", DOMAIN, f"{HYBRID}_total_pv_energy", suggested_object_id="pv_total", config_entry=entry
    )
    mock_restore_cache_with_extra_data(
        hass,
        [
            (
                State("sensor.pv_total", "12345.0"),
                {"native_value": 12345.0, "native_unit_of_measurement": "kWh"},
            )
        ],
    )
    await setup_entry(hass, entry)
    assert hass.states.get("sensor.pv_total").state == "12345.0"

    registers.u32(13003, 123456)
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("sensor.pv_total").state == "12345.6"
