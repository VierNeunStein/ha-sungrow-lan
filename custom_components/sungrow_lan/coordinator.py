"""Polls the devices behind one config entry over one shared connection."""

from __future__ import annotations

from datetime import timedelta
import logging
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT, CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util
from homeassistant.util.ssl import get_default_no_verify_context

from .const import (
    CONF_DEVICE_TYPE,
    CONF_UNIT_ID,
    CONF_WALLBOX_UNIT,
    CONNECT_TIMEOUT,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    REQUEST_DELAY,
    REQUEST_DELAYS,
    REQUEST_TIMEOUT,
    RETRY_BACKOFF,
    SLOT_MAIN,
    SLOT_WALLBOX,
)
from .device import DeviceNotFound, SungrowDevice, async_identify
from .modbus import ModbusError, ReadOnlyModbusClient
from .models import WALLBOX

_LOGGER = logging.getLogger(__name__)

type SungrowConfigEntry = ConfigEntry[SungrowCoordinator]


def device_unique_id(entry: ConfigEntry, slot: str, device: SungrowDevice) -> str:
    """Return the id of a device: its serial number, or the entry's id where it has none."""
    return device.identity.serial or f"{entry.entry_id}_{slot}"


def create_client(host: str, port: int, tls: bool = False, device_type: str = "") -> ReadOnlyModbusClient:
    """Return a read-only Modbus client, paced for the kind of device.

    The wallbox's TLS port uses a certificate that is the same on every
    device, so it cannot be verified; TLS there only hides the traffic.
    """
    return ReadOnlyModbusClient(
        host,
        port,
        timeout=REQUEST_TIMEOUT,
        connect_timeout=CONNECT_TIMEOUT,
        request_delay=REQUEST_DELAYS.get(device_type, REQUEST_DELAY),
        ssl_context=get_default_no_verify_context() if tls else None,
    )


class SungrowCoordinator(DataUpdateCoordinator[dict[str, dict[str, Any]]]):
    """Keeps the values of all devices of one config entry."""

    config_entry: SungrowConfigEntry

    def __init__(self, hass: HomeAssistant, entry: SungrowConfigEntry, client: ReadOnlyModbusClient) -> None:
        """Set up the coordinator; the devices are identified on the first refresh."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.data[CONF_HOST]}:{entry.data[CONF_PORT]}",
            update_interval=timedelta(seconds=entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)),
        )
        self.client = client
        self.devices: dict[str, SungrowDevice] = {}
        #: Registry id of the main device; a wallbox read through it links to it.
        self.main_device_id: str | None = None
        self._failures = 0
        self._retry_at = 0.0
        self._reload_scheduled = False
        self._capabilities_known = False

    async def _async_setup(self) -> None:
        """Find out which devices answer."""
        data = self.config_entry.data
        try:
            identity, values = await async_identify(self.client, data[CONF_DEVICE_TYPE], data[CONF_UNIT_ID])
        except DeviceNotFound as err:
            await self.client.close()
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="device_not_found",
                translation_placeholders={"error": str(err)},
            ) from err
        except ModbusError as err:
            await self.client.close()
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="cannot_connect",
                translation_placeholders={"error": str(err)},
            ) from err
        unique_id = self.config_entry.unique_id
        if unique_id and identity.serial and identity.serial != unique_id:
            await self.client.close()
            raise ConfigEntryError(
                translation_domain=DOMAIN,
                translation_key="wrong_device",
                translation_placeholders={"host": data[CONF_HOST]},
            )
        devices = {SLOT_MAIN: SungrowDevice(self.client, identity, values)}
        if wallbox_unit := data.get(CONF_WALLBOX_UNIT):
            try:
                wallbox_identity, wallbox_values = await async_identify(self.client, WALLBOX, wallbox_unit)
            except (DeviceNotFound, ModbusError) as err:
                _LOGGER.warning("The wallbox at unit %s did not answer, it is left out for now: %s", wallbox_unit, err)
            else:
                devices[SLOT_WALLBOX] = SungrowDevice(self.client, wallbox_identity, wallbox_values)
        self.devices = devices

    async def _async_update_data(self) -> dict[str, dict[str, Any]]:
        """Read all devices once."""
        now = time.monotonic()
        if now < self._retry_at:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="waiting",
                translation_placeholders={"seconds": str(round(self._retry_at - now))},
            )
        today = dt_util.now().date()
        data: dict[str, dict[str, Any]] = {}
        for slot, device in self.devices.items():
            try:
                data[slot] = await device.async_poll(now, today)
            except ModbusError as err:
                if slot != SLOT_MAIN:
                    _LOGGER.debug("The device in slot %s did not answer: %s", slot, err)
                    data[slot] = {}
                    continue
                self._failures += 1
                self._retry_at = time.monotonic() + RETRY_BACKOFF[min(self._failures, len(RETRY_BACKOFF) - 1)]
                await self.client.close()
                raise UpdateFailed(
                    translation_domain=DOMAIN,
                    translation_key="cannot_connect",
                    translation_placeholders={"error": str(err)},
                ) from err
        self._failures = 0
        self._retry_at = 0.0
        self._check_capabilities()
        return data

    def _check_capabilities(self) -> None:
        """Reload when a part shows up that had no entities yet (MPPT3 at sunrise, ...)."""
        grown: set[str] = set()
        for slot, device in self.devices.items():
            found = device.probe()
            if not self._capabilities_known:
                device.capabilities = found | self._registered_capabilities(slot, device)
            elif new := found - device.capabilities:
                grown |= new
        self._capabilities_known = True
        if grown and not self._reload_scheduled:
            self._reload_scheduled = True
            _LOGGER.info("New parts found (%s); reloading to add their entities", ", ".join(sorted(grown)))
            self.hass.config_entries.async_schedule_reload(self.config_entry.entry_id)

    def _registered_capabilities(self, slot: str, device: SungrowDevice) -> frozenset[str]:
        """Return the capabilities of the entities this device already has.

        Some parts only show themselves now and then: a wallbox behind an
        iHomeManager only while a car is plugged in, an MPP tracker only in
        daylight. Once their entities exist, a restart in between must not
        leave them unavailable; they go only when the user removes them.
        """
        registry = er.async_get(self.hass)
        prefix = f"{device_unique_id(self.config_entry, slot, device)}_"
        keys = {
            entity.unique_id.removeprefix(prefix)
            for entity in er.async_entries_for_config_entry(registry, self.config_entry.entry_id)
            if entity.unique_id.startswith(prefix)
        }
        known: set[str] = set()
        for field in device.profile.fields:
            if field.key in keys:
                known |= field.requires
        return frozenset(known)

    async def async_shutdown(self) -> None:
        """Stop polling and close the connection."""
        await super().async_shutdown()
        await self.client.close()
