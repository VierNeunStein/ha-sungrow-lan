"""Base entity for Sungrow LAN."""

from __future__ import annotations

import dataclasses
from typing import Any, Final

from homeassistant.core import callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER, SLOT_MAIN
from .coordinator import SungrowConfigEntry, SungrowCoordinator
from .device import SungrowDevice
from .registers import Field


def _device_info_fields() -> frozenset[str]:
    """Return the fields a device info has in the running Home Assistant version."""
    # A dataclass since Home Assistant 2026.12, a TypedDict before.
    if dataclasses.is_dataclass(DeviceInfo):
        return frozenset(field.name for field in dataclasses.fields(DeviceInfo))
    return DeviceInfo.__required_keys__ | DeviceInfo.__optional_keys__


#: Newer Home Assistant versions link a device to the device it is reached through by
#: that device's registry id (``via_device_id``); older ones by its identifier
#: (``via_device``, deprecated since).
LINK_BY_ID: Final = "via_device_id" in _device_info_fields()


def device_unique_id(entry: SungrowConfigEntry, slot: str, device: SungrowDevice) -> str:
    """Return the id of a device: its serial number, or the entry's id where it has none."""
    return device.identity.serial or f"{entry.entry_id}_{slot}"


def device_info(coordinator: SungrowCoordinator, slot: str) -> DeviceInfo:
    """Return the device registry entry for the device in ``slot``."""
    device = coordinator.devices[slot]
    identity = device.identity
    link: dict[str, Any] = {}
    if slot != SLOT_MAIN:
        main = coordinator.devices[SLOT_MAIN]
        if not LINK_BY_ID:
            link["via_device"] = (DOMAIN, device_unique_id(coordinator.config_entry, SLOT_MAIN, main))
        elif coordinator.main_device_id is not None:
            link["via_device_id"] = coordinator.main_device_id
    return DeviceInfo(
        identifiers={(DOMAIN, device_unique_id(coordinator.config_entry, slot, device))},
        manufacturer=MANUFACTURER,
        model=identity.model,
        model_id=f"0x{identity.code:04X}" if identity.code is not None else None,
        name=f"{MANUFACTURER} {identity.model}",
        serial_number=identity.serial,
        sw_version=identity.firmware,
        **link,
    )


@callback
def async_register_main_device(coordinator: SungrowCoordinator) -> None:
    """Register the main device first, so that a wallbox read through it can link to it."""
    registry = dr.async_get(coordinator.hass)
    entry_id = coordinator.config_entry.entry_id
    info = device_info(coordinator, SLOT_MAIN)
    if hasattr(registry, "async_get_or_create_from_info"):  # Home Assistant 2026.12 and later
        device = registry.async_get_or_create_from_info(config_entry_id=entry_id, device_info=info)
    else:
        device = registry.async_get_or_create(config_entry_id=entry_id, **info)
    coordinator.main_device_id = device.id


class SungrowEntity(CoordinatorEntity[SungrowCoordinator]):
    """An entity that shows one value of one device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: SungrowCoordinator, slot: str, field: Field) -> None:
        """Set up the entity for ``field`` of the device in ``slot``."""
        super().__init__(coordinator)
        self.slot = slot
        self.field = field
        device = coordinator.devices[slot]
        self._attr_unique_id = f"{device_unique_id(coordinator.config_entry, slot, device)}_{field.key}"
        self._attr_device_info = device_info(coordinator, slot)

    @property
    def sungrow_device(self) -> SungrowDevice:
        """Return the device this entity belongs to."""
        return self.coordinator.devices[self.slot]

    @property
    def available(self) -> bool:
        """Return True while the device answers."""
        return super().available and bool(self.coordinator.data and self.coordinator.data.get(self.slot))
