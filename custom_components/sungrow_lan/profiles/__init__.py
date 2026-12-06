"""Register tables for each kind of Sungrow device."""

from __future__ import annotations

from typing import Final

from ..models import HOME_MANAGER, HYBRID, STRING, WALLBOX
from . import home_manager, hybrid, string, wallbox
from .common import Profile

PROFILES: Final[dict[str, Profile]] = {
    HYBRID: hybrid.PROFILE,
    STRING: string.PROFILE,
    WALLBOX: wallbox.PROFILE,
    HOME_MANAGER: home_manager.PROFILE,
}

__all__ = ["PROFILES", "Profile"]
