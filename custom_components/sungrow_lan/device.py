"""One Sungrow device behind a connection: find out what it is, poll it, keep its values.

No Home Assistant imports, so it can be tested on its own. The coordinator
calls :func:`async_identify` once and :meth:`SungrowDevice.async_poll` on
every update.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date
import logging
from typing import Any, Final, Protocol

from .guards import LIFETIME_CEILING_KWH, CounterGuard, unit_factor
from .modbus import ModbusConnectionError, ModbusError, ModbusExceptionResponse
from .models import (
    HOME_MANAGER,
    HOME_MANAGER_CODE,
    HOME_MANAGER_NAME,
    HYBRID,
    WALLBOX,
    WALLBOX_MODELS,
    WALLBOX_NAME_PREFIX,
    Identity,
    inverter_kind,
    inverter_model,
    is_valid_code,
    phases_from_output_type,
)
from .planner import Block, plan, split
from .profiles import PROFILES, Profile
from .registers import FUNCTION_CODE, Counter, Reg, decode

_LOGGER = logging.getLogger(__name__)

# What the user picks in the config flow.
INVERTER: Final = "inverter"

#: Polls a value keeps its last reading while its block cannot be read; a device
#: that answers no block at all for longer counts as gone.
STALE_POLLS: Final = 3
#: Polls an all-zero answer is not believed (a busy WiNet-S answers zeros).
ZERO_HOLD_POLLS: Final = 2
#: Only blocks of at least this many registers are checked for that.
ZERO_BLOCK_MIN: Final = 4
#: Units a WiNet-S gives a wallbox behind the inverter, most common first.
WALLBOX_UNITS: Final = (3, 2, 4)


class RegisterReader(Protocol):
    """What the device needs from a Modbus client."""

    async def read_registers(self, unit: int, function: int, address: int, count: int) -> list[int]:
        """Read registers (protocol address, 0-based)."""


class DeviceNotFound(Exception):
    """Something answered, but not the expected Sungrow device."""


async def read_block(client: RegisterReader, unit: int, block: Block) -> tuple[list[tuple[Block, list[int]]], set[str]]:
    """Read a block; when the device refuses it, halve it until the refused values are found.

    Returns the blocks that answered with their words, and the keys of the
    values the device does not have.
    """
    try:
        words = await client.read_registers(unit, FUNCTION_CODE[block.table], block.start - 1, block.count)
    except ModbusExceptionResponse as err:
        if not err.is_refusal:
            raise
        if len(block.regs) == 1:
            return [], {block.regs[0].key}
        answered: list[tuple[Block, list[int]]] = []
        refused: set[str] = set()
        for half in split(block):
            half_answered, half_refused = await read_block(client, unit, half)
            answered += half_answered
            refused |= half_refused
        return answered, refused
    return [(block, words)], set()


async def _read_identity(client: RegisterReader, unit: int, regs: Iterable[Reg], essential: str) -> dict[str, Any]:
    """Read identity values; only the block with the essential value must answer."""
    values: dict[str, Any] = {}
    for block in plan(regs):
        try:
            answered, _refused = await read_block(client, unit, block)
        except ModbusError:
            if any(reg.key == essential for reg in block.regs):
                raise
            _LOGGER.debug("Unit %s did not answer the optional block at %s", unit, block.start)
            continue
        for answered_block, words in answered:
            for reg in answered_block.regs:
                values[reg.key] = decode(reg, answered_block.words_for(reg, words))
    return values


def _identity_rows(kind: str) -> list[Reg]:
    return [reg for reg in PROFILES[kind].registers if reg.once]


async def async_identify(client: RegisterReader, device_type: str, unit: int) -> tuple[Identity, dict[str, Any]]:
    """Find out which device answers at ``unit``.

    ``device_type`` is what the user picked: ``inverter``, ``wallbox`` or
    ``home_manager``. Raises :class:`DeviceNotFound` when something else
    answers, and the client's errors when nothing answers.
    """
    if device_type == INVERTER:
        return await _identify_inverter(client, unit)
    if device_type == WALLBOX:
        return await _identify_wallbox(client, unit)
    if device_type == HOME_MANAGER:
        return await _identify_home_manager(client, unit)
    raise ValueError(f"Unknown device type {device_type}")


async def _identify_inverter(client: RegisterReader, unit: int) -> tuple[Identity, dict[str, Any]]:
    # Hybrid and string inverters share the identity block.
    values = await _read_identity(client, unit, _identity_rows(HYBRID), "device_type_code")
    code = values.get("device_type_code")
    if not is_valid_code(code):
        raise DeviceNotFound(f"No inverter at unit {unit} (device type code {code})")
    model = inverter_model(code)
    identity = Identity(
        kind=inverter_kind(code),
        unit=unit,
        model=model.name,
        code=code,
        family=model.family,
        serial=values.get("serial"),
        firmware=values.get("arm_firmware"),
        mppt=model.mppt,
        phases=phases_from_output_type(values.get("output_type"), model.family),
        rated_power=values.get("nominal_power"),
    )
    return identity, values


async def _identify_wallbox(client: RegisterReader, unit: int) -> tuple[Identity, dict[str, Any]]:
    values = await _read_identity(client, unit, _identity_rows(WALLBOX), "model_name")
    name = values.get("model_name")
    # A gateway answers zeros for a unit it does not forward; only a real model name counts.
    if not name or not name.startswith(WALLBOX_NAME_PREFIX):
        raise DeviceNotFound(f"No Sungrow wallbox at unit {unit} (model name {name!r})")
    code = values.get("device_type_code")
    phase_count = values.get("phase_count")
    identity = Identity(
        kind=WALLBOX,
        unit=unit,
        model=WALLBOX_MODELS.get(code, name) if code is not None else name,
        code=code,
        serial=values.get("serial"),
        firmware=values.get("firmware"),
        phases=phase_count if phase_count in (1, 3) else None,
    )
    return identity, values


async def _identify_home_manager(client: RegisterReader, unit: int) -> tuple[Identity, dict[str, Any]]:
    values = await _read_identity(client, unit, _identity_rows(HOME_MANAGER), "device_type_code")
    code = values.get("device_type_code")
    if code != HOME_MANAGER_CODE:
        raise DeviceNotFound(f"No iHomeManager at unit {unit} (device type code {code})")
    identity = Identity(
        kind=HOME_MANAGER,
        unit=unit,
        model=HOME_MANAGER_NAME,
        code=code,
        firmware=values.get("software_version"),
        phases=phases_from_output_type(values.get("output_type")),
    )
    return identity, values


async def async_find_wallbox(
    client: RegisterReader, units: Iterable[int] = WALLBOX_UNITS
) -> tuple[Identity, dict[str, Any]] | None:
    """Look for a wallbox behind an inverter's WiNet-S; return None if there is none."""
    for unit in units:
        try:
            return await _identify_wallbox(client, unit)
        except (DeviceNotFound, ModbusError) as err:
            _LOGGER.debug("No wallbox at unit %s: %s", unit, err)
    return None


