"""Constants for the Sungrow LAN integration."""

from __future__ import annotations

from typing import Final

from .device import INVERTER
from .models import HOME_MANAGER, WALLBOX

DOMAIN: Final = "sungrow_lan"
MANUFACTURER: Final = "Sungrow"

# Config entry data.
CONF_DEVICE_TYPE: Final = "device_type"
CONF_UNIT_ID: Final = "unit_id"
CONF_TLS: Final = "tls"
#: Unit of a wallbox behind the inverter's WiNet-S dongle (0: none).
CONF_WALLBOX_UNIT: Final = "wallbox_unit"
#: Config flow field: look for such a wallbox.
CONF_SEARCH_WALLBOX: Final = "search_wallbox"

DEVICE_TYPES: Final = (INVERTER, HOME_MANAGER, WALLBOX)

#: The iHomeManager's port 502 is often encrypted (it uses it for its link to
#: the inverter); its plain Modbus ports are usually 503 and 504.
DEFAULT_PORTS: Final = {INVERTER: 502, HOME_MANAGER: 503, WALLBOX: 516}
DEFAULT_UNITS: Final = {INVERTER: 1, HOME_MANAGER: 247, WALLBOX: 248}

# Options.
DEFAULT_SCAN_INTERVAL: Final = 15
MIN_SCAN_INTERVAL: Final = 10
MAX_SCAN_INTERVAL: Final = 300

#: Pause between two requests on the same connection, in seconds.
REQUEST_DELAY: Final = 0.05
#: The iHomeManager's protocol asks for at least one second between requests.
REQUEST_DELAYS: Final = {HOME_MANAGER: 1.0}
#: Seconds to wait for an answer, and for a connection.
REQUEST_TIMEOUT: Final = 5.0
CONNECT_TIMEOUT: Final = 5.0
#: Seconds to wait before the next attempt after failures in a row. A Sungrow
#: needs a quiet pause to accept a new session after a reconnect storm.
RETRY_BACKOFF: Final = (0, 5, 20, 45, 90)

# Slots of the devices behind one config entry.
SLOT_MAIN: Final = "main"
SLOT_WALLBOX: Final = "wallbox"
