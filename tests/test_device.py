"""Identifying and polling simulated devices end to end."""

from __future__ import annotations

from datetime import date
import unittest

from custom_components.sungrow_lan.device import (
    STALE_POLLS,
    ZERO_HOLD_POLLS,
    DeviceNotFound,
    SungrowDevice,
    async_find_wallbox,
    async_identify,
)
from custom_components.sungrow_lan.modbus import ModbusConnectionError, ModbusExceptionResponse, ReadOnlyModbusClient
from custom_components.sungrow_lan.registers import BATTERY, CHARGER, METER, THREE_PHASE, mppt

from . import devices
from .devices import HOLDING
from .fake_server import FakeModbusServer

DAY = date(2026, 12, 6)


class DeviceTestCase(unittest.IsolatedAsyncioTestCase):
    units: dict[int, devices.Registers]

    async def asyncSetUp(self) -> None:
        self.server = await FakeModbusServer(self.units).start()
        self.client = ReadOnlyModbusClient("127.0.0.1", self.server.port, timeout=0.3, request_delay=0)
        self.clock = 0.0

    async def asyncTearDown(self) -> None:
        await self.client.close()
        await self.server.stop()

    async def poll(self, device: SungrowDevice) -> dict:
        self.clock += 15
        return await device.async_poll(self.clock, DAY)

    def assert_only_reads(self) -> None:
        self.assertTrue(self.server.requests)
        self.assertLessEqual(self.server.functions, {3, 4})


