"""Building blocks shared by the device profiles."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Final

from ..models import Identity
from ..registers import Calc, Counter, DType, Field, Reg, Table

INPUT: Final = Table.INPUT
HOLDING: Final = Table.HOLDING

POWER: Final = {"unit": "W", "device_class": "power", "state_class": "measurement", "precision": 0}

#: 0xAA / 0x55 switches, as used by several holding registers.
ON_OFF: Final[Mapping[int, str]] = {0xAA: "on", 0x55: "off"}

#: Forced charge/discharge command (hybrid 13051, iHomeManager 8025).
FORCED_COMMANDS: Final[Mapping[int, str]] = {0xAA: "charge", 0xBB: "discharge", 0xCC: "stop"}

#: Running / work state. A WiNet-S re-encodes some codes (0x0040 -> 0x0000,
#: 0x0080 -> 0x8100), so both spellings are listed.
RUNNING_STATES: Final[Mapping[int, str]] = {
    0x0000: "running",
    0x0001: "stop",
    0x0002: "key_stop",
    0x0004: "emergency_stop",
    0x0008: "standby",
    0x0010: "initial_standby",
    0x0014: "microgrid",
    0x0020: "starting",
    0x0040: "running",
    0x0041: "off_grid_charge",
    0x0080: "derating",
    0x0100: "fault",
    0x0200: "update_failed",
    0x0400: "maintenance",
    0x0800: "forced_mode",
    0x1000: "off_grid",
    0x1111: "uninitialized",
    0x1200: "initial_standby",
    0x1300: "key_stop",
    0x1400: "standby",
    0x1500: "emergency_stop",
    0x1600: "starting",
    0x1700: "afci_self_test",
    0x1800: "station_building",
    0x1900: "safe_mode",
    0x2000: "open_loop",
    0x2500: "communication_fault",
    0x2501: "restarting",
    0x4000: "external_ems",
    0x4001: "emergency_charging",
    0x5500: "fault",
    0x8000: "stop",
    0x8100: "derating",
    0x8200: "dispatch",
    0x9100: "warning",
}

#: The string inverters' work state (input 5038) uses a subset of the codes.
WORK_STATES: Final[Mapping[int, str]] = {
    code: RUNNING_STATES[code]
    for code in (0x0000, 0x8000, 0x1300, 0x1500, 0x1400, 0x1200, 0x1600, 0x9100, 0x8100, 0x8200, 0x5500, 0x2500, 0x1111)
}


@dataclass(frozen=True, slots=True)
class Profile:
    """Everything the integration knows about one kind of device."""

    kind: str
    fields: tuple[Field, ...]
    #: Returns the capabilities (battery, meter, ...) the values show.
    probe: Callable[[Mapping[str, Any], Identity], frozenset[str]]
    #: The highest believable energy flow in kW, for the counter guards.
    max_rate_kw: float = 100.0

    @property
    def registers(self) -> tuple[Reg, ...]:
        """Return the rows read from registers."""
        return tuple(field for field in self.fields if isinstance(field, Reg))

    @property
    def calcs(self) -> tuple[Calc, ...]:
        """Return the rows computed from other values."""
        return tuple(field for field in self.fields if isinstance(field, Calc))


def power(key: str, address: int, *, dtype: DType = DType.S32, scale: float = 1, **kwargs: Any) -> Reg:
    """Return a power reading in watts."""
    return Reg(key=key, address=address, dtype=dtype, scale=scale, **(POWER | kwargs))


def power_calc(key: str, func: Callable[[Mapping[str, Any]], Any], **kwargs: Any) -> Calc:
    """Return a computed power in watts."""
    return Calc(key=key, func=func, **(POWER | kwargs))


def energy(
    key: str,
    address: int,
    counter: Counter,
    *,
    dtype: DType = DType.U32,
    scale: float = 0.1,
    unit: str = "kWh",
    **kwargs: Any,
) -> Reg:
    """Return an energy counter."""
    defaults = {
        "unit": unit,
        "device_class": "energy",
        "state_class": "total_increasing",
        "precision": 1,
        "counter": counter,
    }
    return Reg(key=key, address=address, dtype=dtype, scale=scale, **(defaults | kwargs))


def voltage(key: str, address: int, *, scale: float = 0.1, **kwargs: Any) -> Reg:
    """Return a voltage in volts."""
    defaults = {"unit": "V", "device_class": "voltage", "state_class": "measurement", "precision": 1}
    return Reg(key=key, address=address, scale=scale, **(defaults | kwargs))


def current(key: str, address: int, *, dtype: DType = DType.U16, scale: float = 0.1, **kwargs: Any) -> Reg:
    """Return a current in amperes."""
    defaults = {"unit": "A", "device_class": "current", "state_class": "measurement", "precision": 1}
    return Reg(key=key, address=address, dtype=dtype, scale=scale, **(defaults | kwargs))


def temperature(key: str, address: int, **kwargs: Any) -> Reg:
    """Return a temperature in degrees Celsius (signed, 0.1 degree steps)."""
    defaults = {"unit": "°C", "device_class": "temperature", "state_class": "measurement", "precision": 1}
    return Reg(key=key, address=address, dtype=DType.S16, scale=0.1, **(defaults | kwargs))


def percent(key: str, address: int, *, scale: float = 0.1, **kwargs: Any) -> Reg:
    """Return a percentage."""
    defaults = {"unit": "%", "state_class": "measurement", "precision": 1}
    return Reg(key=key, address=address, scale=scale, **(defaults | kwargs))


def frequency(key: str, address: int, *, scale: float = 0.01, **kwargs: Any) -> Reg:
    """Return a frequency in hertz."""
    defaults = {"unit": "Hz", "device_class": "frequency", "state_class": "measurement", "precision": 2}
    return Reg(key=key, address=address, scale=scale, **(defaults | kwargs))


def enum(key: str, address: int, states: Mapping[int, str], **kwargs: Any) -> Reg:
    """Return a value that is one of a few named states."""
    return Reg(key=key, address=address, states=states, device_class="enum", **kwargs)


def text(key: str, address: int, length: int, **kwargs: Any) -> Reg:
    """Return a text value (serial number, firmware version, ...)."""
    return Reg(key=key, address=address, dtype=DType.STRING, length=length, **kwargs)


def present(values: Mapping[str, Any], *keys: str) -> bool:
    """Return True if any of the values is there and not zero.

    Some gateways answer zero instead of "not available" for a part that is not
    installed, so zero alone never proves a part exists.
    """
    return any(values.get(key) not in (None, 0) for key in keys)
