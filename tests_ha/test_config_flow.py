"""Tests of the config flow, the reconfigure flow and the options flow."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sungrow_lan.const import (
    CONF_DEVICE_TYPE,
    CONF_SEARCH_WALLBOX,
    CONF_TLS,
    CONF_UNIT_ID,
    CONF_WALLBOX_UNIT,
    DOMAIN,
)
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.const import CONF_HOST, CONF_PORT, CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType, InvalidData

from .conftest import (
    HOST,
    OTHER_HOST,
    PACKAGE,
    PORT,
    WALLBOX_HOST,
    WALLBOX_PORT,
    FakeNetwork,
    devices,
    inverter_entry,
    setup_entry,
)

INVERTER_INPUT = {CONF_HOST: HOST, CONF_PORT: PORT, CONF_UNIT_ID: 1, CONF_SEARCH_WALLBOX: False}
INVERTER_DATA = {CONF_DEVICE_TYPE: "inverter", CONF_HOST: HOST, CONF_PORT: PORT, CONF_UNIT_ID: 1, CONF_TLS: False}


@pytest.fixture
def no_setup() -> Generator[None]:
    """Create entries without setting them up."""
    with patch(f"{PACKAGE}.async_setup_entry", return_value=True):
        yield


async def _start(hass: HomeAssistant, device_type: str) -> dict[str, Any]:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.MENU
    assert result["menu_options"] == ["inverter", "home_manager", "wallbox"]
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": device_type})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == device_type
    return result


async def _submit(hass: HomeAssistant, device_type: str, user_input: dict[str, Any]) -> dict[str, Any]:
    result = await _start(hass, device_type)
    return await hass.config_entries.flow.async_configure(result["flow_id"], user_input)


async def test_inverter(hass: HomeAssistant, network: FakeNetwork) -> None:
    """The model is read from the inverter, the entry is created and set up; the probe connection is closed."""
    network.add(HOST, PORT, 1, devices.hybrid())
    result = await _submit(hass, "inverter", INVERTER_INPUT | {CONF_HOST: f" {HOST} "})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Sungrow SH10RT-20"
    assert result["data"] == INVERTER_DATA
    assert result["result"].unique_id == devices.HYBRID_SERIAL
    await hass.async_block_till_done()
    assert result["result"].state is ConfigEntryState.LOADED
    assert network.clients[0].closed


async def test_string_inverter(hass: HomeAssistant, network: FakeNetwork, no_setup: None) -> None:
    """A string inverter is found through the same step."""
    network.add(HOST, PORT, 1, devices.string_inverter())
    result = await _submit(hass, "inverter", INVERTER_INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Sungrow SG10RT"
    assert result["result"].unique_id == devices.STRING_SERIAL


async def test_inverter_with_wallbox(hass: HomeAssistant, network: FakeNetwork, no_setup: None) -> None:
    """A wallbox behind the WiNet-S is found and read through the same connection."""
    network.add(HOST, PORT, 1, devices.hybrid())
    network.add(HOST, PORT, 3, devices.wallbox())
    result = await _submit(hass, "inverter", INVERTER_INPUT | {CONF_SEARCH_WALLBOX: True})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == INVERTER_DATA | {CONF_WALLBOX_UNIT: 3}


async def test_wallbox_search_finds_nothing(hass: HomeAssistant, network: FakeNetwork, no_setup: None) -> None:
    """Without a wallbox the user is told, and can go on without the search."""
    network.add(HOST, PORT, 1, devices.hybrid())
    result = await _submit(hass, "inverter", INVERTER_INPUT | {CONF_SEARCH_WALLBOX: True})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "wallbox_not_found"}

    result = await hass.config_entries.flow.async_configure(result["flow_id"], INVERTER_INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert CONF_WALLBOX_UNIT not in result["data"]


async def test_wallbox_already_set_up_on_its_own(hass: HomeAssistant, network: FakeNetwork, no_setup: None) -> None:
    """A wallbox that has its own entry is not added a second time behind the inverter."""
    MockConfigEntry(domain=DOMAIN, unique_id=devices.WALLBOX_SERIAL, data={}).add_to_hass(hass)
    network.add(HOST, PORT, 1, devices.hybrid())
    network.add(HOST, PORT, 3, devices.wallbox())
    result = await _submit(hass, "inverter", INVERTER_INPUT | {CONF_SEARCH_WALLBOX: True})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "wallbox_already_configured"}


async def test_cannot_connect_then_recover(hass: HomeAssistant, network: FakeNetwork, no_setup: None) -> None:
    """Nothing answers: the form is shown again with the reason."""
    result = await _submit(hass, "inverter", INVERTER_INPUT)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}
    assert HOST in result["description_placeholders"]["error"]

    network.add(HOST, PORT, 1, devices.hybrid())
    result = await hass.config_entries.flow.async_configure(result["flow_id"], INVERTER_INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_not_an_inverter(hass: HomeAssistant, network: FakeNetwork, no_setup: None) -> None:
    """A device without a Sungrow device type code is not taken for an inverter."""
    network.add(HOST, PORT, 1, devices.Registers())
    result = await _submit(hass, "inverter", INVERTER_INPUT)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "device_not_found"}


async def test_unexpected_error(hass: HomeAssistant, network: FakeNetwork, no_setup: None) -> None:
    """An error nobody expected is shown as unknown and logged."""
    network.add(HOST, PORT, 1, devices.hybrid())
    network.error = RuntimeError("boom")
    result = await _submit(hass, "inverter", INVERTER_INPUT)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "unknown"}


async def test_already_configured_updates_the_address(
    hass: HomeAssistant, network: FakeNetwork, no_setup: None
) -> None:
    """The same inverter at a new address updates the existing entry."""
    entry = inverter_entry(**{CONF_HOST: OTHER_HOST})
    entry.add_to_hass(hass)
    network.add(HOST, PORT, 1, devices.hybrid())
    result = await _submit(hass, "inverter", INVERTER_INPUT)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert entry.data[CONF_HOST] == HOST


async def test_home_manager(hass: HomeAssistant, network: FakeNetwork, no_setup: None) -> None:
    """An iHomeManager has no serial number; its address keeps it from being added twice."""
    network.add(HOST, PORT, 247, devices.home_manager())
    user_input = {CONF_HOST: HOST, CONF_PORT: PORT, CONF_UNIT_ID: 247}
    result = await _submit(hass, "home_manager", user_input)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Sungrow iHomeManager"
    assert result["data"] == {
        CONF_DEVICE_TYPE: "home_manager",
        CONF_HOST: HOST,
        CONF_PORT: PORT,
        CONF_UNIT_ID: 247,
        CONF_TLS: False,
    }
    assert result["result"].unique_id is None

    result = await _submit(hass, "home_manager", user_input)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_home_manager_form_suggests_an_unencrypted_port(hass: HomeAssistant, no_setup: None) -> None:
    """Port 502 of an iHomeManager is often encrypted, so the form starts at 503."""
    result = await _start(hass, "home_manager")
    assert result["data_schema"]({CONF_HOST: HOST}) == {CONF_HOST: HOST, CONF_PORT: 503, CONF_UNIT_ID: 247}


async def test_home_manager_answers_something_else(hass: HomeAssistant, network: FakeNetwork, no_setup: None) -> None:
    """An inverter at the address given for the iHomeManager is not taken for one."""
    network.add(HOST, PORT, 247, devices.hybrid())
    result = await _submit(hass, "home_manager", {CONF_HOST: HOST, CONF_PORT: PORT, CONF_UNIT_ID: 247})
    assert result["errors"] == {"base": "device_not_found"}


async def test_wallbox_on_its_own(hass: HomeAssistant, network: FakeNetwork, no_setup: None) -> None:
    """A wallbox at its own address is read over TLS on port 516."""
    network.add(WALLBOX_HOST, WALLBOX_PORT, 248, devices.wallbox())
    result = await _start(hass, "wallbox")
    defaults = {str(key): key.default() for key in result["data_schema"].schema if callable(key.default)}
    assert defaults == {CONF_PORT: WALLBOX_PORT, CONF_UNIT_ID: 248, CONF_TLS: True}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: WALLBOX_HOST, CONF_PORT: WALLBOX_PORT, CONF_UNIT_ID: 248, CONF_TLS: True}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Sungrow AC011E-01"
    assert result["result"].unique_id == devices.WALLBOX_SERIAL
    assert result["data"][CONF_TLS] is True
    assert network.clients[0].uses_tls


async def test_wallbox_already_behind_the_inverter(hass: HomeAssistant, network: FakeNetwork) -> None:
    """A wallbox that is read through the inverter's dongle is not added on its own as well."""
    network.add(HOST, PORT, 1, devices.hybrid())
    network.add(HOST, PORT, 3, devices.wallbox())
    network.add(WALLBOX_HOST, WALLBOX_PORT, 248, devices.wallbox())
    await setup_entry(hass, inverter_entry(**{CONF_WALLBOX_UNIT: 3}))
    result = await _submit(
        hass, "wallbox", {CONF_HOST: WALLBOX_HOST, CONF_PORT: WALLBOX_PORT, CONF_UNIT_ID: 248, CONF_TLS: True}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reconfigure(hass: HomeAssistant, network: FakeNetwork, no_setup: None) -> None:
    """The address of an inverter can be changed."""
    entry = inverter_entry()
    entry.add_to_hass(hass)
    network.add(OTHER_HOST, PORT, 1, devices.hybrid())
    result = await entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: OTHER_HOST, CONF_PORT: PORT, CONF_UNIT_ID: 1}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data == INVERTER_DATA | {CONF_HOST: OTHER_HOST}


