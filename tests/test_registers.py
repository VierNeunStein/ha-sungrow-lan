"""Decoding of register words."""

from __future__ import annotations

import unittest

from custom_components.sungrow_lan.registers import (
    OTHER,
    DType,
    Reg,
    decode,
    decode_string,
    negate,
    negative_part,
    positive_part,
    product,
    scale_value,
    to_raw,
)


class RawValueTest(unittest.TestCase):
    def test_types(self) -> None:
        self.assertEqual(to_raw(DType.U16, [0xFFFE]), 0xFFFE)
        self.assertEqual(to_raw(DType.S16, [0xFFFE]), -2)
        # 32-bit values come low word first.
        self.assertEqual(to_raw(DType.U32, [0x5678, 0x1234]), 0x12345678)
        self.assertEqual(to_raw(DType.S32, [0xF63C, 0xFFFF]), -2500)
        self.assertEqual(to_raw(DType.S32, [2150, 0]), 2150)


class DecodeTest(unittest.TestCase):
    def test_scale_without_noise(self) -> None:
        self.assertEqual(scale_value(2345, 0.1), 234.5)
        self.assertEqual(scale_value(4998, 0.01), 49.98)
        self.assertEqual(scale_value(998, 0.001), 0.998)
        self.assertEqual(scale_value(100, 100), 10000)
        self.assertIsInstance(scale_value(100, 100), int)
        self.assertEqual(scale_value(7, 1), 7)

    def test_not_available(self) -> None:
        self.assertIsNone(decode(Reg(key="a", address=1), [0xFFFF]))
        self.assertIsNone(decode(Reg(key="a", address=1, dtype=DType.S16), [0x7FFF]))
        self.assertIsNone(decode(Reg(key="a", address=1, dtype=DType.S32), [0xFFFF, 0x7FFF]))
        self.assertIsNone(decode(Reg(key="a", address=1, dtype=DType.U32), [0xFFFF, 0xFFFF]))
        self.assertEqual(decode(Reg(key="a", address=1, unavailable=frozenset()), [0xFFFF]), 0xFFFF)

    def test_zero_means_absent(self) -> None:
        self.assertIsNone(decode(Reg(key="a", address=1, zero_is_none=True), [0]))
        self.assertEqual(decode(Reg(key="a", address=1), [0]), 0)

    def test_states(self) -> None:
        reg = Reg(key="mode", address=1, states={0: "self_consumption", 2: "forced"})
        self.assertEqual(decode(reg, [2]), "forced")
        self.assertEqual(decode(reg, [7]), OTHER)
        self.assertEqual(reg.options, ("self_consumption", "forced", OTHER))
        duplicate = Reg(key="switch", address=1, states={0xAA: "on", 1: "on", 0x55: "off"})
        self.assertEqual(duplicate.options, ("on", "off", OTHER))

    def test_scaled_signed(self) -> None:
        reg = Reg(key="temp", address=1, dtype=DType.S16, scale=0.1)
        self.assertEqual(decode(reg, [0xFFF6]), -1.0)
        self.assertEqual(decode(reg, [412]), 41.2)

    def test_width(self) -> None:
        self.assertEqual(Reg(key="a", address=10, dtype=DType.U32).end, 12)
        self.assertEqual(Reg(key="a", address=10, dtype=DType.STRING, length=15).width, 15)


class StringTest(unittest.TestCase):
    @staticmethod
    def _words(text: str, length: int) -> list[int]:
        data = text.encode("latin-1").ljust(2 * length, b"\x00")
        return [int.from_bytes(data[i : i + 2], "big") for i in range(0, 2 * length, 2)]

    def test_strings(self) -> None:
        self.assertEqual(decode_string(self._words("A2350000001", 10)), "A2350000001")
        self.assertEqual(decode_string(self._words(" AC011E-01 ", 6)), "AC011E-01")
        self.assertIsNone(decode_string([0] * 10))
        self.assertIsNone(decode_string([0x2020] * 3))
        self.assertEqual(decode_string(self._words("V1\x01.0", 3)), "V1.0")


class HelperTest(unittest.TestCase):
    def test_parts(self) -> None:
        self.assertEqual(positive_part(-5), 0)
        self.assertEqual(positive_part(5), 5)
        self.assertEqual(negative_part(-5), 5)
        self.assertEqual(negative_part(5), 0)
        self.assertIsNone(positive_part(None))
        self.assertIsNone(negative_part(None))

    def test_negate_keeps_a_plain_zero(self) -> None:
        self.assertEqual(str(negate(0.0)), "0.0")
        self.assertEqual(negate(-2150), 2150)
        self.assertIsNone(negate(None))

    def test_product(self) -> None:
        self.assertEqual(product(620.3, 5.2), 3226)
        self.assertIsNone(product(None, 5.2))
        self.assertEqual(product(2.5, 2.5, 2), 6.25)


if __name__ == "__main__":
    unittest.main()
