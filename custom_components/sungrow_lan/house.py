"""The house's energy use, from the meters of the iHomeManager and the inverters.

An iHomeManager meters the grid but counts no energy for the house. The
inverters behind it count PV and battery energy, but no longer know the grid.
Together they balance, the way the energy dashboard balances them:

    house = PV + grid import + battery discharge - battery charge - grid export

Every term is a lifetime counter, so the result is one too. It is not the
house's use since it was built: the counters started at different times. Only
how much it grows counts, which is the energy the house used in that time.

No Home Assistant imports, so it can be tested on its own.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any, Final

from .registers import Field

HOUSE_ENERGY: Final = Field(
    key="total_house_energy",
    unit="kWh",
    device_class="energy",
    # Not total_increasing: the terms tick at different moments, so the
    # balance can step back by a counter step. That is no reset.
    state_class="total",
    precision=1,
)


@dataclass(frozen=True, slots=True)
class Inverter:
    """The counters of one inverter behind the iHomeManager."""

    values: Mapping[str, Any]
    #: True if the inverter has a battery, so its battery counters must be there.
    battery: bool


def house_energy(home_manager: Mapping[str, Any], inverters: Iterable[Inverter]) -> float | None:
    """Return the balance in kWh, or None while a term is missing.

    A missing term never just drops out: that would look like a jump in the
    house's use. Without any inverter there is nothing to balance.
    """
    grid_import = home_manager.get("total_grid_import_energy")
    grid_export = home_manager.get("total_grid_export_energy")
    if grid_import is None or grid_export is None:
        return None
    total = grid_import - grid_export
    found = False
    for inverter in inverters:
        pv = inverter.values.get("total_pv_energy")
        if pv is None:
            return None
        total += pv
        if inverter.battery:
            charge = inverter.values.get("total_battery_charge_energy")
            discharge = inverter.values.get("total_battery_discharge_energy")
            if charge is None or discharge is None:
                return None
            total += discharge - charge
        found = True
    return round(total, 3) if found else None
