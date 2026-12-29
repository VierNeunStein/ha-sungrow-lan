"""The estimated reading of the electricity meter."""

from __future__ import annotations

import unittest

from custom_components.sungrow_lan.meter import METER_READINGS, estimate
from custom_components.sungrow_lan.profiles import PROFILES

ENTERED = {"reading": 20000.0, "counter": 3456.7, "entered_at": "2026-12-29T10:00:00+00:00"}


class EstimateTest(unittest.TestCase):
    def test_counts_on(self) -> None:
        self.assertEqual(estimate(ENTERED, 3456.7), 20000.0)
        self.assertEqual(estimate(ENTERED, 3460.0), 20003.3)

    def test_unknown_counter(self) -> None:
        self.assertIsNone(estimate(ENTERED, None))

    def test_counter_started_over(self) -> None:
        self.assertIsNone(estimate(ENTERED, 12.0))

    def test_counters_exist(self) -> None:
        for meter in METER_READINGS:
            for kind in ("hybrid", "string", "home_manager"):
                self.assertIn(meter.counter_key, {field.key for field in PROFILES[kind].fields})


if __name__ == "__main__":
    unittest.main()
