"""Tests that the browser gets the dashboard."""

from __future__ import annotations

from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from custom_components.sungrow_lan.const import DOMAIN
from custom_components.sungrow_lan.dashboard import SCRIPT_URL
from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration
from homeassistant.setup import async_setup_component

from .conftest import HOST, PORT, FakeNetwork, devices, inverter_entry, setup_entry


async def test_script_is_served(hass: HomeAssistant, hass_client: ClientSessionGenerator) -> None:
    """The script is served and loaded, with the version in its address."""
    assert await async_setup_component(hass, "http", {})
    # The real frontend needs its big package; only its list of scripts is used here.
    hass.config.components.add("frontend")
    hass.data[DATA_EXTRA_MODULE_URL] = set()
    assert await async_setup_component(hass, DOMAIN, {})
    version = (await async_get_integration(hass, DOMAIN)).version
    assert hass.data[DATA_EXTRA_MODULE_URL] == {f"{SCRIPT_URL}?v={version}"}
    response = await (await hass_client()).get(SCRIPT_URL)
    assert response.status == 200
    assert "javascript" in response.headers["Content-Type"]
    assert "ll-strategy-dashboard-sungrow-lan" in await response.text()


async def test_without_frontend(hass: HomeAssistant, network: FakeNetwork) -> None:
    """The devices work without the frontend as well."""
    network.add(HOST, PORT, 1, devices.hybrid())
    await setup_entry(hass, inverter_entry())
    assert DOMAIN in hass.config.components
    assert DATA_EXTRA_MODULE_URL not in hass.data
