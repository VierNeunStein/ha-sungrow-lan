"""Register contents of simulated Sungrow devices, shared by both test suites.

Addresses are the register numbers printed in Sungrow's documents (1-based).
Nothing here imports the integration: the Home Assistant tests load this file
by its path.
"""

from __future__ import annotations

from datetime import UTC, datetime

INPUT = "input"
HOLDING = "holding"
FUNCTION_TABLES = {4: INPUT, 3: HOLDING}

HYBRID_SERIAL = "A2350000001"
STRING_SERIAL = "B2350000002"
WALLBOX_SERIAL = "WB2301234"


class Registers:
    """The registers of one simulated device (one Modbus unit)."""

    def __init__(self) -> None:
        """Start with empty tables: unknown registers read as zero."""
        self.tables: dict[str, dict[int, int]] = {INPUT: {}, HOLDING: {}}
        self.refused: dict[str, set[int]] = {INPUT: set(), HOLDING: set()}

    def u16(self, address: int, value: int, table: str = INPUT) -> Registers:
        """Set one register."""
        self.tables[table][address] = value & 0xFFFF
        return self

    def s16(self, address: int, value: int, table: str = INPUT) -> Registers:
        """Set one signed register."""
        return self.u16(address, value & 0xFFFF, table)

    def u32(self, address: int, value: int, table: str = INPUT) -> Registers:
        """Set two registers, low word first (as Sungrow sends them)."""
        self.u16(address, value & 0xFFFF, table)
        return self.u16(address + 1, (value >> 16) & 0xFFFF, table)

    def s32(self, address: int, value: int, table: str = INPUT) -> Registers:
        """Set two registers holding a signed value, low word first."""
        return self.u32(address, value & 0xFFFFFFFF, table)

    def string(self, address: int, text: str, length: int, table: str = INPUT) -> Registers:
        """Set ASCII text, two characters per register, padded with zeros."""
        data = text.encode("ascii").ljust(2 * length, b"\x00")
        for index in range(length):
            self.u16(address + index, int.from_bytes(data[2 * index : 2 * index + 2], "big"), table)
        return self

    def refuse(self, first: int, last: int, table: str = INPUT) -> Registers:
        """Make registers ``first`` to ``last`` answer "illegal data address"."""
        self.refused[table].update(range(first, last + 1))
        return self

    def read(self, table: str, address: int, count: int) -> list[int] | None:
        """Return the words of a read starting at register ``address``, or None if refused."""
        numbers = range(address, address + count)
        if any(number in self.refused[table] for number in numbers):
            return None
        return [self.tables[table].get(number, 0) for number in numbers]


def local_epoch(year: int, month: int, day: int, hour: int, minute: int) -> int:
    """Return seconds since 1970 for a wall-clock time, as the wallbox counts them."""
    return int(datetime(year, month, day, hour, minute, tzinfo=UTC).timestamp())


def hybrid(*, meter: bool = True, battery: bool = True) -> Registers:
    """An SH10RT-20 behind a WiNet-S: 2 MPP trackers, three phases."""
    regs = Registers()
    regs.string(4954, "SAPPHIRE-H_03011.95.06", 15)
    regs.string(4969, "SAPPHIRE-H_02011.95.03", 15)
    regs.string(4990, HYBRID_SERIAL, 10)
    regs.u16(5000, 0x0E13).u16(5001, 100).u16(5002, 1)
    regs.s16(5008, 412)
    regs.u16(5011, 6203).u16(5012, 52).u16(5013, 5987).u16(5014, 48)
    regs.u16(5015, 0).u16(5016, 0)  # a WiNet-S answers zero for the missing third tracker
    regs.u32(5017, 6100)
    regs.u16(5019, 2305).u16(5020, 2311).u16(5021, 2298)
    regs.s32(5033, -120).s16(5035, 998)
    regs.u16(5242, 4998)
    regs.u16(13000, 0x0000).u16(13001, 0x13)
    regs.u16(13002, 253).u32(13003, 123456)
    regs.s32(13034, 3600)
    regs.s16(13031, 88).s16(13032, 87).s16(13033, 89)
    regs.u16(13017, 87).u32(13018, 45678)  # direct consumption, counted with or without own meter
    if meter:
        regs.s32(13008, 1450)
        regs.s32(13010, 2150)  # exporting 2150 W
        regs.u16(13029, 512)
        regs.u16(13036, 12).u32(13037, 34567)
        regs.u16(13045, 98).u32(13046, 56789)
    else:
        # The meter belongs to someone else (for example an iHomeManager).
        regs.s32(13008, 0x7FFFFFFF)
        regs.s32(13010, 0x7FFFFFFF)
        regs.u32(13037, 34567).u32(13046, 56789)  # frozen counters
    if battery:
        regs.s32(5214, -2500)  # charging
        regs.s16(5631, -75).u16(5635, 30).u16(5636, 30).u16(5639, 1600)
        regs.u16(13020, 3520).u16(13022, 2500).u16(13023, 655).u16(13024, 1000).s16(13025, 215)
        regs.u16(13026, 31).u32(13027, 23456)
        regs.u16(13040, 64).u32(13041, 25000)
    else:
        regs.s32(5214, 0x7FFFFFFF)
        regs.u16(5639, 0xFFFF).u16(13020, 0).u16(13022, 0xFFFF).u16(13023, 0xFFFF)
    regs.u16(13050, 0, HOLDING).u16(13051, 0xCC, HOLDING).u16(13052, 0, HOLDING)
    regs.u16(13058, 1000, HOLDING).u16(13059, 50, HOLDING)
    regs.u16(13074, 10000, HOLDING).u16(13075, 0x55, HOLDING).u16(13087, 0x55, HOLDING)
    regs.u16(13100, 10, HOLDING)
    regs.u16(33047, 1060, HOLDING).u16(33048, 1060, HOLDING)
    return regs


