"""Which Sungrow device answers: model tables keyed by the device type code.

Inverters report a device type code in input register 5000, wallboxes in
21224, the iHomeManager in 8000. The tables below come from Sungrow's protocol
documents as collected by the projects named in the README. A code that is not
in a table still works: the device is then named after its code, and what it
has (battery, third MPP tracker, meter, ...) is found by reading, not looked up.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

# Device kinds, each with its own register map (see ``profiles/``).
HYBRID: Final = "hybrid"
STRING: Final = "string"
WALLBOX: Final = "wallbox"
HOME_MANAGER: Final = "home_manager"

# Hybrid families. Some registers are documented as missing in a family.
FAMILY_K: Final = "SH-K"
FAMILY_RS: Final = "SH-RS"
FAMILY_RT: Final = "SH-RT"
FAMILY_T: Final = "SH-T"
FAMILY_MG: Final = "MG-RL"
# String families.
FAMILY_SG_RS: Final = "SG-RS"
FAMILY_SG_RT: Final = "SG-RT"
FAMILY_SG_KTL: Final = "SG-KTL"
FAMILY_SG_CX: Final = "SG-CX"
FAMILY_SG_HX: Final = "SG-HX"

#: Families with a single-phase output.
SINGLE_PHASE_FAMILIES: Final = frozenset({FAMILY_K, FAMILY_RS, FAMILY_SG_RS})


@dataclass(frozen=True, slots=True)
class Model:
    """A model as named by its device type code."""

    name: str
    family: str = ""
    #: Number of MPP trackers, where the documents say so.
    mppt: int | None = None


def _models(family: str, mppt: int | None, names: dict[int, str]) -> dict[int, Model]:
    return {code: Model(name, family, mppt) for code, name in names.items()}


HYBRID_MODELS: Final[dict[int, Model]] = {
    **_models(
        FAMILY_K,
        2,
        {
            0x0D03: "SH5K-V13",
            0x0D06: "SH3K6",
            0x0D07: "SH4K6",
            0x0D09: "SH5K-20",
            0x0D0A: "SH3K6-30",
            0x0D0B: "SH4K6-30",
            0x0D0C: "SH5K-30",
        },
    ),
    **_models(
        FAMILY_RS,
        None,
        {
            0x0D17: "SH3.0RS",
            0x0D0D: "SH3.6RS",
            0x0D18: "SH4.0RS",
            0x0D0F: "SH5.0RS",
            0x0D10: "SH6.0RS",
            0x0D1A: "SH8.0RS",
            0x0D1B: "SH10RS",
        },
    ),
    **_models(
        FAMILY_RT,
        2,
        {
            0x0E00: "SH5.0RT",
            0x0E01: "SH6.0RT",
            0x0E02: "SH8.0RT",
            0x0E03: "SH10RT",
            0x0E10: "SH5.0RT-20",
            0x0E11: "SH6.0RT-20",
            0x0E12: "SH8.0RT-20",
            0x0E13: "SH10RT-20",
            0x0E0C: "SH5.0RT-V112",
            0x0E0D: "SH6.0RT-V112",
            0x0E0E: "SH8.0RT-V112",
            0x0E0F: "SH10RT-V112",
            0x0E08: "SH5.0RT-V122",
            0x0E09: "SH6.0RT-V122",
            0x0E0A: "SH8.0RT-V122",
            0x0E0B: "SH10RT-V122",
        },
    ),
    **_models(
        FAMILY_T,
        None,
        {
            0x0E20: "SH5T",
            0x0E21: "SH6T",
            0x0E22: "SH8T",
            0x0E23: "SH10T",
            0x0E24: "SH12T",
            0x0E25: "SH15T",
            0x0E26: "SH20T",
            0x0E28: "SH25T",
        },
    ),
    **_models(FAMILY_MG, None, {0x0D27: "MG5RL", 0x0D28: "MG6RL"}),
}

STRING_MODELS: Final[dict[int, Model]] = {
    0x2603: Model("SG3.0RS", FAMILY_SG_RS, 2),
    0x2604: Model("SG3.6RS", FAMILY_SG_RS, 2),
    0x2605: Model("SG4.0RS", FAMILY_SG_RS, 2),
    0x2606: Model("SG5.0RS", FAMILY_SG_RS, 2),
    0x2607: Model("SG6.0RS", FAMILY_SG_RS, 2),
    0x2608: Model("SG8.0RS", FAMILY_SG_RS, 3),
    0x2609: Model("SG10RS", FAMILY_SG_RS, 3),
    0x243D: Model("SG3.0RT", FAMILY_SG_RT, 2),
    0x243E: Model("SG4.0RT", FAMILY_SG_RT, 2),
    0x2430: Model("SG5.0RT", FAMILY_SG_RT, 2),
    0x2431: Model("SG6.0RT", FAMILY_SG_RT, 2),
    0x243C: Model("SG7.0RT", FAMILY_SG_RT, 2),
    0x2432: Model("SG8.0RT", FAMILY_SG_RT, 2),
    0x2433: Model("SG10RT", FAMILY_SG_RT, 2),
    0x2434: Model("SG12RT", FAMILY_SG_RT, 2),
    0x2435: Model("SG15RT", FAMILY_SG_RT, 2),
    0x2437: Model("SG20RT", FAMILY_SG_RT, 2),
    0x0026: Model("SG10KTL", FAMILY_SG_KTL, 2),
    0x0029: Model("SG12KTL", FAMILY_SG_KTL, 2),
    0x0028: Model("SG15KTL", FAMILY_SG_KTL, 2),
    0x002A: Model("SG20KTL", FAMILY_SG_KTL, 2),
    0x0027: Model("SG30KTL", FAMILY_SG_KTL, 2),
    0x002D: Model("SG36KTL", FAMILY_SG_KTL, 2),
    0x002F: Model("SG40KTL", FAMILY_SG_KTL, 2),
    0x010F: Model("SG60KTL", FAMILY_SG_KTL, 1),
    0x0138: Model("SG80KTL", FAMILY_SG_KTL, 1),
    0x0141: Model("SG30KTL-M", FAMILY_SG_KTL, 3),
    0x0135: Model("SG40KTL-M", FAMILY_SG_KTL, 3),
    0x011B: Model("SG50KTL-M", FAMILY_SG_KTL, 4),
    0x0131: Model("SG60KTL-M", FAMILY_SG_KTL, 4),
    0x2C10: Model("SG30CX", FAMILY_SG_CX, 3),
    0x2C00: Model("SG33CX", FAMILY_SG_CX, 3),
    0x2C01: Model("SG40CX", FAMILY_SG_CX, 4),
    0x2C02: Model("SG50CX", FAMILY_SG_CX, 5),
    0x2C22: Model("SG75CX", FAMILY_SG_CX, 9),
    0x2C12: Model("SG100CX", FAMILY_SG_CX, 12),
    0x2C06: Model("SG110CX", FAMILY_SG_CX, 9),
    0x2C0C: Model("SG250HX", FAMILY_SG_HX, 12),
    0x2C26: Model("SG320HX", FAMILY_SG_HX, 12),
    0x2C27: Model("SG350HX", FAMILY_SG_HX, 12),
}

WALLBOX_MODELS: Final[dict[int, str]] = {
    0x3F80: "AC22E-01",
    0x20DA: "AC011E-01",
    0x20ED: "AC007-00",
}

HOME_MANAGER_CODE: Final = 0x072A
HOME_MANAGER_NAME: Final = "iHomeManager"

#: Every Sungrow AC wallbox's model name starts like this.
WALLBOX_NAME_PREFIX: Final = "AC"


def inverter_kind(code: int) -> str:
    """Return ``HYBRID`` or ``STRING`` for an inverter's device type code."""
    if code in HYBRID_MODELS:
        return HYBRID
    if code in STRING_MODELS:
        return STRING
    # Hybrid codes live in 0x0Dxx and 0x0Exx; everything else is a string inverter.
    return HYBRID if 0x0D00 <= code <= 0x0EFF else STRING


