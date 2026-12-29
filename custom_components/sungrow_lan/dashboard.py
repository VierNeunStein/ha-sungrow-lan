"""Serves the dashboard (``frontend/sungrow-lan.js``) to the browser."""

from __future__ import annotations

from pathlib import Path
from typing import Final

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration

from .const import DOMAIN

SCRIPT_URL: Final = f"/{DOMAIN}/sungrow-lan.js"
SCRIPT_PATH: Final = Path(__file__).parent / "frontend" / "sungrow-lan.js"


async def async_register_dashboard(hass: HomeAssistant) -> None:
    """Let the browser load the dashboard and its cards. Nothing to do without the frontend."""
    if "frontend" not in hass.config.components:
        return
    integration = await async_get_integration(hass, DOMAIN)
    await hass.http.async_register_static_paths([StaticPathConfig(SCRIPT_URL, str(SCRIPT_PATH), cache_headers=True)])
    # The version makes browsers load the file anew after an update.
    add_extra_js_url(hass, f"{SCRIPT_URL}?v={integration.version}")
