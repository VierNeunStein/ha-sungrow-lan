"""Sungrow AC wallboxes (AC011E-01, AC22E-01, AC007-00).

Reached through the inverter's WiNet-S dongle (unit 3, sometimes 2 or 4) or at
the wallbox's own address (Modbus inside TLS on port 516, unit 248). Only
read: the charging current, start and stop stay with whoever controls the
wallbox (the inverter, an iHomeManager or the app).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from ..models import WALLBOX, Identity
from ..registers import THREE_PHASE, Counter, DType, Reg
from .common import HOLDING, Profile, current, energy, enum, power, text, voltage

CHARGING_STATES: Final[Mapping[int, str]] = {
    1: "idle",
    2: "standby",
    3: "charging",
    4: "suspended_by_charger",
    5: "suspended_by_vehicle",
    6: "completed",
    7: "reserved",
    8: "disabled",
    9: "fault",
}

PHASE_MODES: Final[Mapping[int, str]] = {0: "three_phase", 1: "single_phase"}

_THREE_PHASE = frozenset({THREE_PHASE})

FIELDS = (
    # Identity, read once at setup. The version must be read starting at 21226.
    text("serial", 21201, 6, once=True, entity=False),
    text("model_name", 21216, 5, once=True, entity=False),
    Reg(key="device_type_code", address=21224, once=True, entity=False, unavailable=frozenset()),
    Reg(key="phase_count", address=21225, once=True, entity=False),
    text("firmware", 21226, 10, once=True, entity=False, isolate=True),
    # Ratings and settings.
    current("rated_current", 21263, diagnostic=True, state_class=None),
    enum("phase_mode", 21270, PHASE_MODES, diagnostic=True),
    power("min_charging_power", 21272, dtype=DType.U16, state_class=None, diagnostic=True, enabled=False),
    power("max_charging_power", 21273, dtype=DType.U16, state_class=None, diagnostic=True),
    current("current_setting", 21203, table=HOLDING, state_class=None, diagnostic=True),
    # Charging.
    enum("charging_status", 21317, CHARGING_STATES),
    power("charging_power", 21308, dtype=DType.U32),
    energy(
        "total_energy",
        21300,
        Counter.LIFETIME,
        scale=1,
        unit="Wh",
        suggested_unit="kWh",
        precision=2,
    ),
    energy(
        "session_energy",
        21310,
        Counter.RESETTING,
        scale=1,
        unit="Wh",
        suggested_unit="kWh",
        precision=2,
    ),
    voltage("phase_a_voltage", 21302),
    current("phase_a_current", 21303),
    voltage("phase_b_voltage", 21304, requires=_THREE_PHASE),
    current("phase_b_current", 21305, requires=_THREE_PHASE),
    voltage("phase_c_voltage", 21306, requires=_THREE_PHASE),
    current("phase_c_current", 21307, requires=_THREE_PHASE),
    current("available_current", 21322, diagnostic=True),
    voltage("control_pilot_voltage", 21312, scale=0.01, precision=2, diagnostic=True, enabled=False),
    Reg(
        key="session_start",
        address=21318,
        dtype=DType.U32,
        device_class="timestamp",
        local_timestamp=True,
        zero_is_none=True,
    ),
    Reg(
        key="session_end",
        address=21320,
        dtype=DType.U32,
        device_class="timestamp",
        local_timestamp=True,
        zero_is_none=True,
    ),
)


def probe(values: Mapping[str, Any], identity: Identity) -> frozenset[str]:
    """Return what the wallbox has."""
    return frozenset({THREE_PHASE}) if identity.phases == 3 else frozenset()


PROFILE: Final = Profile(kind=WALLBOX, fields=FIELDS, probe=probe, max_rate_kw=50.0)
