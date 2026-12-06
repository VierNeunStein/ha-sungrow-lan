"""Register definitions and decoding, free of Home Assistant imports.

Each device profile (``profiles/``) is a table of :class:`Reg` rows (a value
read from a register) and :class:`Calc` rows (a value computed from others).
A row also says how Home Assistant should show the value: unit, device class,
state class and so on, as plain strings that the sensor platform turns into
Home Assistant's enums.

Conventions, as in Sungrow's protocol documents:

* ``address`` is the register number printed in the documents (1-based); the
  address sent on the wire is one less;
* 32-bit values are sent low word first;
* "not available" is 0xFFFF / 0xFFFFFFFF unsigned and 0x7FFF / 0x7FFFFFFF
  signed.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from functools import cache
from typing import Any, Final


class Table(StrEnum):
    """Which register table a value lives in."""

    INPUT = "input"  # read with function code 4
    HOLDING = "holding"  # read with function code 3 (never written)


FUNCTION_CODE: Final[Mapping[Table, int]] = {Table.INPUT: 4, Table.HOLDING: 3}


class DType(StrEnum):
    """How register words are turned into a number or text."""

    U16 = "u16"
    S16 = "s16"
    U32 = "u32"
    S32 = "s32"
    STRING = "string"


WIDTH: Final[Mapping[DType, int]] = {DType.U16: 1, DType.S16: 1, DType.U32: 2, DType.S32: 2}

#: The values that mean "not available" for each type.
UNAVAILABLE: Final[Mapping[DType, frozenset[int]]] = {
    DType.U16: frozenset({0xFFFF}),
    DType.S16: frozenset({0x7FFF, -0x8000}),
    DType.U32: frozenset({0xFFFFFFFF}),
    DType.S32: frozenset({0x7FFFFFFF, -0x80000000}),
    DType.STRING: frozenset(),
}


class Counter(StrEnum):
    """Energy counters get protection against glitches (see ``guards.py``)."""

    LIFETIME = "lifetime"  # never goes down
    RESETTING = "resetting"  # goes back to zero each day or each charging session


#: State of an enum value whose code is not in the table.
OTHER: Final = "other"

# Capabilities a row can depend on (see the profiles' ``probe`` functions).
BATTERY: Final = "battery"
METER: Final = "meter"
THREE_PHASE: Final = "three_phase"
CHARGER: Final = "charger"


def mppt(number: int) -> str:
    """Return the capability name for MPP tracker ``number``."""
    return f"mppt{number}"


@dataclass(frozen=True, kw_only=True, slots=True)
class Field:
    """A value the integration offers, and how Home Assistant should show it."""

    key: str
    unit: str | None = None
    device_class: str | None = None
    state_class: str | None = None
    precision: int | None = None
    suggested_unit: str | None = None
    diagnostic: bool = False
    enabled: bool = True
    #: False for helper values that only feed calculations.
    entity: bool = True
    #: Capabilities the device must have for the entity to be created.
    requires: frozenset[str] = frozenset()
    counter: Counter | None = None
    #: The value is seconds since 1970 counted in the device's local time.
    local_timestamp: bool = False

    @property
    def options(self) -> tuple[str, ...] | None:
        """Return the possible states of an enum value."""
        return None


@dataclass(frozen=True, kw_only=True, slots=True)
class Reg(Field):
    """A value read from registers."""

    address: int
    table: Table = Table.INPUT
    dtype: DType = DType.U16
    #: Number of registers; only needed for strings.
    length: int = 0
    scale: float = 1
    #: Enum codes and the state each stands for.
    states: Mapping[int, str] | None = None
    #: Values meaning "not available"; None takes the type's default.
    unavailable: frozenset[int] | None = None
    #: A zero means "not there" (what a WiNet-S answers for a missing part).
    zero_is_none: bool = False
    #: Identity data, read once when the device is set up.
    once: bool = False
    #: Always read on its own (some devices only answer it whole when a read starts there).
    isolate: bool = False

    @property
    def width(self) -> int:
        """Return the number of registers the value occupies."""
        return self.length if self.dtype is DType.STRING else WIDTH[self.dtype]

    @property
    def end(self) -> int:
        """Return the register number after the last one of the value."""
        return self.address + self.width

    @property
    def options(self) -> tuple[str, ...] | None:
        """Return the possible states of an enum value."""
        if self.states is None:
            return None
        return (*dict.fromkeys(self.states.values()), OTHER)


@dataclass(frozen=True, kw_only=True, slots=True)
class Calc(Field):
    """A value computed from other values after every poll."""

    func: Callable[[Mapping[str, Any]], Any]
    states: tuple[str, ...] | None = None

    @property
    def options(self) -> tuple[str, ...] | None:
        """Return the possible states of an enum value."""
        return self.states


def to_raw(dtype: DType, words: Sequence[int]) -> int:
    """Combine register words into an integer (32-bit values low word first)."""
    if dtype is DType.U16:
        return words[0]
    if dtype is DType.S16:
        return words[0] - 0x10000 if words[0] & 0x8000 else words[0]
    value = words[0] | (words[1] << 16)
    if dtype is DType.S32 and value & 0x80000000:
        value -= 0x100000000
    return value


def decode_string(words: Sequence[int]) -> str | None:
    """Decode ASCII text, two characters per register; empty text is None."""
    data = b"".join(word.to_bytes(2, "big") for word in words)
    text = data.split(b"\x00", 1)[0].decode("ascii", errors="ignore")
    text = "".join(char for char in text if char.isprintable()).strip()
    return text or None


@cache
def _digits(scale: float) -> int:
    exponent = Decimal(str(scale)).normalize().as_tuple().exponent
    return max(0, -int(exponent))


def scale_value(raw: int, scale: float) -> int | float:
    """Apply a scale factor without floating point noise (0.1 * 2345 = 234.5)."""
    if scale == 1:
        return raw
    value = raw * scale
    digits = _digits(scale)
    if digits == 0:
        return round(value)
    return round(value, digits)


def decode(reg: Reg, words: Sequence[int]) -> Any:
    """Turn the words of one register value into what Home Assistant shows."""
    if reg.dtype is DType.STRING:
        return decode_string(words)
    raw = to_raw(reg.dtype, words)
    unavailable = UNAVAILABLE[reg.dtype] if reg.unavailable is None else reg.unavailable
    if raw in unavailable:
        return None
    if raw == 0 and reg.zero_is_none:
        return None
    if reg.states is not None:
        return reg.states.get(raw, OTHER)
    return scale_value(raw, reg.scale)


# Small helpers for the calculation rows.


def positive_part(value: float | None) -> float | None:
    """Return the value if it is above zero, otherwise 0 (None stays None)."""
    if value is None:
        return None
    return value if value > 0 else 0


def negative_part(value: float | None) -> float | None:
    """Return minus the value if it is below zero, otherwise 0 (None stays None)."""
    if value is None:
        return None
    return -value if value < 0 else 0


def product(first: float | None, second: float | None, digits: int = 0) -> float | None:
    """Multiply two values (for example voltage x current), None if one is missing."""
    if first is None or second is None:
        return None
    value = round(first * second, digits)
    return int(value) if digits == 0 else value


def negate(value: float | None) -> float | None:
    """Return minus the value (None stays None, and zero stays a plain zero)."""
    return None if value is None else 0 - value