async def test_reconfigure_to_another_device(hass: HomeAssistant, network: FakeNetwork, no_setup: None) -> None:
    """Another inverter at the new address is refused."""
    entry = inverter_entry()
    entry.add_to_hass(hass)
    network.add(OTHER_HOST, PORT, 1, devices.string_inverter())
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: OTHER_HOST, CONF_PORT: PORT, CONF_UNIT_ID: 1}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "wrong_device"
    assert entry.data[CONF_HOST] == HOST


async def test_reconfigure_cannot_connect(hass: HomeAssistant, network: FakeNetwork, no_setup: None) -> None:
    """A new address where nothing answers is not saved."""
    entry = inverter_entry()
    entry.add_to_hass(hass)
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: OTHER_HOST, CONF_PORT: PORT, CONF_UNIT_ID: 1}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}
    assert entry.data[CONF_HOST] == HOST


async def test_options(hass: HomeAssistant, network: FakeNetwork) -> None:
    """The scan interval can be changed within its limits; the entry reloads."""
    network.add(HOST, PORT, 1, devices.hybrid())
    entry = inverter_entry()
    await setup_entry(hass, entry)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "interval"})
    assert result["type"] is FlowResultType.FORM
    with pytest.raises(InvalidData):
        await hass.config_entries.options.async_configure(result["flow_id"], {CONF_SCAN_INTERVAL: 5})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {CONF_SCAN_INTERVAL: 30})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options == {CONF_SCAN_INTERVAL: 30}
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.update_interval.total_seconds() == 30
