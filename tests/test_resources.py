"""Manifest, translations, icons and the register tables fit together."""

from __future__ import annotations

import json
from pathlib import Path
import re
import struct
import unittest

from custom_components.sungrow_lan.house import HOUSE_ENERGY
from custom_components.sungrow_lan.meter import METER_READINGS
from custom_components.sungrow_lan.modbus import READ_FUNCTIONS
from custom_components.sungrow_lan.profiles import PROFILES
from custom_components.sungrow_lan.registers import (
    BATTERY,
    CHARGER,
    FUNCTION_CODE,
    METER,
    OTHER,
    THREE_PHASE,
    Reg,
    mppt,
)

from . import COMPONENT_DIR, ROOT

KNOWN_CAPABILITIES = {BATTERY, CHARGER, METER, THREE_PHASE} | {mppt(n) for n in range(1, 13)}
DEVICE_CLASSES = {
    "apparent_power",
    "battery",
    "current",
    "duration",
    "energy",
    "energy_storage",
    "enum",
    "frequency",
    "power",
    "power_factor",
    "reactive_power",
    "temperature",
    "timestamp",
    "voltage",
}
STATE_CLASSES = {"measurement", "total", "total_increasing"}
PLACEHOLDER = re.compile(r"{(\w+)}")


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _flatten(data: dict, prefix: str = "") -> dict[str, str]:
    flat: dict[str, str] = {}
    for key, value in data.items():
        if isinstance(value, dict):
            flat.update(_flatten(value, f"{prefix}{key}."))
        else:
            flat[f"{prefix}{key}"] = value
    return flat


class _Recorder(dict):
    """Values of a poll in which nothing answered; notes what a calculation asks for."""

    def __init__(self) -> None:
        super().__init__()
        self.asked: list[str] = []

    def get(self, key: str, default: object = None) -> object:
        self.asked.append(key)
        return default

    def __getitem__(self, key: str) -> object:
        self.asked.append(key)
        raise KeyError(key)


def _entity_fields() -> dict[str, set[str]]:
    """Return every entity key with the states it can have."""
    fields: dict[str, set[str]] = {}
    for profile in PROFILES.values():
        for field in profile.fields:
            if field.entity:
                fields.setdefault(field.key, set()).update(field.options or ())
    # The iHomeManager's balance of its own and the inverters' counters.
    fields[HOUSE_ENERGY.key] = set()
    # The estimated readings of the electricity meter.
    fields.update({meter.field.key: set() for meter in METER_READINGS})
    return fields


class ManifestTest(unittest.TestCase):
    def test_manifest(self) -> None:
        manifest = _load(COMPONENT_DIR / "manifest.json")
        self.assertEqual(manifest["domain"], "sungrow_lan")
        self.assertRegex(manifest["version"], r"^\d+\.\d+\.\d+$")
        self.assertEqual(manifest["codeowners"], ["@VierNeunStein"])
        self.assertEqual(manifest["documentation"], "https://github.com/VierNeunStein/ha-sungrow-lan")
        self.assertEqual(manifest["issue_tracker"], "https://github.com/VierNeunStein/ha-sungrow-lan/issues")
        self.assertEqual(manifest["iot_class"], "local_polling")
        self.assertEqual(manifest["connectivity"], ["modbus"])
        self.assertTrue(manifest["config_flow"])
        self.assertEqual(manifest["requirements"], [])
        self.assertTrue(all(category.startswith("energy.") for category in manifest["categories"]))
        keys = list(manifest)
        self.assertEqual(keys[:2], ["domain", "name"])
        self.assertEqual(keys[2:], sorted(keys[2:]))

    def test_hacs(self) -> None:
        hacs = _load(ROOT / "hacs.json")
        self.assertEqual(set(hacs), {"name", "homeassistant"})

    def test_brand_icons(self) -> None:
        for name, size in (("icon.png", 256), ("icon@2x.png", 512)):
            data = (COMPONENT_DIR / "brand" / name).read_bytes()
            self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual(struct.unpack(">II", data[16:24]), (size, size))


