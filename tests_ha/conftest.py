"""Fixtures for the Home Assistant tests.

The network is replaced by ``FakeNetwork``: every client the integration creates
(``ReadOnlyModbusClient`` as used in ``coordinator.py``) is a ``FakeClient`` that
answers from the simulated devices in ``tests/devices.py``. The real client is
tested against a Modbus TCP server in ``tests/test_modbus.py``.
"""

from __future__ import annotations

from collections.abc import Generator
import importlib.util
from pathlib import Path
import ssl
from types import ModuleType
from typing import Any
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sungrow_lan.const import (
    CONF_DEVICE_TYPE,
    CONF_TLS,
    CONF_UNIT_ID,
    DOMAIN,
)
from custom_components.sungrow_lan.modbus import (
    READ_FUNCTIONS,
    ModbusConnectionError,
    ModbusExceptionResponse,
)
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

PACKAGE = "custom_components.sungrow_lan"
HOST = "192.0.2.20"  # documentation addresses, never reached
OTHER_HOST = "192.0.2.30"
WALLBOX_HOST = "192.0.2.21"
PORT = 502
WALLBOX_PORT = 516


def _load_devices() -> ModuleType:
    # Loaded by path: importing the ``tests`` package would register a stub of the
    # integration that hides its real ``__init__`` from Home Assistant.
    path = Path(__file__).resolve().parents[1] / "tests" / "devices.py"
    spec = importlib.util.spec_from_file_location("_sungrow_test_devices", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


devices = _load_devices()


class FakeClient:
    """Stands in for ``ReadOnlyModbusClient`` and answers from a ``FakeNetwork``."""

    def __init__(
        self, network: FakeNetwork, host: str, port: int = 502, *, ssl_context: ssl.SSLContext | None = None, **_: Any
    ) -> None:
        self.network = network
        self.host = host
        self.port = port
        self.ssl_context = ssl_context
        self.requests = 0
        self.errors = 0
        self.connects = 0
        self.closed = False
        self._open = False

    @property
    def connected(self) -> bool:
        return self._open

    @property
    def uses_tls(self) -> bool:
        return self.ssl_context is not None

    async def read_registers(self, unit: int, function: int, address: int, count: int) -> list[int]:
        # The real client refuses anything but reads; here every request is recorded and checked.
        assert function in READ_FUNCTIONS
        self.requests += 1
        self.network.requests.append((self.host, self.port, unit, function, address + 1, count))
        if self.network.error is not None:
            self.errors += 1
            self._open = False
            raise self.network.error
        units = self.network.devices.get((self.host, self.port))
        if units is None:
            self.errors += 1
            raise ModbusConnectionError(f"Could not connect to {self.host}:{self.port}")
        if not self._open:
            self._open = True
            self.connects += 1
        registers = units.get(unit)
        if registers is None:
            self.errors += 1
            raise ModbusExceptionResponse(function, 11)  # what a gateway answers for an unknown unit
        words = registers.read(devices.FUNCTION_TABLES[function], address + 1, count)
        if words is None:
            self.errors += 1
            raise ModbusExceptionResponse(function, 2)
        return words

    async def close(self) -> None:
        self._open = False
        self.closed = True


class FakeNetwork:
    """Simulated Sungrow devices, by address, port and unit id."""

    def __init__(self) -> None:
        self.devices: dict[tuple[str, int], dict[int, Any]] = {}
        self.clients: list[FakeClient] = []
        self.requests: list[tuple[str, int, int, int, int, int]] = []
        #: Raised by every read while set (a device that went away).
        self.error: Exception | None = None

    def add(self, host: str, port: int, unit: int, registers: Any) -> Any:
        """Put a device on the network."""
        self.devices.setdefault((host, port), {})[unit] = registers
        return registers

    def client(self, host: str, port: int = 502, **kwargs: Any) -> FakeClient:
        """Create a client, as the integration does."""
        client = FakeClient(self, host, port, **kwargs)
        self.clients.append(client)
        return client


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Let Home Assistant load the integration from custom_components."""


@pytest.fixture
def network() -> Generator[FakeNetwork]:
    """Replace the Modbus client everywhere it is created."""
    fake = FakeNetwork()
    with patch(f"{PACKAGE}.coordinator.ReadOnlyModbusClient", fake.client):
        yield fake


def inverter_entry(unique_id: str = devices.HYBRID_SERIAL, **data: Any) -> MockConfigEntry:
    """A config entry as the config flow creates it (for the SH10RT-20 in ``devices.hybrid``)."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="Sungrow inverter",
        unique_id=unique_id,
        data={CONF_DEVICE_TYPE: "inverter", CONF_HOST: HOST, CONF_PORT: PORT, CONF_UNIT_ID: 1, CONF_TLS: False} | data,
    )


async def setup_entry(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Add (unless already added) and set up a config entry."""
    if hass.config_entries.async_get_entry(entry.entry_id) is None:
        entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def device_entry(hass: HomeAssistant, entry: MockConfigEntry, device_id: str) -> dr.DeviceEntry | None:
    """Return the registry entry of the device with the id ``device_id`` (its serial)."""
    for device in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id):
        if (DOMAIN, device_id) in device.identifiers:
            return device
    return None


def entity_id(hass: HomeAssistant, device_id: str, key: str) -> str | None:
    """Return the entity id of value ``key`` of the device with the id ``device_id`` (its serial)."""
    return er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{device_id}_{key}")


def state_of(hass: HomeAssistant, device_id: str, key: str) -> str | None:
    """Return the state of value ``key``, or None if there is no such entity."""
    if (found := entity_id(hass, device_id, key)) is None:
        return None
    state = hass.states.get(found)
    return state.state if state is not None else None