def string_inverter() -> Registers:
    """An SG10RT with a Sungrow meter: 2 MPP trackers, three phases."""
    regs = Registers()
    regs.string(4954, "LUNA_01011.01.01", 15)
    regs.string(4990, STRING_SERIAL, 10)
    regs.u16(5000, 0x2433).u16(5001, 100).u16(5002, 1)
    regs.u16(5003, 321).u32(5004, 9876).u32(5006, 12345)
    regs.s16(5008, 385).u32(5009, 5100)
    regs.u16(5011, 6000).u16(5012, 45).u16(5013, 5800).u16(5014, 40)
    regs.u32(5017, 5000)
    regs.u16(5019, 2300).u16(5020, 2310).u16(5021, 2290)
    regs.u16(5022, 72).u16(5023, 71).u16(5024, 70)
    regs.u32(5031, 4900).s32(5033, 50).s16(5035, 1000).u16(5036, 500).u16(5038, 0x0000)
    regs.s32(5083, 1200)  # exporting 1200 W
    regs.s32(5091, 3700)
    regs.u32(5093, 120).u32(5095, 45000).u32(5097, 30).u32(5099, 20000).u32(5101, 200).u32(5103, 5000)
    regs.u32(5144, 98765)
    regs.u16(5007, 0x55, HOLDING).u16(5008, 1000, HOLDING)
    return regs


def wallbox() -> Registers:
    """An AC011E-01 charging a car with 11 kW."""
    regs = Registers()
    regs.string(21201, WALLBOX_SERIAL, 6)
    regs.string(21216, "AC011E-01", 5)
    regs.u16(21224, 0x20DA).u16(21225, 3)
    regs.string(21226, "V1.0.2.5", 10)
    regs.u16(21263, 160).u16(21270, 0).u16(21272, 4140).u16(21273, 11000)
    regs.u16(21203, 160, HOLDING)
    regs.u32(21300, 1234567)
    regs.u16(21302, 2301).u16(21303, 160).u16(21304, 2305).u16(21305, 159).u16(21306, 2299).u16(21307, 161)
    regs.u32(21308, 11000).u32(21310, 7854).u16(21312, 600)
    regs.u16(21317, 3)
    regs.u32(21318, local_epoch(2026, 12, 6, 7, 30)).u32(21320, 0)
    regs.u16(21322, 160)
    return regs


def home_manager() -> Registers:
    """An iHomeManager with a battery and a managed wallbox."""
    regs = Registers()
    regs.u16(8000, 0x072A)
    regs.string(8318, "SV930.001.00.P020", 15)
    regs.u16(8554, 1)
    regs.u16(8005, 2).u16(8006, 0)
    regs.u32(8145, 100).u32(8147, 160)
    regs.s32(8155, 71).s32(8157, -150).s32(8159, 71).s32(8161, 81).u16(8163, 850)
    regs.u32(8176, 1845).u32(8178, 34536)
    regs.u16(4358, 2305).u16(4360, 2310).u16(4362, 2299)
    regs.u16(8552, 2).u16(8558, 500)
    regs.s32(8559, -500).s32(8561, -480).s32(8563, -520)
    regs.s32(8594, 0)
    regs.u16(8024, 1, HOLDING).u16(8025, 0xCC, HOLDING).u32(8026, 0, HOLDING)
    regs.u16(8028, 0x55, HOLDING).u32(8029, 0, HOLDING).u16(8031, 1000, HOLDING)
    regs.u16(8048, 0xA1, HOLDING).u16(8049, 0xAA, HOLDING).u16(8050, 0x55, HOLDING)
    return regs