class TranslationTest(unittest.TestCase):
    def setUp(self) -> None:
        directory = COMPONENT_DIR / "translations"
        self.languages = {path.stem: _load(path) for path in directory.glob("*.json")}

    def test_languages(self) -> None:
        self.assertEqual(set(self.languages), {"en", "de"})

    def test_same_keys_and_placeholders(self) -> None:
        english = _flatten(self.languages["en"])
        german = _flatten(self.languages["de"])
        self.assertEqual(set(english), set(german))
        for key, text in english.items():
            self.assertEqual(set(PLACEHOLDER.findall(text)), set(PLACEHOLDER.findall(german[key])), key)
            self.assertNotIn("<", text, key)

    def test_every_entity_and_state_is_named(self) -> None:
        fields = _entity_fields()
        for language, data in self.languages.items():
            sensors = data["entity"]["sensor"]
            self.assertEqual(set(sensors), set(fields), language)
            for key, states in fields.items():
                self.assertTrue(sensors[key]["name"], key)
                if states:
                    self.assertEqual(set(sensors[key]["state"]), states, f"{language} {key}")

    def test_flow_texts(self) -> None:
        flow = (COMPONENT_DIR / "config_flow.py").read_text(encoding="utf-8")
        for language, data in self.languages.items():
            config = data["config"]
            for error in re.findall(r'errors\["base"\] = "(\w+)"', flow):
                self.assertIn(error, config["error"], f"{language} {error}")
            for reason in ("already_configured", "reconfigure_successful", "wrong_device"):
                self.assertIn(reason, config["abort"], f"{language} {reason}")
            for step in ("user", "inverter", "home_manager", "wallbox", "reconfigure"):
                self.assertIn(step, config["step"], f"{language} {step}")
            options = data["options"]
            self.assertEqual(set(options["step"]), {"init", *options["step"]["init"]["menu_options"]}, language)
            self.assertIn("no_grid_counter", options["abort"], language)

    def test_meter_readings_are_marked_as_estimates(self) -> None:
        """The estimate must never look like a reading that may be used for billing."""
        for language, estimated, billing in (("en", "(estimated)", "billing"), ("de", "(geschätzt)", "Abrechnung")):
            data = self.languages[language]
            for meter in METER_READINGS:
                self.assertIn(estimated, data["entity"]["sensor"][meter.field.key]["name"])
            self.assertIn(billing, data["options"]["step"]["meter_reading"]["description"])

    def test_exceptions(self) -> None:
        coordinator = (COMPONENT_DIR / "coordinator.py").read_text(encoding="utf-8")
        for key in set(re.findall(r'translation_key="(\w+)"', coordinator)):
            for language, data in self.languages.items():
                self.assertIn(key, data["exceptions"], f"{language} {key}")


class IconTest(unittest.TestCase):
    def test_icons(self) -> None:
        icons = _load(COMPONENT_DIR / "icons.json")["entity"]["sensor"]
        fields = _entity_fields()
        for key, icon in icons.items():
            self.assertIn(key, fields)
            self.assertTrue(icon["default"].startswith("mdi:"), key)


class ProfileTest(unittest.TestCase):
    def test_rows(self) -> None:
        for kind, profile in PROFILES.items():
            keys = [field.key for field in profile.fields]
            self.assertEqual(len(keys), len(set(keys)), kind)
            for field in profile.fields:
                self.assertLessEqual(set(field.requires), KNOWN_CAPABILITIES, field.key)
                if field.device_class is not None:
                    self.assertIn(field.device_class, DEVICE_CLASSES, field.key)
                if field.state_class is not None:
                    self.assertIn(field.state_class, STATE_CLASSES, field.key)
                if field.device_class == "enum":
                    self.assertIn(OTHER, field.options or (), field.key)
                if field.counter is not None:
                    self.assertEqual(field.state_class, "total_increasing", field.key)
                    self.assertEqual(field.device_class, "energy", field.key)
                if isinstance(field, Reg):
                    self.assertGreater(field.address, 0, field.key)
                    self.assertGreater(field.width, 0, field.key)

    def test_calculations_use_known_values(self) -> None:
        """A calculation reads values of its own profile, computed ones only if computed before it."""
        for kind, profile in PROFILES.items():
            order = [field.key for field in profile.fields]
            computed = {calc.key for calc in profile.calcs}
            for calc in profile.calcs:
                values = _Recorder()
                self.assertIsNone(calc.func(values), f"{kind} {calc.key} without inputs")
                self.assertTrue(values.asked, f"{kind} {calc.key}")
                for key in values.asked:
                    self.assertIn(key, order, f"{kind} {calc.key} uses {key}")
                    if key in computed:
                        self.assertLess(order.index(key), order.index(calc.key), f"{kind} {calc.key} uses {key}")

    def test_inverters_share_the_identity_block(self) -> None:
        def identity(kind: str) -> set[tuple[str, int]]:
            return {(reg.key, reg.address) for reg in PROFILES[kind].registers if reg.once}

        self.assertEqual(identity("hybrid"), identity("string"))


class ReadOnlyTest(unittest.TestCase):
    """Nothing in the integration can write to a device."""

    def test_only_read_function_codes(self) -> None:
        self.assertEqual(READ_FUNCTIONS, {3, 4})
        self.assertLessEqual(set(FUNCTION_CODE.values()), READ_FUNCTIONS)

    def test_no_write_calls_in_the_code(self) -> None:
        pattern = re.compile(r"write_(register|coil)|async_write_|\bpymodbus\b|modbus\.write", re.IGNORECASE)
        for path in COMPONENT_DIR.rglob("*.py"):
            self.assertIsNone(pattern.search(path.read_text(encoding="utf-8")), path.name)

    def test_no_service_actions(self) -> None:
        self.assertFalse((COMPONENT_DIR / "services.yaml").exists())
        platforms = {path.stem for path in COMPONENT_DIR.glob("*.py")}
        for platform in ("number", "select", "switch", "button", "text", "time"):
            self.assertNotIn(platform, platforms)


if __name__ == "__main__":
    unittest.main()