class HybridTest(DeviceTestCase):
    def setUp(self) -> None:
        self.units = {1: devices.hybrid()}

    async def test_identify(self) -> None:
        identity, values = await async_identify(self.client, "inverter", 1)
        self.assertEqual(identity.kind, "hybrid")
        self.assertEqual(identity.model, "SH10RT-20")
        self.assertEqual(identity.serial, devices.HYBRID_SERIAL)
        self.assertEqual(identity.firmware, "SAPPHIRE-H_03011.95.06")
        self.assertEqual(identity.phases, 3)
        self.assertEqual(identity.rated_power, 10000)
        self.assertEqual(values["dsp_firmware"], "SAPPHIRE-H_02011.95.03")

    async def test_poll(self) -> None:
        identity, values = await async_identify(self.client, "inverter", 1)
        device = SungrowDevice(self.client, identity, values)
        data = await self.poll(device)
        expected = {
            "running_state": "running",
            "pv_power": 6100,
            "mppt1_voltage": 620.3,
            "mppt1_power": 3226,
            "active_power": 3600,
            "grid_frequency": 49.98,
            "inverter_temperature": 41.2,
            "grid_power": -2150,
            "grid_import_power": 0,
            "grid_export_power": 2150,
            "load_power": 1450,
            "battery_power": -2500,
            "battery_charge_power": 2500,
            "battery_discharge_power": 0,
            "battery_level": 65.5,
            "battery_capacity": 16.0,
            "daily_pv_energy": 25.3,
            "total_pv_energy": 12345.6,
            "total_grid_import_energy": 3456.7,
            "total_grid_export_energy": 5678.9,
            "total_battery_charge_energy": 2500.0,
            "ems_mode": "self_consumption",
            "battery_forced_command": "stop",
            "max_soc": 100.0,
            "min_soc": 5.0,
            "battery_max_charge_power": 10600,
            "nominal_power": 10000,
        }
        for key, value in expected.items():
            self.assertEqual(data[key], value, key)
        self.assertEqual(device.probe(), {mppt(1), mppt(2), BATTERY, METER, THREE_PHASE})
        self.assert_only_reads()

    async def test_counter_glitch_is_held(self) -> None:
        identity, values = await async_identify(self.client, "inverter", 1)
        device = SungrowDevice(self.client, identity, values)
        await self.poll(device)
        self.units[1].u32(13003, 0)
        self.assertEqual((await self.poll(device))["total_pv_energy"], 12345.6)
        self.units[1].u32(13003, 123457)
        self.assertEqual((await self.poll(device))["total_pv_energy"], 12345.7)

    async def test_battery_direction_comes_from_the_power_flow_bits(self) -> None:
        identity, values = await async_identify(self.client, "inverter", 1)
        device = SungrowDevice(self.client, identity, values)
        await self.poll(device)
        keys = ("battery_power", "battery_charge_power", "battery_discharge_power")
        self.units[1].s32(5214, 2500)  # the same amount with the other sign, still charging
        data = await self.poll(device)
        self.assertEqual(tuple(data[key] for key in keys), (-2500, 2500, 0))
        self.units[1].u16(13001, 0x05)  # PV and discharging
        data = await self.poll(device)
        self.assertEqual(tuple(data[key] for key in keys), (2500, 0, 2500))
        self.units[1].u16(13001, 0x01)  # PV only, the battery rests
        self.assertEqual((await self.poll(device))["battery_power"], 0)

    async def test_refused_register_is_found_and_skipped(self) -> None:
        self.units[1].refuse(5214, 5215)  # some firmware does not have the signed battery power
        identity, values = await async_identify(self.client, "inverter", 1)
        device = SungrowDevice(self.client, identity, values)
        data = await self.poll(device)
        self.assertIn("battery_power_signed", device.refused)
        # 13022 and the power flow bits (charging) take over.
        self.assertEqual(data["battery_power"], -2500)
        requests = len(self.server.requests)
        await self.poll(device)
        asked = {address for _unit, _function, address, _count in self.server.requests[requests:]}
        self.assertNotIn(5213, asked)
        self.assertEqual(len(self.server.requests) - requests, len(device.blocks))

    async def test_busy_block_keeps_its_last_values(self) -> None:
        identity, values = await async_identify(self.client, "inverter", 1)
        device = SungrowDevice(self.client, identity, values)
        await self.poll(device)
        first_block = device.blocks[0]
        key = first_block.regs[0].key
        before = device.values[key]
        for _ in range(STALE_POLLS):
            self.server.busy = 1
            self.assertEqual((await self.poll(device))[key], before)
        self.server.busy = 1
        self.assertIsNone((await self.poll(device))[key])

    async def test_all_zero_answer_is_held(self) -> None:
        identity, values = await async_identify(self.client, "inverter", 1)
        device = SungrowDevice(self.client, identity, values)
        await self.poll(device)
        block = next(block for block in device.blocks if any(reg.key == "pv_power" for reg in block.regs))
        for address in range(block.start, block.end):
            self.units[1].u16(address, 0)
        for _ in range(ZERO_HOLD_POLLS):
            self.assertEqual((await self.poll(device))["pv_power"], 6100)
        self.assertEqual((await self.poll(device))["pv_power"], 0)

    async def test_device_that_only_answers_errors_is_gone_after_a_while(self) -> None:
        identity, values = await async_identify(self.client, "inverter", 1)
        device = SungrowDevice(self.client, identity, values)
        await self.poll(device)
        self.server.busy = 1000
        for _ in range(STALE_POLLS):
            self.assertEqual((await self.poll(device))["pv_power"], 6100)
        with self.assertRaises(ModbusExceptionResponse):
            await self.poll(device)
        self.server.busy = 0
        self.assertEqual((await self.poll(device))["pv_power"], 6100)

    async def test_nothing_answers(self) -> None:
        identity, values = await async_identify(self.client, "inverter", 1)
        device = SungrowDevice(self.client, identity, values)
        await self.server.stop()
        await self.client.close()
        with self.assertRaises(ModbusConnectionError):
            await self.poll(device)


