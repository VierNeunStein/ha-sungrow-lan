"""String inverters without battery (SG...RS, SG...RT, SG...KTL, SG...CX/HX).

Register numbers as in Sungrow's "Communication Protocol of PV Grid-Connected
String Inverters", cross-checked against the projects named in the README.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from ..models import STRING, Identity
from ..registers import (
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
    HOLDING,
    ON_OFF,
    WORK_STATES,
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

#: Register of each MPP tracker's voltage (the current follows it).
MPPT_ADDRESSES: Final[Mapping[int, int]] = {
    1: 5011,
    2: 5013,
    3: 5015,
    4: 5115,
    5: 5117,
    6: 5119,
    7: 5121,
    8: 5123,
    9: 5130,
    10: 5132,
    11: 5134,
    12: 5136,
}

_METER = frozenset({METER})
_THREE_PHASE = frozenset({THREE_PHASE})


def total_pv_energy(values: Mapping[str, Any]) -> float | None:
    """Return the lifetime PV energy: 5144 (0.1 kWh steps) if there, else 5004 (1 kWh steps)."""
    precise = values.get("total_pv_energy_precise")
    if precise:
        return precise
    return values.get("total_pv_energy_coarse")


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
    enum("running_state", 5038, WORK_STATES),
    power("pv_power", 5017, dtype=DType.U32),
    *[row for number, address in MPPT_ADDRESSES.items() for row in _mppt_rows(number, address)],
    energy("daily_pv_energy", 5003, Counter.RESETTING, dtype=DType.U16),
    Reg(key="total_pv_energy_coarse", address=5004, dtype=DType.U32, entity=False),
    Reg(key="total_pv_energy_precise", address=5144, dtype=DType.U32, scale=0.1, entity=False),
    Calc(
        key="total_pv_energy",
        func=total_pv_energy,
        unit="kWh",
        device_class="energy",
        state_class="total_increasing",
        precision=1,
        counter=Counter.LIFETIME,
    ),
    Reg(
        key="total_running_time",
        address=5006,
        dtype=DType.U32,
        unit="h",
        device_class="duration",
        state_class="total_increasing",
        precision=0,
        diagnostic=True,
    ),
    # AC side.
    power("active_power", 5031, dtype=DType.U32),
    power(
        "apparent_power",
        5009,
        dtype=DType.U32,
        unit="VA",
        device_class="apparent_power",
        diagnostic=True,
        enabled=False,
    ),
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
    current("phase_a_current", 5022),
    current("phase_b_current", 5023, requires=_THREE_PHASE),
    current("phase_c_current", 5024, requires=_THREE_PHASE),
    frequency("grid_frequency", 5036, scale=0.1),
    temperature("inverter_temperature", 5008),
    # Grid and house, only with a Sungrow energy meter. 5083 is positive while exporting.
    Reg(key="meter_power_raw", address=5083, dtype=DType.S32, entity=False),
    power_calc("grid_power", lambda values: negate(values.get("meter_power_raw")), requires=_METER),
    power_calc("grid_import_power", lambda values: positive_part(values.get("grid_power")), requires=_METER),
    power_calc("grid_export_power", lambda values: negative_part(values.get("grid_power")), requires=_METER),
    power("load_power", 5091, requires=_METER),
    energy("daily_grid_export_energy", 5093, Counter.RESETTING, requires=_METER),
    energy("total_grid_export_energy", 5095, Counter.LIFETIME, requires=_METER),
    energy("daily_grid_import_energy", 5097, Counter.RESETTING, requires=_METER),
    energy("total_grid_import_energy", 5099, Counter.LIFETIME, requires=_METER),
    energy("daily_direct_consumption_energy", 5101, Counter.RESETTING, requires=_METER),
    energy("total_direct_consumption_energy", 5103, Counter.LIFETIME, scale=1, precision=0, requires=_METER),
    # Power limitation settings (holding registers, read only).
    enum("power_limitation", 5007, ON_OFF, table=HOLDING, diagnostic=True),
    percent("power_limitation_ratio", 5008, table=HOLDING, state_class=None, diagnostic=True),
)


def probe(values: Mapping[str, Any], identity: Identity) -> frozenset[str]:
    """Return what the inverter has, judged by its model and by what it answers."""
    found: set[str] = set()
    for number in MPPT_ADDRESSES:
        if identity.mppt is not None:
            # A tracker that is not there may read 0 instead of "not available",
            # so the model table decides where it knows the answer.
            if number <= identity.mppt:
                found.add(mppt(number))
        elif number <= 2 or present(values, f"mppt{number}_voltage", f"mppt{number}_current"):
            found.add(mppt(number))
    if identity.phases == 3:
        found.add(THREE_PHASE)
    if values.get("meter_power_raw") is not None and present(
        values, "meter_power_raw", "total_grid_import_energy", "total_grid_export_energy"
    ):
        found.add(METER)
    return frozenset(found)


PROFILE: Final = Profile(kind=STRING, fields=FIELDS, probe=probe, max_rate_kw=100.0)
