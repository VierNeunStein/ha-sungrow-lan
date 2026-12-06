"""Protection for energy counters.

Home Assistant's long-term statistics read a ``total_increasing`` sensor that
goes down as a meter that was reset, and count everything after it again. One
bad sample - a zero from a busy WiNet-S dongle, a broken high word that turns
5,000 kWh into 429 million - would then put the whole lifetime of the inverter
into one hour of the energy dashboard. The guard keeps such samples out:

* a lifetime counter never goes down and never reads zero; a lower value is
  only believed when it stays lower for a long time (a replaced device);
* a daily or per-session counter may go down when the day changed, or when the
  lower value stays for a few polls (the device's clock is a little off);
* a jump bigger than the device could have produced since the last good value
  is only believed when it is read several times in a row;
* values above a ceiling no installation can reach are dropped.

While a sample is kept out, the last good value stays. No Home Assistant
imports, so it can be tested on its own.
"""

from __future__ import annotations

from datetime import date
from typing import Final

from .registers import Counter

#: Implausible jumps read in a row before they are believed.
JUMP_LIMIT: Final = 3
#: Lower readings in a row before a daily counter's reset is believed on the same day.
RESET_LIMIT: Final = 3
#: Lower readings in a row before a lifetime counter starting over is believed.
LIFETIME_RESET_LIMIT: Final = 20
#: Lifetime energy no house reaches; above it a counter is broken, not big.
LIFETIME_CEILING_KWH: Final = 1_000_000.0

_UNIT_FACTOR: Final = {"Wh": 1000.0, "kWh": 1.0, "MWh": 0.001}


def unit_factor(unit: str | None) -> float:
    """Return how many of ``unit`` make one kWh."""
    return _UNIT_FACTOR.get(unit or "kWh", 1.0)


class CounterGuard:
    """Filter the readings of one energy counter."""

    def __init__(self, kind: Counter, *, max_rate: float, ceiling: float | None = None) -> None:
        """Create a guard.

        ``max_rate`` is the biggest believable increase per hour, in the
        counter's own unit; ``ceiling`` the biggest believable value.
        """
        self.kind = kind
        self.max_rate = max_rate
        self.ceiling = ceiling
        self.value: float | None = None
        self.rejected = 0
        self._time: float | None = None
        self._day: date | None = None
        self._jumps = 0
        self._drops = 0
        self._accepted = 0

    def seed(self, value: float | None, day: date | None) -> float | None:
        """Start from the value Home Assistant saved before a restart; return the value to show.

        The first reading after a restart usually comes before the saved value
        is known; it is then judged again with the saved value as its history.
        """
        if value is None or value < 0 or (self.kind is Counter.LIFETIME and value == 0):
            return self.value
        if self.ceiling is not None and value > self.ceiling:
            return self.value
        if self.value is not None and self._accepted != 1:
            return self.value
        first, first_time, first_day = self.value, self._time, self._day
        self.value, self._time, self._day = value, None, day
        self._accepted = 0
        if first is not None and first_time is not None and first_day is not None:
            self.check(first, first_time, first_day)
        return self.value

    def check(self, value: float | None, now: float, today: date) -> float | None:
        """Return the value to show for a new reading.

        ``now`` is a monotonic time in seconds, ``today`` the local date.
        """
        if value is None or value < 0 or (self.ceiling is not None and value > self.ceiling):
            return self._keep(value is not None)
        if self.kind is Counter.LIFETIME and value == 0:
            return self._keep(True)
        if self.value is None:
            return self._accept(value, now, today)
        if value < self.value:
            return self._lower(value, now, today)
        self._drops = 0
        if value - self.value > self._allowed_increase(now):
            self._jumps += 1
            if self._jumps < JUMP_LIMIT:
                return self._keep(True)
        return self._accept(value, now, today)

    def _lower(self, value: float, now: float, today: date) -> float | None:
        self._jumps = 0
        if self.kind is Counter.RESETTING and self._day is not None and today != self._day:
            return self._accept(value, now, today)
        self._drops += 1
        limit = LIFETIME_RESET_LIMIT if self.kind is Counter.LIFETIME else RESET_LIMIT
        if self._drops >= limit:
            return self._accept(value, now, today)
        return self._keep(True)

    def _allowed_increase(self, now: float) -> float:
        # One minute at full rate as a margin for timing and resolution. After a
        # restart the time of the saved value is unknown, so only the margin counts.
        margin = self.max_rate / 60
        if self._time is None:
            return margin
        return self.max_rate * max(0.0, now - self._time) / 3600 + margin

    def _accept(self, value: float, now: float, today: date) -> float:
        self._accepted += 1
        self.value = value
        self._time = now
        self._day = today
        self._jumps = 0
        self._drops = 0
        return value

    def _keep(self, rejected: bool) -> float | None:
        if rejected:
            self.rejected += 1
        return self.value
