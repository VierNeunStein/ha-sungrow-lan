"""Sungrow LAN: read Sungrow inverters, batteries, wallboxes and the iHomeManager locally.

Everything is read over Modbus TCP on the local network, nothing goes through
the cloud, and nothing is ever written to the devices.
"""

from __future__ import annotations

from homeassistant.const import CONF_HOST, CONF_PORT, Platform
from homeassistant.core import HomeAssistant
import homeassistant.helpers.config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import CONF_DEVICE_TYPE, CONF_TLS, DOMAIN
from .coordinator import SungrowConfigEntry, SungrowCoordinator, create_client
from .dashboard import async_register_dashboard
from .entity import async_register_main_device

PLATFORMS: list[Platform] = [Platform.SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up what all config entries share: the dashboard."""
    await async_register_dashboard(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: SungrowConfigEntry) -> bool:
    """Set up a config entry: identify the devices and start polling."""
    client = create_client(
        entry.data[CONF_HOST], entry.data[CONF_PORT], entry.data.get(CONF_TLS, False), entry.data[CONF_DEVICE_TYPE]
    )
    coordinator = SungrowCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    async_register_main_device(coordinator)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: SungrowConfigEntry) -> bool:
    """Unload a config entry; the coordinator closes the connection."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
