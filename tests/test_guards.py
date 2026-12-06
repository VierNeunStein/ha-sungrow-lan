"""Glitch protection for energy counters."""

from __future__ import annotations

from datetime import date
import unittest

from custom_components.sungrow_lan.guards import (
    JUMP_LIMIT,
    LIFETIME_RESET_LIMIT,
    RESET_LIMIT,
    CounterGuard,
    unit_factor,
)
from custom_components.sungrow_lan.registers import Counter

DAY = date(2026, 12, 6)
NEXT_DAY = date(2026, 12, 7)


def _lifetime() -> CounterGuard:
    return CounterGuard(Counter.LIFETIME, max_rate=100, ceiling=1_000_000)


def _daily() -> CounterGuard:
    return CounterGuard(Counter.RESETTING, max_rate=100, ceiling=2400)


class LifetimeTest(unittest.TestCase):
    def test_normal_increase(self) -> None:
        guard = _lifetime()
        self.assertEqual(guard.check(12345.6, 0, DAY), 12345.6)
        self.assertEqual(guard.check(12345.7, 15, DAY), 12345.7)

    def test_never_down_never_zero_never_absurd(self) -> None:
        guard = _lifetime()
        guard.check(12345.6, 0, DAY)
        self.assertEqual(guard.check(0, 15, DAY), 12345.6)
        self.assertEqual(guard.check(12000.0, 30, DAY), 12345.6)
        self.assertEqual(guard.check(429_494_295.3, 45, DAY), 12345.6)
        self.assertEqual(guard.check(None, 60, DAY), 12345.6)
        self.assertEqual(guard.rejected, 3)

    def test_jump_is_believed_only_when_repeated(self) -> None:
        guard = _lifetime()
        guard.check(12345.6, 0, DAY)
        jumped = 12345.6 + 6553.6  # a broken high word
        for _ in range(JUMP_LIMIT - 1):
            self.assertEqual(guard.check(jumped, 15, DAY), 12345.6)
        self.assertEqual(guard.check(jumped, 15, DAY), jumped)

    def test_long_pause_allows_a_big_increase(self) -> None:
        guard = _lifetime()
        guard.check(100.0, 0, DAY)
        # Ten hours later at up to 100 kW, 300 kWh more is plausible.
        self.assertEqual(guard.check(400.0, 36_000, DAY), 400.0)

    def test_replaced_device_is_believed_after_a_while(self) -> None:
        guard = _lifetime()
        guard.check(12345.6, 0, DAY)
        for second in range(LIFETIME_RESET_LIMIT - 1):
            self.assertEqual(guard.check(5.0, 15 * (second + 1), DAY), 12345.6)
        self.assertEqual(guard.check(5.0, 15 * LIFETIME_RESET_LIMIT, DAY), 5.0)

    def test_first_reading_zero_is_not_believed(self) -> None:
        guard = _lifetime()
        self.assertIsNone(guard.check(0, 0, DAY))
        self.assertEqual(guard.check(10.0, 15, DAY), 10.0)


class ResettingTest(unittest.TestCase):
    def test_midnight_reset(self) -> None:
        guard = _daily()
        guard.check(25.3, 0, DAY)
        self.assertEqual(guard.check(0.0, 15, NEXT_DAY), 0.0)

    def test_glitch_during_the_day_is_held(self) -> None:
        guard = _daily()
        guard.check(25.3, 0, DAY)
        self.assertEqual(guard.check(0.0, 15, DAY), 25.3)
        self.assertEqual(guard.check(25.4, 30, DAY), 25.4)

    def test_device_clock_ahead_of_home_assistant(self) -> None:
        guard = _daily()
        guard.check(25.3, 0, DAY)
        for _ in range(RESET_LIMIT - 1):
            self.assertEqual(guard.check(0.0, 15, DAY), 25.3)
        self.assertEqual(guard.check(0.0, 15, DAY), 0.0)


class SeedTest(unittest.TestCase):
    def test_seed_before_any_reading(self) -> None:
        guard = _lifetime()
        self.assertEqual(guard.seed(12345.6, DAY), 12345.6)
        self.assertEqual(guard.check(0, 0, DAY), 12345.6)

    def test_first_reading_is_judged_again(self) -> None:
        guard = _lifetime()
        guard.check(0.5, 0, DAY)  # a glitch read before the restored value was known
        self.assertEqual(guard.seed(12345.6, DAY), 12345.6)

    def test_plausible_first_reading_stays(self) -> None:
        guard = _lifetime()
        guard.check(12345.7, 0, DAY)
        self.assertEqual(guard.seed(12345.6, DAY), 12345.7)

    def test_daily_counter_from_yesterday(self) -> None:
        guard = _daily()
        guard.check(1.2, 0, NEXT_DAY)
        self.assertEqual(guard.seed(25.3, DAY), 1.2)

    def test_no_seed_after_several_readings(self) -> None:
        guard = _lifetime()
        guard.check(100.0, 0, DAY)
        guard.check(100.1, 15, DAY)
        self.assertEqual(guard.seed(50.0, DAY), 100.1)

    def test_invalid_seeds_are_ignored(self) -> None:
        guard = _lifetime()
        self.assertIsNone(guard.seed(0, DAY))
        self.assertIsNone(guard.seed(-1, DAY))
        self.assertIsNone(guard.seed(5_000_000, DAY))


class UnitTest(unittest.TestCase):
    def test_unit_factor(self) -> None:
        self.assertEqual(unit_factor("Wh"), 1000)
        self.assertEqual(unit_factor("kWh"), 1)
        self.assertEqual(unit_factor(None), 1)


if __name__ == "__main__":
    unittest.main()
