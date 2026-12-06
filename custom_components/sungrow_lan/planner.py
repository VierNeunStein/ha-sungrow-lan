"""Group register values into as few read requests as is safe.

Reading 40 registers in one request is much gentler on a WiNet-S dongle than
40 single reads. Neighbouring values are merged when the gap between them is
small; a block always starts at the first register of a value (a wallbox over
TLS does not answer reads that start in the middle of one). When the device
refuses a block, the block is halved until the refusing value is found, and
the smaller blocks are kept for the next polls.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final

from .registers import Reg, Table

MAX_COUNT: Final = 100
MAX_GAP: Final = 12


@dataclass(frozen=True, slots=True)
class Block:
    """Registers read with one request."""

    table: Table
    regs: tuple[Reg, ...]

    @property
    def start(self) -> int:
        """Return the first register number."""
        return self.regs[0].address

    @property
    def end(self) -> int:
        """Return the register number after the last one."""
        return max(reg.end for reg in self.regs)

    @property
    def count(self) -> int:
        """Return the number of registers to read."""
        return self.end - self.start

    def words_for(self, reg: Reg, words: list[int]) -> list[int]:
        """Return the words of one value out of the words of the block."""
        offset = reg.address - self.start
        return words[offset : offset + reg.width]


def plan(regs: Iterable[Reg], *, max_count: int = MAX_COUNT, max_gap: int = MAX_GAP) -> list[Block]:
    """Return the read blocks for ``regs``, input registers first."""
    blocks: list[Block] = []
    rows = list(regs)
    for table in (Table.INPUT, Table.HOLDING):
        current: list[Reg] = []
        start = end = 0
        for reg in sorted((row for row in rows if row.table is table), key=lambda row: (row.address, -row.width)):
            mergeable = not reg.isolate and not (current and current[-1].isolate)
            if current and mergeable and reg.address - end <= max_gap and max(end, reg.end) - start <= max_count:
                current.append(reg)
                end = max(end, reg.end)
                continue
            if current:
                blocks.append(Block(table, tuple(current)))
            current = [reg]
            start, end = reg.address, reg.end
        if current:
            blocks.append(Block(table, tuple(current)))
    return blocks


def split(block: Block) -> tuple[Block, Block]:
    """Halve a block of two or more values."""
    middle = len(block.regs) // 2
    return Block(block.table, block.regs[:middle]), Block(block.table, block.regs[middle:])
