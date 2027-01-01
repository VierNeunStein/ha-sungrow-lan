"""The read-only Modbus client against a local fake server."""

from __future__ import annotations

import socket
import time
import unittest
from unittest.mock import patch

from custom_components.sungrow_lan.modbus import (
    READ_FUNCTIONS,
    ModbusConnectionError,
    ModbusExceptionResponse,
    ModbusTimeout,
    ReadOnlyModbusClient,
)

from .devices import HOLDING, Registers
from .fake_server import FakeModbusServer


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class ClientTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        regs = Registers().u16(13000, 0x1400).u16(13001, 7).u16(13050, 3, HOLDING).refuse(6100, 6100)
        self.server = await FakeModbusServer({1: regs}).start()
        self.client = ReadOnlyModbusClient(
            "127.0.0.1", self.server.port, timeout=0.5, request_delay=0, reconnect_delay=0
        )

    async def asyncTearDown(self) -> None:
        await self.client.close()
        await self.server.stop()

    async def test_reads_input_and_holding_registers(self) -> None:
        self.assertEqual(await self.client.read_registers(1, 4, 12999, 2), [0x1400, 7])
        self.assertEqual(await self.client.read_registers(1, 3, 13049, 1), [3])
        self.assertEqual(self.server.requests, [(1, 4, 12999, 2), (1, 3, 13049, 1)])

    async def test_only_read_function_codes_exist(self) -> None:
        self.assertEqual(READ_FUNCTIONS, {3, 4})
        for function in (1, 2, 5, 6, 15, 16, 22, 23, 43):
            with self.assertRaises(ValueError):
                await self.client.read_registers(1, function, 0, 1)
        self.assertEqual(self.server.requests, [])

    async def test_rejects_invalid_requests(self) -> None:
        for unit, address, count in ((1, 0, 0), (1, 0, 126), (256, 0, 1), (1, 65535, 2), (1, -1, 1)):
            with self.assertRaises(ValueError):
                await self.client.read_registers(unit, 4, address, count)
        self.assertEqual(self.server.requests, [])

    async def test_exception_answers(self) -> None:
        with self.assertRaises(ModbusExceptionResponse) as refused:
            await self.client.read_registers(1, 4, 6099, 1)
        self.assertEqual(refused.exception.code, 2)
        self.assertTrue(refused.exception.is_refusal)
        self.server.busy = 1
        with self.assertRaises(ModbusExceptionResponse) as busy:
            await self.client.read_registers(1, 4, 12999, 1)
        self.assertFalse(busy.exception.is_refusal)
        # The connection stays usable after exception answers.
        self.assertEqual(await self.client.read_registers(1, 4, 12999, 1), [0x1400])
        self.assertEqual(self.server.connections, 1)

    async def test_unknown_unit_behind_a_gateway(self) -> None:
        with self.assertRaises(ModbusExceptionResponse) as err:
            await self.client.read_registers(9, 4, 0, 1)
        self.assertEqual(err.exception.code, 11)
        self.assertFalse(err.exception.is_refusal)

    async def test_timeout_and_clean_reconnect(self) -> None:
        self.server.silent_units.add(1)
        with self.assertRaises(ModbusTimeout):
            await self.client.read_registers(1, 4, 12999, 1)
        self.assertTrue(self.client.connected)  # one silent answer keeps the connection
        with self.assertRaises(ModbusTimeout):
            await self.client.read_registers(1, 4, 12999, 1)
        self.assertFalse(self.client.connected)  # two in a row start over
        self.server.silent_units.clear()
        self.assertEqual(await self.client.read_registers(1, 4, 12999, 1), [0x1400])
        self.assertEqual(self.client.connects, 2)

    async def test_an_answer_that_stops_halfway_ends_the_connection(self) -> None:
        for size in (7, 9):  # after the header, and within the data
            with self.subTest(size=size):
                self.server.split_after = size
                with self.assertRaises(ModbusTimeout):
                    await self.client.read_registers(1, 4, 12999, 1)
                self.assertFalse(self.client.connected)
                self.assertEqual(await self.client.read_registers(1, 4, 12999, 1), [0x1400])

    async def test_late_answers_are_dropped(self) -> None:
        await self.client.read_registers(1, 4, 12999, 1)
        self.server.late_answers = 2
        self.assertEqual(await self.client.read_registers(1, 4, 13000, 1), [7])

    async def test_padded_answers_are_accepted(self) -> None:
        self.server.pad_registers = 5
        self.assertEqual(await self.client.read_registers(1, 4, 12999, 2), [0x1400, 7])
        self.server.pad_registers = 0
        self.server.pad_bytes = 3
        self.assertEqual(await self.client.read_registers(1, 4, 12999, 2), [0x1400, 7])

    async def test_one_connection_for_many_reads(self) -> None:
        for _ in range(5):
            await self.client.read_registers(1, 4, 12999, 1)
        self.assertEqual(self.server.connections, 1)
        self.assertEqual(self.client.requests, 5)

    async def test_requests_are_spaced(self) -> None:
        self.client.request_delay = 0.2
        start = time.monotonic()
        await self.client.read_registers(1, 4, 12999, 1)
        await self.client.read_registers(1, 4, 12999, 1)
        self.assertGreaterEqual(time.monotonic() - start, 0.18)

    async def test_connection_closed_by_the_device(self) -> None:
        self.server.close_after = 1
        with self.assertRaises(ModbusConnectionError):
            await self.client.read_registers(1, 4, 12999, 1)
        self.assertEqual(await self.client.read_registers(1, 4, 12999, 1), [0x1400])

    async def test_a_broken_connection_is_opened_again(self) -> None:
        await self.client.read_registers(1, 4, 12999, 1)
        self.server.close_after = 2
        self.assertEqual(await self.client.read_registers(1, 4, 13000, 1), [7])
        self.assertEqual(self.client.connects, 2)
        self.assertEqual(self.client.errors, 1)
        self.assertEqual(self.server.functions, {4})

    async def test_a_connection_that_keeps_breaking_is_not_opened_again_and_again(self) -> None:
        await self.client.read_registers(1, 4, 12999, 1)
        self.server.close_after = 2
        await self.client.read_registers(1, 4, 12999, 1)
        self.server.close_after = 4
        with self.assertRaises(ModbusConnectionError):
            await self.client.read_registers(1, 4, 12999, 1)
        self.assertEqual(self.server.connections, 2)
        # After a quiet minute the next break is covered again.
        await self.client.read_registers(1, 4, 12999, 1)
        self.server.close_after = 6
        with patch("custom_components.sungrow_lan.modbus.RECOVERY_INTERVAL", 0):
            self.assertEqual(await self.client.read_registers(1, 4, 12999, 1), [0x1400])

    async def test_a_silent_device_is_not_asked_again(self) -> None:
        await self.client.read_registers(1, 4, 12999, 1)
        self.server.silent_units.add(1)
        for _ in range(2):
            with self.assertRaises(ModbusTimeout):
                await self.client.read_registers(1, 4, 12999, 1)
        self.assertEqual(len(self.server.requests), 3)

    async def test_a_device_that_is_gone_is_reported(self) -> None:
        await self.client.read_registers(1, 4, 12999, 1)
        await self.server.stop()
        with self.assertRaises(ModbusConnectionError):
            await self.client.read_registers(1, 4, 12999, 1)
        self.assertFalse(self.client.connected)

    async def test_nothing_listening(self) -> None:
        client = ReadOnlyModbusClient("127.0.0.1", _free_port(), connect_timeout=1)
        with self.assertRaises(ModbusConnectionError):
            await client.read_registers(1, 4, 0, 1)
        await client.close()


if __name__ == "__main__":
    unittest.main()