def inverter_model(code: int) -> Model:
    """Return the model for an inverter's device type code."""
    if (model := HYBRID_MODELS.get(code) or STRING_MODELS.get(code)) is not None:
        return model
    kind = "hybrid" if inverter_kind(code) == HYBRID else "string"
    return Model(f"Sungrow {kind} inverter (type 0x{code:04X})")


def is_valid_code(code: int | None) -> bool:
    """Return False for codes that mean "nobody here" (0 and 0xFFFF)."""
    return code is not None and code not in (0, 0xFFFF)


@dataclass(frozen=True, slots=True)
class Identity:
    """What a device told about itself when it was set up."""

    kind: str
    unit: int
    model: str
    code: int | None = None
    family: str = ""
    serial: str | None = None
    firmware: str | None = None
    #: Number of MPP trackers, where the model table knows it.
    mppt: int | None = None
    #: 1 or 3, where the device says so (or its family is known).
    phases: int | None = None
    #: Nominal output in watts.
    rated_power: int | None = None


def phases_from_output_type(output_type: int | None, family: str = "") -> int | None:
    """Return the phase count from register 5002 (0 single phase, 1 and 2 three phase)."""
    if output_type == 0:
        return 1
    if output_type in (1, 2):
        return 3
    if family in SINGLE_PHASE_FAMILIES:
        return 1
    return 3 if family else None