class HybridWithForeignMeterTest(DeviceTestCase):
    """The case where an iHomeManager owns the grid meter."""

    def setUp(self) -> None:
        self.units = {1: devices.hybrid(meter=False)}

    async def test_no_meter_entities(self) -> None:
        identity, values = await async_identify(self.client, "inverter", 1)
        device = SungrowDevice(self.client, identity, values)
        data = await self.poll(device)
        self.assertNotIn(METER, device.probe())
        self.assertIsNone(data["grid_power"])
        self.assertIsNone(data["load_power"])
        # The inverter still counts what the house used directly from the PV.
        self.assertEqual(data["daily_direct_consumption_energy"], 8.7)
        self.assertEqual(data["total_direct_consumption_energy"], 4567.8)
        self.assertEqual(data["battery_stored_energy"], 10.48)


class HybridWithoutBatteryTest(DeviceTestCase):
    def setUp(self) -> None:
        self.units = {1: devices.hybrid(battery=False)}

    async def test_no_battery(self) -> None:
        identity, values = await async_identify(self.client, "inverter", 1)
        device = SungrowDevice(self.client, identity, values)
        data = await self.poll(device)
        self.assertNotIn(BATTERY, device.probe())
        self.assertIsNone(data["battery_power"])


class StringInverterTest(DeviceTestCase):
    def setUp(self) -> None:
        self.units = {1: devices.string_inverter()}

    async def test_identify_and_poll(self) -> None:
        identity, values = await async_identify(self.client, "inverter", 1)
        self.assertEqual((identity.kind, identity.model, identity.mppt), ("string", "SG10RT", 2))
        device = SungrowDevice(self.client, identity, values)
        data = await self.poll(device)
        self.assertEqual(data["total_pv_energy"], 9876.5)
        self.assertEqual(data["daily_pv_energy"], 32.1)
        self.assertEqual(data["grid_power"], -1200)
        self.assertEqual(data["load_power"], 3700)
        self.assertEqual(data["grid_frequency"], 50.0)
        self.assertEqual(data["running_state"], "running")
        self.assertEqual(data["power_limitation"], "off")
        self.assertEqual(data["total_direct_consumption_energy"], 5000)
        self.assertEqual(device.probe(), {mppt(1), mppt(2), METER, THREE_PHASE})
        self.assert_only_reads()

    async def test_coarse_counter_when_the_precise_one_is_missing(self) -> None:
        self.units[1].refuse(5144, 5145)
        identity, values = await async_identify(self.client, "inverter", 1)
        device = SungrowDevice(self.client, identity, values)
        self.assertEqual((await self.poll(device))["total_pv_energy"], 9876)


class WallboxTest(DeviceTestCase):
    def setUp(self) -> None:
        # Behind a WiNet-S at unit 4; units 2 and 3 are answered with an exception.
        self.units = {1: devices.hybrid(), 4: devices.wallbox()}

    async def test_find_and_poll(self) -> None:
        found = await async_find_wallbox(self.client)
        self.assertIsNotNone(found)
        identity, values = found
        self.assertEqual((identity.unit, identity.model, identity.phases), (4, "AC011E-01", 3))
        self.assertEqual(identity.serial, devices.WALLBOX_SERIAL)
        self.assertEqual(identity.firmware, "V1.0.2.5")
        device = SungrowDevice(self.client, identity, values)
        data = await self.poll(device)
        self.assertEqual(data["charging_status"], "charging")
        self.assertEqual(data["charging_power"], 11000)
        self.assertEqual(data["total_energy"], 1234567)
        self.assertEqual(data["session_energy"], 7854)
        self.assertEqual(data["phase_b_current"], 15.9)
        self.assertEqual(data["current_setting"], 16.0)
        self.assertEqual(data["session_start"], devices.local_epoch(2026, 12, 6, 7, 30))
        self.assertIsNone(data["session_end"])
        self.assertEqual(device.probe(), {THREE_PHASE})
        self.assert_only_reads()

    async def test_no_wallbox(self) -> None:
        del self.units[4]
        self.assertIsNone(await async_find_wallbox(self.client))

    async def test_zeros_are_not_a_wallbox(self) -> None:
        self.units[3] = devices.Registers()
        with self.assertRaises(DeviceNotFound):
            await async_identify(self.client, "wallbox", 3)


