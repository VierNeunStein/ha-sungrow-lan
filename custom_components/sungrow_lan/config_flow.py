"""Config flow for Sungrow LAN.

The user picks the kind of device, enters its address, and the flow reads the
device type code to find out the exact model. Nothing is ever written.
"""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntryState, ConfigFlow, ConfigFlowResult, OptionsFlowWithReload
from homeassistant.const import CONF_HOST, CONF_PORT, CONF_SCAN_INTERVAL, UnitOfEnergy
from homeassistant.core import callback
import homeassistant.helpers.config_validation as cv
from homeassistant.helpers.selector import NumberSelector, NumberSelectorConfig, NumberSelectorMode
from homeassistant.util import dt as dt_util

from .const import (
    CONF_DEVICE_TYPE,
    CONF_SEARCH_WALLBOX,
    CONF_TLS,
    CONF_UNIT_ID,
    CONF_WALLBOX_UNIT,
    DEFAULT_PORTS,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_UNITS,
    DEVICE_TYPES,
    DOMAIN,
    MANUFACTURER,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
    SLOT_MAIN,
    SLOT_WALLBOX,
)
from .coordinator import SungrowConfigEntry, SungrowCoordinator, create_client
from .device import INVERTER, DeviceNotFound, async_find_wallbox, async_identify
from .meter import COUNTER, ENTERED_AT, METER_READINGS, READING, estimate
from .modbus import ModbusError
from .models import HOME_MANAGER, WALLBOX, Identity

_LOGGER = logging.getLogger(__name__)

UNIT_ID = vol.All(vol.Coerce(int), vol.Range(min=0, max=255))
METER_READING = NumberSelector(
    NumberSelectorConfig(
        min=0,
        max=99_999_999,
        step="any",
        mode=NumberSelectorMode.BOX,
        unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
    )
)


def _schema(device_type: str, *, reconfigure: bool = False) -> vol.Schema:
    """Return the form for a device type."""
    fields: dict[Any, Any] = {
        vol.Required(CONF_HOST): cv.string,
        vol.Required(CONF_PORT, default=DEFAULT_PORTS[device_type]): cv.port,
        vol.Required(CONF_UNIT_ID, default=DEFAULT_UNITS[device_type]): UNIT_ID,
    }
    if device_type == WALLBOX:
        fields[vol.Required(CONF_TLS, default=True)] = cv.boolean
    if device_type == INVERTER and not reconfigure:
        fields[vol.Required(CONF_SEARCH_WALLBOX, default=False)] = cv.boolean
    return vol.Schema(fields)


async def _async_probe(data: dict[str, Any], *, search_wallbox: bool = False) -> tuple[Identity, Identity | None]:
    """Connect, find out what answers, and disconnect again."""
    client = create_client(data[CONF_HOST], data[CONF_PORT], data.get(CONF_TLS, False), data[CONF_DEVICE_TYPE])
    try:
        identity, _values = await async_identify(client, data[CONF_DEVICE_TYPE], data[CONF_UNIT_ID])
        wallbox = None
        if search_wallbox and (found := await async_find_wallbox(client)) is not None:
            wallbox = found[0]
        return identity, wallbox
    finally:
        await client.close()


class SungrowLanConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up a Sungrow device on the local network."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask which kind of device to add."""
        return self.async_show_menu(step_id="user", menu_options=list(DEVICE_TYPES))

    async def async_step_inverter(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Add an inverter (through its WiNet-S dongle or its LAN port)."""
        return await self._async_step_device(INVERTER, user_input)

    async def async_step_home_manager(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Add an iHomeManager."""
        return await self._async_step_device(HOME_MANAGER, user_input)

    async def async_step_wallbox(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Add a wallbox at its own address."""
        return await self._async_step_device(WALLBOX, user_input)

    async def _async_step_device(self, device_type: str, user_input: dict[str, Any] | None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {"error": ""}
        if user_input is not None:
            search_wallbox = user_input.get(CONF_SEARCH_WALLBOX, False)
            data = {
                CONF_DEVICE_TYPE: device_type,
                CONF_HOST: user_input[CONF_HOST].strip(),
                CONF_PORT: user_input[CONF_PORT],
                CONF_UNIT_ID: user_input[CONF_UNIT_ID],
                CONF_TLS: user_input.get(CONF_TLS, False),
            }
            try:
                identity, wallbox = await _async_probe(data, search_wallbox=search_wallbox)
            except DeviceNotFound as err:
                errors["base"] = "device_not_found"
                placeholders["error"] = str(err)
            except ModbusError as err:
                errors["base"] = "cannot_connect"
                placeholders["error"] = str(err)
            except Exception:
                _LOGGER.exception("Unexpected error while reading the device")
                errors["base"] = "unknown"
            else:
                if search_wallbox and wallbox is None:
                    errors["base"] = "wallbox_not_found"
                elif wallbox is not None and self._wallbox_configured(wallbox):
                    errors["base"] = "wallbox_already_configured"
                elif device_type == WALLBOX and self._wallbox_configured(identity):
                    return self.async_abort(reason="already_configured")
                else:
                    if wallbox is not None:
                        data[CONF_WALLBOX_UNIT] = wallbox.unit
                    return await self._async_create(identity, data)
        return self.async_show_form(
            step_id=device_type,
            data_schema=self.add_suggested_values_to_schema(_schema(device_type), user_input or {}),
            errors=errors,
            description_placeholders=placeholders,
        )

    async def _async_create(self, identity: Identity, data: dict[str, Any]) -> ConfigFlowResult:
        if identity.serial:
            await self.async_set_unique_id(identity.serial)
            self._abort_if_unique_id_configured(updates={CONF_HOST: data[CONF_HOST], CONF_PORT: data[CONF_PORT]})
        else:
            self._async_abort_entries_match(
                {CONF_HOST: data[CONF_HOST], CONF_PORT: data[CONF_PORT], CONF_UNIT_ID: data[CONF_UNIT_ID]}
            )
        return self.async_create_entry(title=f"{MANUFACTURER} {identity.model}", data=data)

    def _wallbox_configured(self, wallbox: Identity) -> bool:
        """Return True if the wallbox is already set up, on its own or behind an inverter."""
        if not wallbox.serial:
            return False
        for entry in self._async_current_entries(include_ignore=False):
            if entry.unique_id == wallbox.serial:
                return True
            coordinator = getattr(entry, "runtime_data", None)
            device = getattr(coordinator, "devices", {}).get(SLOT_WALLBOX)
            if device is not None and device.identity.serial == wallbox.serial:
                return True
        return False

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Change the address of a device that is already set up."""
        entry = self._get_reconfigure_entry()
        device_type = entry.data[CONF_DEVICE_TYPE]
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {"error": ""}
        if user_input is not None:
            updates = {
                CONF_HOST: user_input[CONF_HOST].strip(),
                CONF_PORT: user_input[CONF_PORT],
                CONF_UNIT_ID: user_input[CONF_UNIT_ID],
                CONF_TLS: user_input.get(CONF_TLS, entry.data.get(CONF_TLS, False)),
            }
            try:
                identity, _wallbox = await _async_probe({**entry.data, **updates})
            except DeviceNotFound as err:
                errors["base"] = "device_not_found"
                placeholders["error"] = str(err)
            except ModbusError as err:
                errors["base"] = "cannot_connect"
                placeholders["error"] = str(err)
            except Exception:
                _LOGGER.exception("Unexpected error while reading the device")
                errors["base"] = "unknown"
            else:
                if entry.unique_id:
                    await self.async_set_unique_id(identity.serial)
                    self._abort_if_unique_id_mismatch(reason="wrong_device")
                return self.async_update_reload_and_abort(entry, data_updates=updates)
        suggested = {**entry.data, **(user_input or {})}
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(_schema(device_type, reconfigure=True), suggested),
            errors=errors,
            description_placeholders=placeholders,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: SungrowConfigEntry) -> SungrowOptionsFlow:
        """Return the options flow."""
        return SungrowOptionsFlow()


class SungrowOptionsFlow(OptionsFlowWithReload):
    """Change how often the devices are read, and enter the reading of the electricity meter.

    The reading is only saved in Home Assistant; nothing is sent to a device.
    """

    def __init__(self) -> None:
        """Set up the flow."""
        #: The estimates shown in the form, to notice which ones the user changed.
        self._shown: dict[str, float] = {}

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask what to change; a wallbox has no grid counters, so only the interval is left."""
        if self.config_entry.data[CONF_DEVICE_TYPE] == WALLBOX:
            return await self.async_step_interval()
        return self.async_show_menu(step_id="init", menu_options=["interval", "meter_reading"])

    async def async_step_interval(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Change how often the devices are read."""
        if user_input is not None:
            return self.async_create_entry(data={**self.config_entry.options, **user_input})
        schema = vol.Schema(
            {
                vol.Required(CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL): vol.All(
                    vol.Coerce(int), vol.Range(min=MIN_SCAN_INTERVAL, max=MAX_SCAN_INTERVAL)
                ),
            }
        )
        return self.async_show_form(
            step_id="interval",
            data_schema=self.add_suggested_values_to_schema(schema, self.config_entry.options),
        )

    def _grid_counters(self) -> dict[str, float]:
        """Return the current grid counters by the key of their meter reading; empty while there are none."""
        if self.config_entry.state is not ConfigEntryState.LOADED:
            return {}
        coordinator: SungrowCoordinator = self.config_entry.runtime_data
        if not coordinator.last_update_success:
            return {}
        device = coordinator.devices[SLOT_MAIN]
        return {
            meter.field.key: counter
            for meter in METER_READINGS
            if (counter := device.live_counter(meter.counter_key)) is not None
        }

    async def async_step_meter_reading(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Enter what the electricity meter shows now."""
        options = dict(self.config_entry.options)
        counters = self._grid_counters()
        if not counters:
            return self.async_abort(reason="no_grid_counter")
        if user_input is not None:
            for key, counter in counters.items():
                reading = user_input.get(key)
                if reading is None:
                    options.pop(key, None)
                elif key not in options or reading != self._shown.get(key):
                    options[key] = {
                        READING: reading,
                        COUNTER: counter,
                        ENTERED_AT: dt_util.utcnow().isoformat(timespec="seconds"),
                    }
            return self.async_create_entry(data=options)
        self._shown = {
            key: value
            for key, counter in counters.items()
            if key in options and (value := estimate(options[key], counter)) is not None
        }
        schema = vol.Schema({vol.Optional(key): METER_READING for key in counters})
        return self.async_show_form(
            step_id="meter_reading",
            data_schema=self.add_suggested_values_to_schema(schema, self._shown),
        )
