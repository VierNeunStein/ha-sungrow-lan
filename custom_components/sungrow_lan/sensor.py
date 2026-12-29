"""Sensors for Sungrow LAN: every value is read-only."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from homeassistant.components.sensor import (
    RestoreSensor,
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import DOMAIN, SLOT_MAIN
from .coordinator import SungrowConfigEntry, SungrowCoordinator, device_unique_id
from .device import SungrowDevice
from .entity import SungrowEntity
from .house import HOUSE_ENERGY, Inverter, house_energy
from .meter import ENTERED_AT, METER_READINGS, READING, MeterReading, estimate
from .models import HOME_MANAGER, HYBRID, STRING
from .registers import BATTERY, Field

# Values come from the coordinator; nothing is sent to the device.
PARALLEL_UPDATES = 0


def describe(field: Field) -> SensorEntityDescription:
    """Return the entity description of a value."""
    return SensorEntityDescription(
        key=field.key,
        translation_key=field.key,
        native_unit_of_measurement=field.unit,
        device_class=SensorDeviceClass(field.device_class) if field.device_class else None,
        state_class=SensorStateClass(field.state_class) if field.state_class else None,
        suggested_display_precision=field.precision,
        suggested_unit_of_measurement=field.suggested_unit,
        entity_category=EntityCategory.DIAGNOSTIC if field.diagnostic else None,
        entity_registry_enabled_default=field.enabled,
        options=list(field.options) if field.options else None,
    )


def wanted(device: SungrowDevice, field: Field) -> bool:
    """Return True if the device should get an entity for ``field``."""
    return field.entity and field.key not in device.refused and field.requires <= device.capabilities


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SungrowConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add a sensor for every value the devices have."""
    coordinator = entry.runtime_data
    entities: list[SungrowSensor] = []
    for slot, device in coordinator.devices.items():
        for field in device.profile.fields:
            if not wanted(device, field):
                continue
            sensor_class = SungrowCounterSensor if field.counter else SungrowSensor
            entities.append(sensor_class(coordinator, slot, field))
    if coordinator.devices[SLOT_MAIN].profile.kind == HOME_MANAGER:
        entities.append(SungrowHouseEnergySensor(coordinator, SLOT_MAIN, HOUSE_ENERGY))
    registry = er.async_get(hass)
    prefix = device_unique_id(entry, SLOT_MAIN, coordinator.devices[SLOT_MAIN])
    for meter in METER_READINGS:
        if meter.field.key in entry.options:
            entities.append(SungrowMeterReadingSensor(coordinator, meter))
        elif entity_id := registry.async_get_entity_id("sensor", DOMAIN, f"{prefix}_{meter.field.key}"):
            # The user took the reading out of the options again.
            registry.async_remove(entity_id)
    async_add_entities(entities)


def local_timestamp(seconds: int) -> datetime | None:
    """Turn seconds since 1970 counted in local time (as the wallbox counts) into a time."""
    try:
        naive = datetime.fromtimestamp(seconds, UTC).replace(tzinfo=None)
    except (OverflowError, OSError, ValueError):
        return None
    return naive.replace(tzinfo=dt_util.get_default_time_zone())


class SungrowSensor(SungrowEntity, SensorEntity):
    """A value of a Sungrow device."""

    def __init__(self, coordinator: SungrowCoordinator, slot: str, field: Field) -> None:
        """Set up the sensor."""
        super().__init__(coordinator, slot, field)
        self.entity_description = describe(field)

    @property
    def native_value(self) -> Any:
        """Return the value."""
        value = (self.coordinator.data or {}).get(self.slot, {}).get(self.field.key)
        if value is not None and self.field.local_timestamp:
            return local_timestamp(value)
        return value


class SungrowCounterSensor(SungrowSensor, RestoreSensor):
    """An energy counter; its last value survives a restart to guard the next reading."""

    async def async_added_to_hass(self) -> None:
        """Give the counter guard the value from before the restart."""
        await super().async_added_to_hass()
        last = await self.async_get_last_sensor_data()
        if last is None or last.native_value is None or last.native_unit_of_measurement != self.field.unit:
            return
        try:
            value = float(last.native_value)
        except (TypeError, ValueError):
            return
        state = await self.async_get_last_state()
        day = dt_util.as_local(state.last_updated).date() if state is not None else None
        self.sungrow_device.seed_counter(self.field.key, value, day)


class SungrowHouseEnergySensor(SungrowSensor):
    """The house's energy use: the iHomeManager's grid counters and the inverters' counters, balanced.

    The inverters are the other entries of this integration; their last
    readings are used, nothing extra is read from any device.
    """

    def _inverters(self) -> list[Inverter]:
        """Return the counters of every inverter entry that is set up and answering."""
        inverters: list[Inverter] = []
        for entry in self.hass.config_entries.async_entries(DOMAIN):
            if entry.state is not ConfigEntryState.LOADED:
                continue
            coordinator: SungrowCoordinator = entry.runtime_data
            device = coordinator.devices.get(SLOT_MAIN)
            if device is None or device.profile.kind not in (HYBRID, STRING):
                continue
            values = (coordinator.data or {}).get(SLOT_MAIN)
            if not coordinator.last_update_success or not values:
                # An inverter that does not answer would drop out of the sum.
                return []
            inverters.append(Inverter(values, BATTERY in device.capabilities))
        return inverters

    @property
    def native_value(self) -> float | None:
        """Return the balance in kWh."""
        values = (self.coordinator.data or {}).get(self.slot, {})
        return house_energy(values, self._inverters())

    @property
    def available(self) -> bool:
        """Return True while every term is known."""
        return super().available and self.native_value is not None


class SungrowMeterReadingSensor(SungrowSensor):
    """An estimate of the utility meter's reading, counted on from the reading the user entered.

    For information only, not for billing.
    """

    def __init__(self, coordinator: SungrowCoordinator, meter: MeterReading) -> None:
        """Set up the sensor from the reading in the options."""
        super().__init__(coordinator, SLOT_MAIN, meter.field)
        self._counter_key = meter.counter_key
        self._entered = coordinator.config_entry.options[meter.field.key]
        self._attr_extra_state_attributes = {
            "entered_reading": self._entered[READING],
            ENTERED_AT: self._entered[ENTERED_AT],
        }

    @property
    def native_value(self) -> float | None:
        """Return the estimated reading in kWh."""
        return estimate(self._entered, self.sungrow_device.live_counter(self._counter_key))
