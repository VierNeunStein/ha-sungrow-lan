# Changelog

## 1.0.3 (2027-01-01)

### Fixed

- If a device stops in the middle of an answer, the connection is opened again at once. Before,
  the rest of that answer could disturb the next read.

## 1.0.2 (2026-12-29)

### Fixed

- A connection that the device closes now and then, such as shortly after a restart of
  Home Assistant, is opened again at once and the read is repeated. The entities no longer
  become unavailable until the next update. This happens at most once a minute; a device
  that stays away is reported as before.

## 1.0.1 (2026-12-29)

### Added

- Estimated reading of the electricity meter: enter what the meter shows in the options
  (grid import, grid export), and a sensor counts on from there. For information only,
  not for billing.
- Dashboard: energy flow, today's energy, the estimated meter reading, battery, wallbox,
  history and all values of every device. It is offered under **Add dashboard** and finds
  the entities itself.

### Changed

- The options start with a menu: update interval or meter reading.

## 0.1.0 (2026-12-15)

First version.

### Added

- Read-only Modbus TCP client (function codes 3 and 4 only), one connection per
  config entry, read pacing and back-off.
- Hybrid inverters (SH-RS, SH-RT, SH-T, SH-K, MG-RL) and string inverters (SG-RS,
  SG-RT, SG-KTL, SG-CX, SG-HX), detected by their device type code, with battery,
  grid meter, MPP trackers and phases detected from the device's answers.
- Sungrow AC wallboxes, behind the inverter's WiNet-S or at their own address (TLS).
- iHomeManager, on an unencrypted port (503 by default) with one second between
  requests; a wallbox managed by it gets entities only once it shows itself.
- Energy sensors for the energy dashboard with protection against glitches and
  restore after restarts.
- Energy stored in the battery (level times capacity) and the PV energy used
  directly in the house, also when an iHomeManager owns the grid meter.
- House consumption total on the iHomeManager: its grid counters balanced with the
  PV and battery counters of the inverter entries, as the energy dashboard does.
- Parts that only show themselves now and then (a wallbox behind the iHomeManager
  without a car, an MPP tracker at night) keep their entities across restarts.
- Config flow with model detection, reconfigure flow, options (scan interval),
  diagnostics, English and German translations.
