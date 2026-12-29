"""An estimate of what the utility's electricity meter shows.

The user reads the meter once and enters the reading. From then on the
estimate grows with the device's own lifetime counter of the grid:

    estimate = entered reading + counter now - counter when it was entered

Nothing is added up along the way, so energy used while Home Assistant was off
is included as soon as the device answers again.

It stays an estimate: Sungrow's grid meter is another device than the
utility's, and both have their tolerances. It is for the user's information
only and must not be used for billing (in Germany see section 33 MessEG).

No Home Assistant imports, so it can be tested on its own.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

from .registers import Field

# Keys of an entered reading, as saved in the options of the config entry.
READING: Final = "reading"
COUNTER: Final = "counter"
ENTERED_AT: Final = "entered_at"


@dataclass(frozen=True, slots=True)
class MeterReading:
    """A meter register that can be estimated, and the device counter it follows."""

    #: The sensor. Its key is also the option the entered reading is saved in.
    field: Field
    counter_key: str


def _field(key: str) -> Field:
    # "total", not "total_increasing": a corrected reading may be a little lower,
    # and that is no meter that started over.
    return Field(key=key, unit="kWh", device_class="energy", state_class="total", precision=1)


METER_READINGS: Final = (
    MeterReading(_field("grid_import_meter_reading"), "total_grid_import_energy"),
    MeterReading(_field("grid_export_meter_reading"), "total_grid_export_energy"),
)


def estimate(entered: Mapping[str, Any], counter: float | None) -> float | None:
    """Return the estimated meter reading in kWh, or None if it is not known.

    A counter below its value at the time of the entry has started over (a
    replaced device). What was counted before is lost then, so there is no
    estimate until the user enters a new reading.
    """
    if counter is None or counter < entered[COUNTER]:
        return None
    return round(entered[READING] + counter - entered[COUNTER], 3)
