"""A small Modbus TCP client that can only read.

Only the two read function codes exist here: 3 (read holding registers) and 4
(read input registers). There is no code path that builds a write request, so
nothing this integration does can change a setting on an inverter, a battery, a
wallbox or a home manager.

Written for Sungrow devices and their quirks:

* one connection, used for every request and kept open (a WiNet-S dongle
  accepts very few sessions and recovers slowly from reconnect storms);
* a connection that worked and then breaks is opened again once, and the read
  repeated; not more than once a minute, so this never becomes such a storm;
* requests are serialised and spaced by a short pause;
* answers to an earlier, timed-out request are recognised by their transaction
  id and dropped instead of being taken for the current answer;
* a frame that carries more data than asked for (some firmware pads string
  registers) is accepted, only the requested registers are used.

No Home Assistant imports, so it can be tested on its own.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import ssl
import struct
import time
from typing import Final

_LOGGER = logging.getLogger(__name__)

READ_HOLDING_REGISTERS: Final = 3
READ_INPUT_REGISTERS: Final = 4
#: The only function codes this client will ever send.
READ_FUNCTIONS: Final = frozenset({READ_HOLDING_REGISTERS, READ_INPUT_REGISTERS})
#: The protocol's limit for one read request.
MAX_READ_COUNT: Final = 125

EXCEPTION_NAMES: Final = {
    1: "illegal function",
    2: "illegal data address",
    3: "illegal data value",
    4: "server device failure",
    5: "acknowledge",
    6: "server device busy",
    10: "gateway path unavailable",
    11: "gateway target device failed to respond",
}
#: Exception codes that mean "this register does not exist here".
REFUSAL_CODES: Final = frozenset({1, 2, 3})

#: Shortest time in seconds between two repeated reads after a broken connection.
RECOVERY_INTERVAL: Final = 60.0

_HEADER = struct.Struct(">HHHB")  # transaction id, protocol id, length, unit id
_REQUEST = struct.Struct(">HHHBBHH")
_MAX_FRAME_LENGTH: Final = 260


class ModbusError(Exception):
    """Base class for everything that can go wrong while reading."""


class ModbusConnectionError(ModbusError):
    """The device could not be reached, or the connection broke."""


class ModbusTimeout(ModbusConnectionError):
    """The device did not answer in time."""


class ModbusProtocolError(ModbusError):
    """The device sent something that is not a valid answer."""


class ModbusExceptionResponse(ModbusError):
    """The device answered with a Modbus exception."""

    def __init__(self, function: int, code: int) -> None:
        """Remember the function and the exception code."""
        self.function = function
        self.code = code
        name = EXCEPTION_NAMES.get(code, "unknown exception")
        super().__init__(f"Modbus exception {code} ({name}) for function {function}")

    @property
    def is_refusal(self) -> bool:
        """Return True if the device says the register does not exist."""
        return self.code in REFUSAL_CODES


class ReadOnlyModbusClient:
    """Read registers from one Modbus TCP endpoint over one shared connection."""

    def __init__(
        self,
        host: str,
        port: int = 502,
        *,
        timeout: float = 5.0,
        connect_timeout: float = 5.0,
        request_delay: float = 0.05,
        reconnect_delay: float = 1.0,
        ssl_context: ssl.SSLContext | None = None,
    ) -> None:
        """Set up the client; it connects on the first read."""
        self.host = host
        self.port = port
        self.timeout = timeout
        self.connect_timeout = connect_timeout
        self.request_delay = request_delay
        self.reconnect_delay = reconnect_delay
        self._ssl_context = ssl_context
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._lock = asyncio.Lock()
        self._transaction_id = 0
        self._last_request = 0.0
        self._timeouts_in_row = 0
        #: True while an answer has been read in part.
        self._in_frame = False
        #: True once the open connection has given an answer.
        self._answered = False
        self._last_recovery: float | None = None
        self.requests = 0
        self.errors = 0
        self.connects = 0

    @property
    def connected(self) -> bool:
        """Return True while a connection is open."""
        return self._writer is not None and not self._writer.is_closing()

    @property
    def uses_tls(self) -> bool:
        """Return True if the connection is wrapped in TLS."""
        return self._ssl_context is not None

    async def read_registers(self, unit: int, function: int, address: int, count: int) -> list[int]:
        """Read ``count`` registers starting at protocol ``address`` (0-based).

        Raises ``ValueError`` for anything but a read request.
        """
        if function not in READ_FUNCTIONS:
            raise ValueError(f"Function code {function} is not a read function; this client only reads")
        if not 0 <= unit <= 255:
            raise ValueError(f"Unit id {unit} is out of range")
        if not 1 <= count <= MAX_READ_COUNT:
            raise ValueError(f"Register count {count} is out of range")
        if not address >= 0 or address + count > 0x10000:
            raise ValueError(f"Register address {address} is out of range")

        async with self._lock:
            try:
                return await self._read(unit, function, address, count)
            except ModbusTimeout:
                raise  # silent, not disconnected: asking again would only take longer
            except ModbusConnectionError as err:
                if not self._may_recover():
                    raise
                _LOGGER.debug("%s; connecting again", err)
            self._last_recovery = time.monotonic()
            await asyncio.sleep(self.reconnect_delay)
            return await self._read(unit, function, address, count)

    def _may_recover(self) -> bool:
        """Return True if a connection that worked just broke, and that has not happened lately."""
        if self.connected or not self._answered:
            return False
        return self._last_recovery is None or time.monotonic() - self._last_recovery >= RECOVERY_INTERVAL

    async def _read(self, unit: int, function: int, address: int, count: int) -> list[int]:
        """Send one read request, connecting first if needed; the caller holds the lock."""
        await self._ensure_connected()
        await self._pace()
        self.requests += 1
        try:
            words = await asyncio.wait_for(self._exchange(unit, function, address, count), self.timeout)
        except TimeoutError as err:
            self.errors += 1
            self._timeouts_in_row += 1
            if self._timeouts_in_row >= 2 or self._in_frame:
                # Two silent answers in a row, or an answer that stopped halfway: its rest would
                # be taken for the next answer. Start over with a clean connection.
                await self._drop()
            raise ModbusTimeout(f"No answer from {self.host}:{self.port} unit {unit}") from err
        except ModbusProtocolError:
            self.errors += 1
            await self._drop()
            raise
        except ModbusExceptionResponse:
            self.errors += 1
            self._timeouts_in_row = 0
            self._answered = True
            raise
        except (OSError, asyncio.IncompleteReadError) as err:
            self.errors += 1
            await self._drop()
            raise ModbusConnectionError(f"Connection to {self.host}:{self.port} lost: {err}") from err
        finally:
            self._last_request = time.monotonic()
        self._timeouts_in_row = 0
        self._answered = True
        return words

    async def close(self) -> None:
        """Close the connection, if one is open."""
        async with self._lock:
            await self._drop()

    async def _ensure_connected(self) -> None:
        if self.connected:
            return
        await self._drop()
        self._answered = False
        try:
            self._reader, self._writer = await asyncio.wait_for(
                asyncio.open_connection(self.host, self.port, ssl=self._ssl_context),
                self.connect_timeout,
            )
        except TimeoutError as err:
            raise ModbusTimeout(f"Timeout connecting to {self.host}:{self.port}") from err
        except (OSError, ssl.SSLError) as err:
            raise ModbusConnectionError(f"Cannot connect to {self.host}:{self.port}: {err}") from err
        self.connects += 1
        self._timeouts_in_row = 0
        _LOGGER.debug("Connected to %s:%s (TLS: %s)", self.host, self.port, self.uses_tls)

    async def _drop(self) -> None:
        writer, self._reader, self._writer = self._writer, None, None
        if writer is None:
            return
        writer.close()
        with contextlib.suppress(OSError, TimeoutError, ssl.SSLError):
            await asyncio.wait_for(writer.wait_closed(), 2)
        _LOGGER.debug("Closed the connection to %s:%s", self.host, self.port)

    async def _pace(self) -> None:
        wait = self._last_request + self.request_delay - time.monotonic()
        if wait > 0:
            await asyncio.sleep(wait)

    def _next_transaction_id(self) -> int:
        self._transaction_id = (self._transaction_id + 1) & 0xFFFF
        return self._transaction_id

    async def _exchange(self, unit: int, function: int, address: int, count: int) -> list[int]:
        assert self._reader is not None and self._writer is not None
        transaction_id = self._next_transaction_id()
        self._in_frame = False
        self._writer.write(_REQUEST.pack(transaction_id, 0, 6, unit, function, address, count))
        await self._writer.drain()
        while True:
            header = await self._reader.readexactly(_HEADER.size)
            self._in_frame = True
            answer_id, protocol, length, _unit = _HEADER.unpack(header)
            if protocol != 0 or not 2 <= length <= _MAX_FRAME_LENGTH:
                raise ModbusProtocolError(f"Invalid frame header (protocol {protocol}, length {length})")
            pdu = await self._reader.readexactly(length - 1)
            self._in_frame = False
            if answer_id != transaction_id:
                _LOGGER.debug("Dropped a late answer (transaction %s, waiting for %s)", answer_id, transaction_id)
                continue
            return _parse_read_answer(pdu, function, count)


def _parse_read_answer(pdu: bytes, function: int, count: int) -> list[int]:
    """Return the register words of a read answer, or raise."""
    answer_function = pdu[0]
    if answer_function == function | 0x80:
        raise ModbusExceptionResponse(function, pdu[1] if len(pdu) > 1 else 0)
    if answer_function != function:
        raise ModbusProtocolError(f"Answer for function {answer_function}, expected {function}")
    if len(pdu) < 2:
        raise ModbusProtocolError("Answer without a byte count")
    byte_count = pdu[1]
    data = pdu[2 : 2 + byte_count]
    if len(data) < byte_count or byte_count < 2 * count:
        raise ModbusProtocolError(f"Answer has {len(data)} bytes, expected {2 * count}")
    return list(struct.unpack(f">{count}H", data[: 2 * count]))
