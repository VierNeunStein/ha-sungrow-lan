"""Tests of setting up, polling, reloading and unloading entries."""

from __future__ import annotations

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sungrow_lan.const import (
    CONF_DEVICE_TYPE,
    CONF_TLS,
    CONF_UNIT_ID,
    CONF_WALLBOX_UNIT,
    DOMAIN,
    REQUEST_DELAY,
)
from custom_components.sungrow_lan.coordinator import create_client
from custom_components.sungrow_lan.device import STALE_POLLS
from custom_components.sungrow_lan.modbus import ModbusConnectionError, ModbusTimeout
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_HOST, CONF_PORT, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant

from .conftest import (
    HOST,
    PORT,
    FakeNetwork,
    device_entry,
    devices,
    entity_id,
    inverter_entry,
    setup_entry,
    state_of,
)

HYBRID = devices.HYBRID_SERIAL
WALLBOX = devices.WALLBOX_SERIAL


def test_home_manager_is_read_slowly() -> None:
    """The iHomeManager's protocol asks for a second between requests; inverters are read quickly."""
    assert create_client(HOST, 503, device_type="home_manager").request_delay == 1.0
    assert create_client(HOST, PORT, device_type="inverter").request_delay == REQUEST_DELAY


async def test_setup_and_unload(hass: HomeAssistant, network: FakeNetwork) -> None:
    """The entry loads, registers the inverter, only reads, and closes the connection when unloaded."""
    network.add(HOST, PORT, 1, devices.hybrid())
    entry = inverter_entry()
    await setup_entry(hass, entry)
    assert entry.state is ConfigEntryState.LOADED

    device = device_entry(hass, entry, HYBRID)
    assert device is not None
    assert (device.manufacturer, device.model, device.model_id) == ("Sungrow", "SH10RT-20", "0x0E13")
    assert device.serial_number == HYBRID
    assert device.sw_version == "SAPPHIRE-H_03011.95.06"
    assert device.name == "Sungrow SH10RT-20"

    assert {function for (_, _, _, function, _, _) in network.requests} <= {3, 4}
    (client,) = network.clients
    assert client.connected

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.NOT_LOADED
    assert client.closed


