"""Sungrow iHomeManager (energy manager with its own grid meter).

Modbus TCP, unit 247. The Modbus server must be switched on first, which needs
installer access. Port 502 is often encrypted, as the iHomeManager uses it for
its link to the inverter; the plain ports are usually 503 and 504. Each port
takes one connection, and the protocol asks for one second between requests.
When an iHomeManager owns the grid meter, the inverter no longer knows the
grid power, import, export or house load: this is where they come from.

Register numbers as in Sungrow's iHomeManager protocol, cross-checked against
the projects named in the README. The sign of the grid power is not
documented; it is read as positive while importing, as evcc does.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from ..models import HOME_MANAGER, Identity
from ..registers import BATTERY, CHARGER, THREE_PHASE, Counter, DType, Reg, negative_part, positive_part
from .common import (
    FORCED_COMMANDS,
    HOLDING,
    ON_OFF,
    Profile,
    energy,
    enum,
    frequency,
    percent,
    power,
    power_calc,
    present,
    text,
    voltage,
)

EMS_MODES: Final[Mapping[int, str]] = {
    0: "ai",
    1: "self_consumption",
    2: "time_plan",
    4: "vpp",
    5: "forced",
}

FEED_IN_LIMITATION: Final[Mapping[int, str]] = {0xAA: "on", 0x55: "off", 1: "on", 0: "off"}

CHARGER_STATES: Final[Mapping[int, str]] = {1: "idle", 2: "standby", 3: "charging", 6: "completed"}

#: 0xA0 and 0xA1 are the protocol's codes. With a wallbox, firmware SV930
#: reports the modes of the iSolarCloud app instead.
CHARGER_MODES: Final[Mapping[int, str]] = {
    0xA0: "fast",
    0xA1: "eco",
    0xA4: "fast_charging",
    0xA5: "eco_fast",
    0xA6: "eco_economic",
    0xA7: "time_plan",
}

#: Wallbox states that only a wallbox that is there reports.
CHARGER_PRESENT_STATES: Final = frozenset({"standby", "charging", "completed"})
#: The app's wallbox modes; the protocol's own codes are also there without one.
APP_CHARGER_MODES: Final = frozenset({"fast_charging", "eco_fast", "eco_economic", "time_plan"})

_BATTERY = frozenset({BATTERY})
_CHARGER = frozenset({CHARGER})
_THREE_PHASE = frozenset({THREE_PHASE})

FIELDS = (
    # Identity, read once at setup. There is no serial number.
    Reg(key="device_type_code", address=8000, once=True, entity=False, unavailable=frozenset()),
    text("software_version", 8318, 15, once=True, entity=False),
    Reg(key="output_type", address=8554, once=True, entity=False),
    # Devices.
    Reg(key="connected_devices", address=8005, state_class="measurement", diagnostic=True),
    Reg(key="devices_in_fault", address=8006, state_class="measurement", diagnostic=True),
    power("rated_power", 8145, dtype=DType.U32, scale=100, state_class=None, diagnostic=True),
    # Power flows (0.01 kW steps).
    power("inverter_power", 8155, scale=10),
    power("grid_power", 8157, scale=10),
    power_calc("grid_import_power", lambda values: positive_part(values.get("grid_power"))),
    power_calc("grid_export_power", lambda values: negative_part(values.get("grid_power"))),
    power("load_power", 8159, scale=10),
    power("battery_power", 8161, scale=10, requires=_BATTERY),
    power_calc("battery_charge_power", lambda values: negative_part(values.get("battery_power")), requires=_BATTERY),
    power_calc("battery_discharge_power", lambda values: positive_part(values.get("battery_power")), requires=_BATTERY),
    percent("battery_level", 8163, device_class="battery", requires=_BATTERY),
    Reg(
        key="battery_capacity",
        address=8147,
        dtype=DType.U32,
        scale=0.1,
        unit="kWh",
        device_class="energy_storage",
        precision=1,
        zero_is_none=True,
        diagnostic=True,
        requires=_BATTERY,
    ),
    # Grid meter.
    energy("total_grid_import_energy", 8176, Counter.LIFETIME),
    energy("total_grid_export_energy", 8178, Counter.LIFETIME),
    voltage("phase_a_voltage", 4358),
    voltage("phase_b_voltage", 4360, requires=_THREE_PHASE),
    voltage("phase_c_voltage", 4362, requires=_THREE_PHASE),
    frequency("grid_frequency", 8558, scale=0.1),
    power("grid_phase_a_power", 8559, diagnostic=True, enabled=False),
    power("grid_phase_b_power", 8561, diagnostic=True, enabled=False, requires=_THREE_PHASE),
    power("grid_phase_c_power", 8563, diagnostic=True, enabled=False, requires=_THREE_PHASE),
    # Wallbox managed by the iHomeManager.
    enum("charger_status", 8552, CHARGER_STATES, zero_is_none=True, requires=_CHARGER),
    power("charger_power", 8594, requires=_CHARGER),
    # EMS settings (holding registers, read only).
    enum("ems_mode", 8024, EMS_MODES, table=HOLDING),
    enum("battery_forced_command", 8025, FORCED_COMMANDS, table=HOLDING, requires=_BATTERY),
    power("battery_forced_power", 8026, dtype=DType.U32, scale=100, table=HOLDING, state_class=None, requires=_BATTERY),
    enum("feed_in_limitation", 8028, FEED_IN_LIMITATION, table=HOLDING, diagnostic=True),
    power("feed_in_limit", 8029, dtype=DType.U32, scale=100, table=HOLDING, state_class=None, diagnostic=True),
    percent("feed_in_limitation_ratio", 8031, dtype=DType.S16, table=HOLDING, state_class=None, diagnostic=True),
    enum("charger_mode", 8048, CHARGER_MODES, table=HOLDING, requires=_CHARGER),
    enum("charger_enabled", 8049, ON_OFF, table=HOLDING, diagnostic=True, requires=_CHARGER),
    enum("grid_draw_permitted", 8050, ON_OFF, table=HOLDING, diagnostic=True),
)


def has_charger(values: Mapping[str, Any]) -> bool:
    """Return True if the values show a wallbox that the iHomeManager manages.

    Without one, the iHomeManager still answers the wallbox registers (status
    "idle", mode "fast", control "off"), so they prove nothing by themselves.
    A wallbox shows itself once a car is plugged in, by its power, by the
    control being on or by one of the app's modes. One that only shows itself
    later is added then: the entry reloads when a new part turns up.
    """
    return (
        values.get("charger_status") in CHARGER_PRESENT_STATES
        or bool(values.get("charger_power"))
        or values.get("charger_enabled") == "on"
        or values.get("charger_mode") in APP_CHARGER_MODES
    )


def probe(values: Mapping[str, Any], identity: Identity) -> frozenset[str]:
    """Return what the iHomeManager manages, judged by what it answers."""
    found: set[str] = set()
    if present(values, "battery_capacity"):
        found.add(BATTERY)
    if has_charger(values):
        found.add(CHARGER)
    if identity.phases == 3 or present(values, "phase_b_voltage", "phase_c_voltage"):
        found.add(THREE_PHASE)
    return frozenset(found)


PROFILE: Final = Profile(kind=HOME_MANAGER, fields=FIELDS, probe=probe, max_rate_kw=200.0)
