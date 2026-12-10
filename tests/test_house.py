"""The house's energy use, balanced from the iHomeManager's and the inverters' counters."""

from __future__ import annotations

import unittest

from custom_components.sungrow_lan.house import HOUSE_ENERGY, Inverter, house_energy

GRID = {"total_grid_import_energy": 1012.9, "total_grid_export_energy": 1242.2}
HYBRID = {"total_pv_energy": 17160.6, "total_battery_charge_energy": 4908.1, "total_battery_discharge_energy": 4739.6}


class HouseEnergyTest(unittest.TestCase):
    def test_balance(self) -> None:
        # The values of 2026-12-09, as the energy dashboard balances them.
        self.assertEqual(house_energy(GRID, [Inverter(HYBRID, battery=True)]), 16762.8)

    def test_two_inverters(self) -> None:
        string = {"total_pv_energy": 500.0}
        self.assertEqual(house_energy(GRID, [Inverter(HYBRID, battery=True), Inverter(string, battery=False)]), 17262.8)

    def test_inverter_without_battery(self) -> None:
        self.assertEqual(house_energy(GRID, [Inverter({"total_pv_energy": 3000.0}, battery=False)]), 2770.7)

    def test_missing_term_gives_no_value(self) -> None:
        self.assertIsNone(house_energy(GRID, []))
        self.assertIsNone(house_energy({"total_grid_import_energy": 1.0}, [Inverter(HYBRID, battery=True)]))
        no_pv = {key: value for key, value in HYBRID.items() if key != "total_pv_energy"}
        self.assertIsNone(house_energy(GRID, [Inverter(no_pv, battery=True)]))
        no_charge = {key: value for key, value in HYBRID.items() if key != "total_battery_charge_energy"}
        self.assertIsNone(house_energy(GRID, [Inverter(no_charge, battery=True)]))

    def test_field(self) -> None:
        self.assertEqual(
            (HOUSE_ENERGY.unit, HOUSE_ENERGY.device_class, HOUSE_ENERGY.state_class), ("kWh", "energy", "total")
        )


if __name__ == "__main__":
    unittest.main()
