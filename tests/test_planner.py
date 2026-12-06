"""Grouping registers into read blocks."""

from __future__ import annotations

import unittest

from custom_components.sungrow_lan.planner import plan, split
from custom_components.sungrow_lan.registers import DType, Reg, Table


def _reg(key: str, address: int, **kwargs: object) -> Reg:
    return Reg(key=key, address=address, **kwargs)


class PlanTest(unittest.TestCase):
    def test_merges_neighbours_and_splits_at_gaps(self) -> None:
        regs = [
            _reg("a", 5011),
            _reg("b", 5017, dtype=DType.U32),
            _reg("c", 5115),
            _reg("d", 13000),
            _reg("e", 13003, dtype=DType.U32),
        ]
        blocks = plan(regs, max_gap=12)
        self.assertEqual([(block.start, block.count) for block in blocks], [(5011, 8), (5115, 1), (13000, 5)])

    def test_respects_the_maximum_count(self) -> None:
        regs = [_reg(f"r{i}", 1000 + 10 * i) for i in range(30)]
        blocks = plan(regs, max_count=50, max_gap=12)
        self.assertTrue(all(block.count <= 50 for block in blocks))
        self.assertEqual(sum(len(block.regs) for block in blocks), 30)

    def test_tables_are_read_separately(self) -> None:
        regs = [_reg("in", 13050), _reg("hold", 13050, table=Table.HOLDING)]
        blocks = plan(regs)
        self.assertEqual([block.table for block in blocks], [Table.INPUT, Table.HOLDING])

    def test_a_block_starts_at_the_first_register_of_a_value(self) -> None:
        regs = [_reg("version", 21226, dtype=DType.STRING, length=10), _reg("rated", 21263)]
        for block in plan(regs, max_gap=40):
            self.assertIn(block.start, {reg.address for reg in block.regs})

    def test_isolated_values_get_their_own_block(self) -> None:
        regs = [
            _reg("model", 21216, dtype=DType.STRING, length=5),
            _reg("version", 21226, dtype=DType.STRING, length=10, isolate=True),
            _reg("x", 21237),
        ]
        blocks = plan(regs)
        self.assertEqual([(block.start, block.count) for block in blocks], [(21216, 5), (21226, 10), (21237, 1)])

    def test_words_for(self) -> None:
        regs = [_reg("a", 100), _reg("b", 102, dtype=DType.U32)]
        (block,) = plan(regs)
        self.assertEqual(block.words_for(regs[1], [1, 2, 3, 4]), [3, 4])

    def test_split(self) -> None:
        regs = [_reg("a", 1), _reg("b", 2), _reg("c", 3)]
        (block,) = plan(regs)
        left, right = split(block)
        self.assertEqual([reg.key for reg in left.regs], ["a"])
        self.assertEqual([reg.key for reg in right.regs], ["b", "c"])
        self.assertEqual((right.start, right.count), (2, 2))


if __name__ == "__main__":
    unittest.main()
