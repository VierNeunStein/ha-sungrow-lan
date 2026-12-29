# Contributing

Reports from other models are the most valuable contribution: a model that works, one
that shows wrong values, or one that is not recognised. Please open an issue and attach
the diagnostics file (device page, **Download diagnostics**). It contains what the
device answered, without its address and serial number.

## Read-only stays read-only

This integration never writes to a device. Pull requests that add Modbus write
requests, or entities and actions that change settings, will not be merged.

## Layout of the code

Everything in `custom_components/sungrow_lan`:

| File | Purpose |
|---|---|
| `modbus.py` | The Modbus TCP client. Knows only the read functions 3 and 4. |
| `registers.py` | Register rows (`Reg`), computed rows (`Calc`) and decoding. |
| `profiles/` | One register table per kind of device: `hybrid.py`, `string.py`, `wallbox.py`, `home_manager.py`. |
| `models.py` | Device type codes, model names and families. |
| `planner.py` | Groups registers into read blocks. |
| `guards.py` | Protection of energy counters against glitches. |
| `meter.py` | Estimated reading of the electricity meter. |
| `device.py` | Identifies a device and polls it. |
| `dashboard.py`, `frontend/` | The dashboard: a strategy and two cards, plain JavaScript without a build step. |
| the rest | Home Assistant: config flow, coordinator, entities, diagnostics, translations. |

The files up to `device.py` do not import Home Assistant, so they can be tested
without it.

## Adding a model

1. Add its device type code to `HYBRID_MODELS` or `STRING_MODELS` in `models.py`,
   with its family and number of MPP trackers.
2. Add the model to the tables in `README.md` and `README.de.md`.

## Adding a value

1. Add a row to the profile in `profiles/`. Keys are part of the unique ids and must
   not be renamed later.
2. Add its name (and the names of its states, for an enum) to
   `translations/en.json` and `translations/de.json`, and an icon to `icons.json` if
   the device class has none.
3. Run the tests.

## Tests

```bash
# Protocol, registers, guards and resources: no packages needed
python -m unittest discover -s tests -t .

# The dashboard (Node.js 22 or later): no packages needed
node --test tests/*.test.mjs

# Inside Home Assistant (Linux or macOS)
pip install -r requirements_test.txt
python -m pytest tests_ha
```

`ruff check .` and `ruff format .` keep the style.