def block_id(block: Block) -> str:
    """Return a readable name for a block, as used in the diagnostics."""
    return f"{block.table}:{block.start}+{block.count}"


class SungrowDevice:
    """Poll one device and keep its values."""

    def __init__(self, client: RegisterReader, identity: Identity, values: Mapping[str, Any] | None = None) -> None:
        """Set up polling for a device that was identified before."""
        self.client = client
        self.identity = identity
        self.profile: Profile = PROFILES[identity.kind]
        self.values: dict[str, Any] = dict(values or {})
        self.refused: set[str] = set()
        self.capabilities: frozenset[str] = frozenset()
        self.raw: dict[str, list[int]] = {}
        self.polls = 0
        self._poll_rows = [reg for reg in self.profile.registers if not reg.once]
        self._blocks = plan(self._poll_rows)
        self._guards = self._make_guards()
        self._ages: dict[str, int] = {}
        self._zero_answers: dict[str, int] = {}
        self._block_had_data: dict[str, bool] = {}
        self._silent_polls = 0

    @property
    def unit(self) -> int:
        """Return the Modbus unit id."""
        return self.identity.unit

    @property
    def blocks(self) -> list[Block]:
        """Return the blocks read on every poll."""
        return list(self._blocks)

    def _make_guards(self) -> dict[str, CounterGuard]:
        max_kw = self.profile.max_rate_kw
        if self.identity.rated_power:
            max_kw = max(max_kw, self.identity.rated_power / 1000 * 2)
        guards = {}
        for field in self.profile.fields:
            if field.counter is None:
                continue
            factor = unit_factor(field.unit)
            if field.counter is Counter.LIFETIME:
                ceiling = max(LIFETIME_CEILING_KWH, max_kw * 25_000) * factor
            else:
                ceiling = max_kw * 24 * factor
            guards[field.key] = CounterGuard(field.counter, max_rate=max_kw * factor, ceiling=ceiling)
        return guards

    @property
    def counters(self) -> dict[str, CounterGuard]:
        """Return the guards of the energy counters, by key."""
        return self._guards

    def seed_counter(self, key: str, value: float | None, day: date | None) -> None:
        """Give a counter's guard the value Home Assistant restored after a restart."""
        if (guard := self._guards.get(key)) is not None:
            self.values[key] = guard.seed(value, day)

    def probe(self) -> frozenset[str]:
        """Return the capabilities the current values show."""
        return self.profile.probe(self.values, self.identity)

    def live_counter(self, key: str) -> float | None:
        """Return a counter, or None while the device does not count it.

        An inverter whose grid meter belongs to an iHomeManager still answers
        its grid counters, but they stand still. ``capabilities`` may remember
        a meter from before, so this looks at the current values.
        """
        field = next((field for field in self.profile.fields if field.key == key), None)
        if field is None or not field.requires <= self.probe():
            return None
        return self.values.get(key)

    async def async_poll(self, now: float, today: date) -> dict[str, Any]:
        """Read all values once.

        ``now`` is a monotonic time in seconds and ``today`` the local date
        (both for the counter guards). Raises the client's connection errors
        when nothing at all could be read.
        """
        fresh: dict[str, Any] = {}
        blocks: list[Block] = []
        answered_any = False
        failure: ModbusError | None = None
        pending = list(self._blocks)
        while pending:
            block = pending.pop(0)
            try:
                answered, refused = await read_block(self.client, self.unit, block)
            except ModbusConnectionError:
                if not answered_any:
                    raise
                # Keep what was read; the rest keeps its last values for a while.
                _LOGGER.debug("Connection lost while polling unit %s; keeping the last values", self.unit)
                blocks += [block, *pending]
                break
            except ModbusError as err:
                _LOGGER.debug("Unit %s did not answer block %s: %s", self.unit, block_id(block), err)
                blocks.append(block)
                failure = err
                continue
            answered_any = answered_any or bool(answered)
            if refused:
                _LOGGER.debug("Unit %s does not have %s", self.unit, ", ".join(sorted(refused)))
                self.refused |= refused
            for answered_block, words in answered:
                blocks.append(answered_block)
                if self._hold_zero_answer(answered_block, words):
                    continue
                self.raw[block_id(answered_block)] = words
                for reg in answered_block.regs:
                    fresh[reg.key] = decode(reg, answered_block.words_for(reg, words))
        self._blocks = blocks
        if answered_any or failure is None:
            self._silent_polls = 0
        else:
            # Answers like "gateway target failed" for every block: a short glitch keeps
            # the last values (below), a longer one makes the device unavailable.
            self._silent_polls += 1
            if self._silent_polls > STALE_POLLS:
                raise failure

        values = {key: value for key, value in self.values.items() if key in self._identity_keys}
        for reg in self._poll_rows:
            if reg.key in fresh:
                values[reg.key] = fresh[reg.key]
                self._ages[reg.key] = 0
                continue
            age = self._ages.get(reg.key, STALE_POLLS) + 1
            self._ages[reg.key] = age
            values[reg.key] = self.values.get(reg.key) if age <= STALE_POLLS else None
        for calc in self.profile.calcs:
            try:
                values[calc.key] = calc.func(values)
            except (ArithmeticError, TypeError, ValueError) as err:
                _LOGGER.debug("Could not compute %s: %s", calc.key, err)
                values[calc.key] = None
        for key, guard in self._guards.items():
            values[key] = guard.check(values.get(key), now, today)
        self.values = values
        self.polls += 1
        return values

    @property
    def _identity_keys(self) -> set[str]:
        return {reg.key for reg in self.profile.registers if reg.once}

    def _hold_zero_answer(self, block: Block, words: list[int]) -> bool:
        """Return True if an all-zero answer should not be believed yet."""
        name = block_id(block)
        if len(words) >= ZERO_BLOCK_MIN and not any(words) and self._block_had_data.get(name, False):
            count = self._zero_answers.get(name, 0) + 1
            self._zero_answers[name] = count
            if count <= ZERO_HOLD_POLLS:
                _LOGGER.debug("Unit %s answered only zeros for %s; not believed yet", self.unit, name)
                return True
        self._zero_answers[name] = 0
        self._block_had_data[name] = any(words)
        return False
