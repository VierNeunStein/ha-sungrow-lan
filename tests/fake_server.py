"""A small Modbus TCP server that answers like a Sungrow device (for tests only)."""

from __future__ import annotations

import asyncio
import struct

from .devices import FUNCTION_TABLES, Registers


class FakeModbusServer:
    """Serve simulated devices, one per unit id, on a free local port."""

    def __init__(self, units: dict[int, Registers]) -> None:
        """Set up the server; call :meth:`start` to listen."""
        self.units = units
        #: Every request as (unit, function, protocol address, count).
        self.requests: list[tuple[int, int, int, int]] = []
        #: Units that never answer (a timeout for the client).
        self.silent_units: set[int] = set()
        #: Answer this many of the next requests with "server device busy".
        self.busy = 0
        #: Send this many stale answers (old transaction id) before real ones.
        self.late_answers = 0
        #: Extra registers in every answer (the byte count includes them).
        self.pad_registers = 0
        #: Extra bytes after the data (counted by the frame length only).
        self.pad_bytes = 0
        #: Close the connection when this many requests have arrived.
        self.close_after: int | None = None
        #: Stop the next answer after this many bytes (the rest never comes).
        self.split_after: int | None = None
        self.connections = 0
        self.port = 0
        self._server: asyncio.Server | None = None
        self._writers: list[asyncio.StreamWriter] = []

    async def start(self) -> FakeModbusServer:
        """Start listening on 127.0.0.1."""
        self._server = await asyncio.start_server(self._handle, "127.0.0.1", 0)
        self.port = self._server.sockets[0].getsockname()[1]
        return self

    async def stop(self) -> None:
        """Stop listening and close all connections."""
        for writer in self._writers:
            writer.close()
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()

    @property
    def functions(self) -> set[int]:
        """Return the function codes of all requests so far."""
        return {function for _unit, function, _address, _count in self.requests}

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.connections += 1
        self._writers.append(writer)
        try:
            while True:
                header = await reader.readexactly(7)
                transaction_id, _protocol, length, unit = struct.unpack(">HHHB", header)
                pdu = await reader.readexactly(length - 1)
                function = pdu[0]
                address, count = struct.unpack(">HH", pdu[1:5]) if len(pdu) >= 5 else (0, 0)
                self.requests.append((unit, function, address, count))
                if self.close_after is not None and len(self.requests) >= self.close_after:
                    self.close_after = None
                    break
                if unit in self.silent_units:
                    continue
                answer = self._answer(unit, function, address, count)
                while self.late_answers:
                    self.late_answers -= 1
                    writer.write(self._frame((transaction_id - 1) & 0xFFFF, unit, answer))
                frame = self._frame(transaction_id, unit, answer)
                if self.split_after is not None:
                    frame, self.split_after = frame[: self.split_after], None
                writer.write(frame)
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            writer.close()

    @staticmethod
    def _frame(transaction_id: int, unit: int, pdu: bytes) -> bytes:
        return struct.pack(">HHHB", transaction_id, 0, len(pdu) + 1, unit) + pdu

    def _answer(self, unit: int, function: int, address: int, count: int) -> bytes:
        if function not in FUNCTION_TABLES:
            return bytes([function | 0x80, 1])
        if self.busy:
            self.busy -= 1
            return bytes([function | 0x80, 6])
        registers = self.units.get(unit)
        if registers is None:
            # What a WiNet-S answers for a unit it does not forward to.
            return bytes([function | 0x80, 11])
        words = registers.read(FUNCTION_TABLES[function], address + 1, count)
        if words is None:
            return bytes([function | 0x80, 2])
        words = words + [0] * self.pad_registers
        data = b"".join(word.to_bytes(2, "big") for word in words)
        return bytes([function, len(data)]) + data + bytes(self.pad_bytes)