class HomeManagerTest(DeviceTestCase):
    def setUp(self) -> None:
        self.units = {247: devices.home_manager()}

    async def test_identify_and_poll(self) -> None:
        identity, values = await async_identify(self.client, "home_manager", 247)
        self.assertEqual((identity.kind, identity.model, identity.serial), ("home_manager", "iHomeManager", None))
        self.assertEqual(identity.firmware, "SV930.001.00.P020")
        device = SungrowDevice(self.client, identity, values)
        data = await self.poll(device)
        self.assertEqual(data["grid_power"], -1500)
        self.assertEqual(data["grid_export_power"], 1500)
        self.assertEqual(data["battery_power"], 810)
        self.assertEqual(data["battery_discharge_power"], 810)
        self.assertEqual(data["load_power"], 710)
        self.assertEqual(data["total_grid_import_energy"], 184.5)
        self.assertEqual(data["total_grid_export_energy"], 3453.6)
        self.assertEqual(data["ems_mode"], "self_consumption")
        self.assertEqual(data["charger_status"], "standby")
        self.assertEqual(data["charger_mode"], "eco")
        self.assertEqual(data["rated_power"], 10000)
        self.assertEqual(device.probe(), {BATTERY, CHARGER, THREE_PHASE})
        self.assert_only_reads()

    async def test_no_wallbox_until_it_shows_itself(self) -> None:
        # Without a wallbox the iHomeManager still answers: idle, control off, mode fast, 0 W.
        self.units[247].u16(8552, 1).u16(8049, 0x55, HOLDING).u16(8048, 0xA0, HOLDING)
        identity, values = await async_identify(self.client, "home_manager", 247)
        device = SungrowDevice(self.client, identity, values)
        data = await self.poll(device)
        self.assertEqual((data["charger_status"], data["charger_enabled"]), ("idle", "off"))
        self.assertEqual((data["charger_mode"], data["charger_power"]), ("fast", 0))
        self.assertEqual(device.probe(), {BATTERY, THREE_PHASE})
        self.units[247].u16(8552, 3)  # a car is plugged in and charging
        await self.poll(device)
        self.assertEqual(device.probe(), {BATTERY, CHARGER, THREE_PHASE})

    async def test_wallbox_shown_by_an_app_mode(self) -> None:
        self.units[247].u16(8552, 1).u16(8049, 0x55, HOLDING).u16(8048, 0xA5, HOLDING)
        identity, values = await async_identify(self.client, "home_manager", 247)
        device = SungrowDevice(self.client, identity, values)
        data = await self.poll(device)
        self.assertEqual(data["charger_mode"], "eco_fast")
        self.assertIn(CHARGER, device.probe())

    async def test_wrong_device(self) -> None:
        self.units[247].u16(8000, 0x1234)
        with self.assertRaises(DeviceNotFound):
            await async_identify(self.client, "home_manager", 247)


class NotSungrowTest(DeviceTestCase):
    def setUp(self) -> None:
        self.units = {1: devices.Registers()}

    async def test_zero_type_code(self) -> None:
        with self.assertRaises(DeviceNotFound):
            await async_identify(self.client, "inverter", 1)

    async def test_unknown_device_type(self) -> None:
        with self.assertRaises(ValueError):
            await async_identify(self.client, "toaster", 1)


class UnknownModelTest(DeviceTestCase):
    def setUp(self) -> None:
        regs = devices.hybrid()
        regs.u16(5000, 0x0E99)  # a hybrid code that is not in the table
        regs.u16(5015, 3000).u16(5016, 20)  # it answers for a third tracker
        regs.u16(13059, 50, HOLDING)
        self.units = {1: regs}

    async def test_found_by_reading(self) -> None:
        identity, values = await async_identify(self.client, "inverter", 1)
        self.assertEqual(identity.kind, "hybrid")
        self.assertIn("0x0E99", identity.model)
        device = SungrowDevice(self.client, identity, values)
        await self.poll(device)
        self.assertIn(mppt(3), device.probe())


if __name__ == "__main__":
    unittest.main()