async def test_setup_retries_when_nothing_answers(hass: HomeAssistant, network: FakeNetwork) -> None:
    """An inverter that cannot be reached delays the setup instead of failing it."""
    entry = inverter_entry()
    await setup_entry(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert network.clients[0].closed


async def test_setup_retries_when_the_device_is_not_found(hass: HomeAssistant, network: FakeNetwork) -> None:
    """A dongle that answers zeros (inverter asleep or unit not forwarded) delays the setup."""
    network.add(HOST, PORT, 1, devices.Registers())
    entry = inverter_entry()
    await setup_entry(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_setup_fails_for_another_device(hass: HomeAssistant, network: FakeNetwork) -> None:
    """Another inverter at the address (a new DHCP lease, say) is not taken for the configured one."""
    network.add(HOST, PORT, 1, devices.string_inverter())
    entry = inverter_entry()
    await setup_entry(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_ERROR


async def test_wallbox_behind_the_inverter(hass: HomeAssistant, network: FakeNetwork) -> None:
    """The wallbox is read through the inverter's connection and shown as a device behind it."""
    network.add(HOST, PORT, 1, devices.hybrid())
    network.add(HOST, PORT, 3, devices.wallbox())
    entry = inverter_entry(**{CONF_WALLBOX_UNIT: 3})
    await setup_entry(hass, entry)

    inverter = device_entry(hass, entry, HYBRID)
    wallbox = device_entry(hass, entry, WALLBOX)
    assert wallbox is not None
    assert (wallbox.model, wallbox.model_id, wallbox.sw_version) == ("AC011E-01", "0x20DA", "V1.0.2.5")
    assert wallbox.via_device_id == inverter.id
    assert state_of(hass, WALLBOX, "charging_power") == "11000"
    assert len(network.clients) == 1
    assert {unit for (_, _, unit, _, _, _) in network.requests} == {1, 3}


async def test_missing_wallbox_is_left_out(
    hass: HomeAssistant, network: FakeNetwork, caplog: pytest.LogCaptureFixture
) -> None:
    """A wallbox that does not answer at setup does not keep the inverter from loading."""
    network.add(HOST, PORT, 1, devices.hybrid())
    entry = inverter_entry(**{CONF_WALLBOX_UNIT: 3})
    await setup_entry(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    assert entity_id(hass, WALLBOX, "charging_power") is None
    assert "The wallbox at unit 3 did not answer" in caplog.text


async def test_wallbox_that_stops_answering(hass: HomeAssistant, network: FakeNetwork) -> None:
    """The wallbox's entities become unavailable while the inverter's stay."""
    network.add(HOST, PORT, 1, devices.hybrid())
    network.add(HOST, PORT, 3, devices.wallbox())
    entry = inverter_entry(**{CONF_WALLBOX_UNIT: 3})
    await setup_entry(hass, entry)

    del network.devices[(HOST, PORT)][3]
    coordinator = entry.runtime_data
    await coordinator.async_refresh()  # a short glitch keeps the last values
    await hass.async_block_till_done()
    assert state_of(hass, WALLBOX, "charging_power") == "11000"
    for _ in range(STALE_POLLS):
        await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert state_of(hass, WALLBOX, "charging_power") == STATE_UNAVAILABLE
    assert state_of(hass, HYBRID, "pv_power") == "6100"

    network.add(HOST, PORT, 3, devices.wallbox())
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert state_of(hass, WALLBOX, "charging_power") == "11000"


async def test_lost_connection_backs_off(hass: HomeAssistant, network: FakeNetwork) -> None:
    """While the inverter does not answer, the entities are unavailable and it is asked less often."""
    network.add(HOST, PORT, 1, devices.hybrid())
    entry = inverter_entry()
    await setup_entry(hass, entry)
    coordinator = entry.runtime_data

    network.error = ModbusTimeout("no answer")
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert state_of(hass, HYBRID, "pv_power") == STATE_UNAVAILABLE
    assert network.clients[0].closed

    sent = len(network.requests)
    await coordinator.async_refresh()
    assert len(network.requests) == sent  # still waiting

    network.error = None
    coordinator._retry_at = 0.0  # the waiting time is over
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert state_of(hass, HYBRID, "pv_power") == "6100"


async def test_connection_lost_during_a_poll_keeps_values(hass: HomeAssistant, network: FakeNetwork) -> None:
    """A connection that breaks after the first blocks keeps the last values for a few polls."""
    registers = network.add(HOST, PORT, 1, devices.hybrid())
    entry = inverter_entry()
    await setup_entry(hass, entry)

    original = registers.read
    calls = 0

    def flaky(table: str, address: int, count: int) -> list[int] | None:
        nonlocal calls
        calls += 1
        if calls > 1:
            raise ModbusConnectionError("connection reset")
        return original(table, address, count)

    registers.read = flaky
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert state_of(hass, HYBRID, "battery_level") == "65.5"


async def test_reload_when_a_part_shows_up(hass: HomeAssistant, network: FakeNetwork) -> None:
    """A battery that answers later (after a firmware update, say) gets its entities after a reload."""
    network.add(HOST, PORT, 1, devices.hybrid(battery=False))
    entry = inverter_entry()
    await setup_entry(hass, entry)
    assert entity_id(hass, HYBRID, "battery_level") is None

    network.add(HOST, PORT, 1, devices.hybrid())
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert state_of(hass, HYBRID, "battery_level") == "65.5"


async def test_part_seen_before_stays_after_a_restart(hass: HomeAssistant, network: FakeNetwork) -> None:
    """A wallbox behind the iHomeManager keeps its entities when no car is plugged in at the next start."""
    registers = network.add(HOST, PORT, 247, devices.home_manager())
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_DEVICE_TYPE: "home_manager", CONF_HOST: HOST, CONF_PORT: PORT, CONF_UNIT_ID: 247, CONF_TLS: False},
    )
    await setup_entry(hass, entry)
    device_id = f"{entry.entry_id}_main"
    assert state_of(hass, device_id, "charger_status") == "standby"

    # No car: the iHomeManager answers idle, fast and off, which prove no wallbox by themselves.
    registers.u16(8552, 1).u16(8048, 0xA0, devices.HOLDING).u16(8049, 0x55, devices.HOLDING)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert "charger" in entry.runtime_data.devices["main"].capabilities
    assert state_of(hass, device_id, "charger_status") == "idle"
    assert state_of(hass, device_id, "charger_power") == "0"


async def test_part_never_seen_gets_no_entities(hass: HomeAssistant, network: FakeNetwork) -> None:
    """Without a wallbox ever showing itself, the iHomeManager gets no wallbox entities."""
    registers = network.add(HOST, PORT, 247, devices.home_manager())
    registers.u16(8552, 1).u16(8048, 0xA0, devices.HOLDING).u16(8049, 0x55, devices.HOLDING)
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_DEVICE_TYPE: "home_manager", CONF_HOST: HOST, CONF_PORT: PORT, CONF_UNIT_ID: 247, CONF_TLS: False},
    )
    await setup_entry(hass, entry)
    assert entity_id(hass, f"{entry.entry_id}_main", "charger_status") is None
