"""Hybrid inverters (SH...RS, SH...RT, SH...T, SH...K, MG...RL) with or without battery.

Register numbers as in Sungrow's "Communication Protocol of Residential Hybrid
Inverter", cross-checked against the projects named in the README. Holding
registers (the EMS settings) are only ever read.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from ..models import FAMILY_K, FAMILY_MG, FAMILY_RS, FAMILY_RT, FAMILY_T, HYBRID, Identity
from ..registers import (
    BATTERY,
    METER,
    THREE_PHASE,
    Calc,
    Counter,
    DType,
    Field,
    Reg,
    mppt,
    negate,
    negative_part,
    positive_part,
    product,
)
from .common import (
    FORCED_COMMANDS,
    HOLDING,
    ON_OFF,
    RUNNING_STATES,
    Profile,
    current,
    energy,
    enum,
    frequency,
    percent,
    power,
    power_calc,
    present,
    temperature,
    text,
    voltage,
)

EMS_MODES: Final[Mapping[int, str]] = {
    0: "self_consumption",
    2: "forced",
    3: "external_ems",
    4: "vpp",
    8: "microgrid",
}

#: Bits of the power flow status (input 13001).
FLOW_CHARGING: Final = 0x02
FLOW_DISCHARGING: Final = 0x04

#: Families documented without a third or a fourth MPP tracker.
NO_MPPT3: Final = frozenset({FAMILY_RS, FAMILY_RT, FAMILY_K})
NO_MPPT4: Final = frozenset({FAMILY_MG, FAMILY_RT, FAMILY_T, FAMILY_K})

_BATTERY = frozenset({BATTERY})
_METER = frozenset({METER})
_THREE_PHASE = frozenset({THREE_PHASE})


def battery_power(values: Mapping[str, Any]) -> int | None:
    """Return the battery power in W, positive while discharging.

    The amount comes from 5214, or from 13022 on firmware without 5214 (13022
    has no direction; some firmware writes it as a negative number, so only
    its magnitude counts). The direction comes from the power flow bits: the
    sign of 5214 is not documented, so it is used only when the bits are
    missing.
    """
    signed = values.get("battery_power_signed")
    amount = signed if signed is not None else values.get("battery_power_magnitude")
    flow = values.get("power_flow_status")
    if amount is None:
        return None
    if flow is None:
        return signed
    amount = abs(amount)
    if flow & FLOW_CHARGING:
        return -amount
    if flow & FLOW_DISCHARGING:
        return amount
    return 0


def stored_energy(values: Mapping[str, Any]) -> float | None:
    """Return the energy in the battery in kWh: its level times its capacity."""
    level = values.get("battery_level")
    capacity = values.get("battery_capacity")
    if level is None or capacity is None:
        return None
    return round(level * capacity / 100, 2)


def _mppt_rows(number: int, voltage_address: int) -> list[Field]:
    required = frozenset({mppt(number)})
    return [
        voltage(f"mppt{number}_voltage", voltage_address, requires=required),
        current(f"mppt{number}_current", voltage_address + 1, requires=required),
        power_calc(
            f"mppt{number}_power",
            lambda values, n=number: product(values.get(f"mppt{n}_voltage"), values.get(f"mppt{n}_current")),
            requires=required,
        ),
    ]


FIELDS = (
    # Identity, read once at setup.
    text("serial", 4990, 10, once=True, entity=False),
    text("arm_firmware", 4954, 15, once=True, entity=False),
    text("dsp_firmware", 4969, 15, once=True, diagnostic=True, enabled=False),
    Reg(key="device_type_code", address=5000, once=True, entity=False, unavailable=frozenset()),
    power("nominal_power", 5001, dtype=DType.U16, scale=100, once=True, diagnostic=True, state_class=None),
    Reg(key="output_type", address=5002, once=True, entity=False),
    # State and PV.
    enum("running_state", 13000, RUNNING_STATES),
    Reg(key="power_flow_status", address=13001, entity=False),
    power("pv_power", 5017, dtype=DType.U32),
    *_mppt_rows(1, 5011),
    *_mppt_rows(2, 5013),
    *_mppt_rows(3, 5015),
    *_mppt_rows(4, 5115),
    # AC side.
    power("active_power", 13034),
    power(
        "reactive_power",
        5033,
        unit="var",
        device_class="reactive_power",
        diagnostic=True,
        enabled=False,
    ),
    Reg(
        key="power_factor",
        address=5035,
        dtype=DType.S16,
        scale=0.001,
        device_class="power_factor",
        state_class="measurement",
        precision=3,
        diagnostic=True,
        enabled=False,
    ),
    voltage("phase_a_voltage", 5019),
    voltage("phase_b_voltage", 5020, requires=_THREE_PHASE),
    voltage("phase_c_voltage", 5021, requires=_THREE_PHASE),
    current("phase_a_current", 13031, dtype=DType.S16),
    current("phase_b_current", 13032, dtype=DType.S16, requires=_THREE_PHASE),
    current("phase_c_current", 13033, dtype=DType.S16, requires=_THREE_PHASE),
    frequency("grid_frequency", 5242),
    temperature("inverter_temperature", 5008),
    # Grid and house, only with the inverter's own energy meter. 13010 is
    # positive while exporting; it reads "not available" when the meter is not
    # connected to the inverter (for example when an iHomeManager owns it).
    Reg(key="export_power_raw", address=13010, dtype=DType.S32, entity=False),
    power_calc("grid_power", lambda values: negate(values.get("export_power_raw")), requires=_METER),
    power_calc("grid_import_power", lambda values: positive_part(values.get("grid_power")), requires=_METER),
    power_calc("grid_export_power", lambda values: negative_part(values.get("grid_power")), requires=_METER),
    power("load_power", 13008, requires=_METER),
    # Battery.
    voltage("battery_voltage", 13020, requires=_BATTERY),
    current("battery_current", 5631, dtype=DType.S16, requires=_BATTERY, diagnostic=True, enabled=False),
    Reg(key="battery_power_signed", address=5214, dtype=DType.S32, entity=False),
    Reg(
        key="battery_power_magnitude",
        address=13022,
        dtype=DType.S16,
        entity=False,
        unavailable=frozenset({-1, 0x7FFF, -0x8000}),
    ),
    power_calc("battery_power", battery_power, requires=_BATTERY),
    power_calc("battery_charge_power", lambda values: negative_part(values.get("battery_power")), requires=_BATTERY),
    power_calc("battery_discharge_power", lambda values: positive_part(values.get("battery_power")), requires=_BATTERY),
    percent("battery_level", 13023, device_class="battery", requires=_BATTERY),
    percent("battery_state_of_health", 13024, requires=_BATTERY),
    temperature("battery_temperature", 13025, requires=_BATTERY),
    Reg(
        key="battery_capacity",
        address=5639,
        scale=0.01,
        unit="kWh",
        device_class="energy_storage",
        precision=2,
        zero_is_none=True,
        diagnostic=True,
        requires=_BATTERY,
    ),
    Calc(
        key="battery_stored_energy",
        func=stored_energy,
        unit="kWh",
        device_class="energy_storage",
        state_class="measurement",
        precision=2,
        requires=_BATTERY,
    ),
    current("bms_max_charge_current", 5635, scale=1, diagnostic=True, enabled=False, requires=_BATTERY),
    current("bms_max_discharge_current", 5636, scale=1, diagnostic=True, enabled=False, requires=_BATTERY),
    # Energy counters.
    energy("daily_pv_energy", 13002, Counter.RESETTING, dtype=DType.U16),
    energy("total_pv_energy", 13003, Counter.LIFETIME),
    # The inverter counts the PV energy used directly in the house also when the
    # meter is not its own (with an iHomeManager it still reports it).
    energy("daily_direct_consumption_energy", 13017, Counter.RESETTING, dtype=DType.U16),
    energy("total_direct_consumption_energy", 13018, Counter.LIFETIME),
    energy("daily_battery_discharge_energy", 13026, Counter.RESETTING, dtype=DType.U16, requires=_BATTERY),
    energy("total_battery_discharge_energy", 13027, Counter.LIFETIME, requires=_BATTERY),
    energy("daily_grid_import_energy", 13036, Counter.RESETTING, dtype=DType.U16, requires=_METER),
    energy("total_grid_import_energy", 13037, Counter.LIFETIME, requires=_METER),
    energy("daily_battery_charge_energy", 13040, Counter.RESETTING, dtype=DType.U16, requires=_BATTERY),
    energy("total_battery_charge_energy", 13041, Counter.LIFETIME, requires=_BATTERY),
    energy("daily_grid_export_energy", 13045, Counter.RESETTING, dtype=DType.U16, requires=_METER),
    energy("total_grid_export_energy", 13046, Counter.LIFETIME, requires=_METER),
    percent("self_consumption_today", 13029, requires=_METER),
    # EMS settings (holding registers, read only).
    enum("ems_mode", 13050, EMS_MODES, table=HOLDING),
    enum("battery_forced_command", 13051, FORCED_COMMANDS, table=HOLDING, requires=_BATTERY),
    power("battery_forced_power", 13052, dtype=DType.U16, table=HOLDING, state_class=None, requires=_BATTERY),
    percent("max_soc", 13058, table=HOLDING, state_class=None, requires=_BATTERY),
    percent("min_soc", 13059, table=HOLDING, state_class=None, requires=_BATTERY),
    power("export_power_limit", 13074, dtype=DType.U16, table=HOLDING, state_class=None, diagnostic=True),
    enum("backup_mode", 13075, ON_OFF, table=HOLDING, diagnostic=True),
    enum("export_power_limitation", 13087, ON_OFF, table=HOLDING, diagnostic=True),
    percent(
        "reserved_soc_for_backup", 13100, scale=1, table=HOLDING, state_class=None, diagnostic=True, requires=_BATTERY
    ),
    power(
        "battery_max_charge_power",
        33047,
        dtype=DType.U16,
        scale=10,
        table=HOLDING,
        state_class=None,
        diagnostic=True,
        requires=_BATTERY,
    ),
    power(
        "battery_max_discharge_power",
        33048,
        dtype=DType.U16,
        scale=10,
        table=HOLDING,
        state_class=None,
        diagnostic=True,
        requires=_BATTERY,
    ),
)


def probe(values: Mapping[str, Any], identity: Identity) -> frozenset[str]:
    """Return what the inverter has, judged by what it answers."""
    found = {mppt(1), mppt(2)}
    # Zero only counts as "missing" when all of a part's values are zero: a flat
    # battery still has its voltage.
    if present(values, "battery_voltage", "battery_capacity"):
        found.add(BATTERY)
    if identity.family not in NO_MPPT3 and present(values, "mppt3_voltage", "mppt3_current"):
        found.add(mppt(3))
    if identity.family not in NO_MPPT4 and present(values, "mppt4_voltage", "mppt4_current"):
        found.add(mppt(4))
    if identity.phases == 3:
        found.add(THREE_PHASE)
    if values.get("export_power_raw") is not None and present(
        values, "export_power_raw", "total_grid_import_energy", "total_grid_export_energy"
    ):
        found.add(METER)
    return frozenset(found)


PROFILE: Final = Profile(kind=HYBRID, fields=FIELDS, probe=probe, max_rate_kw=100.0)
