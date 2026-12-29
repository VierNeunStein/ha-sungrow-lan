# Sungrow LAN for Home Assistant

[![Validate](https://github.com/VierNeunStein/ha-sungrow-lan/actions/workflows/validate.yml/badge.svg)](https://github.com/VierNeunStein/ha-sungrow-lan/actions/workflows/validate.yml)
[![HACS Default](https://img.shields.io/badge/HACS-Default-41BDF5.svg)](https://github.com/hacs/default)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**Deutsch:** [README.de.md](README.de.md)

A local, **read-only** Home Assistant integration for Sungrow hybrid and string
inverters, the batteries connected to them, Sungrow AC wallboxes and the Sungrow
iHomeManager. It talks Modbus TCP directly to the inverter's WiNet-S dongle (or its
LAN port), to the wallbox and to the iHomeManager. No cloud, no iSolarCloud account,
no YAML.

- **Read-only by design.** The integration only sends Modbus *read* requests
  (function codes 3 and 4). It has no switches, numbers, selects, buttons or
  actions, so it cannot change a setting of your system, not even by accident.
- **Finds out by itself what you have.** The model is read from the device type
  register; which parts answer (battery, grid meter, number of MPP trackers,
  phases, wallbox) is detected from the device's own answers.
- **Gentle with the WiNet-S.** One connection per device, values read in blocks,
  a pause between requests, and a growing waiting time when the device does not
  answer.
- **Clean energy sensors** for the energy dashboard, protected against the glitches
  WiNet-S dongles are known for (all-zero answers, counters that jump or drop).

## Supported devices

| Kind | Models |
|---|---|
| Hybrid inverters | SH-RS (SH3.0RS – SH10RS), SH-RT (SH5.0RT – SH10RT, also -20, -V112, -V122), SH-T (SH5T – SH25T), SH-K (SH3K6, SH4K6, SH5K-20, SH5K-V13, -30 models), MG5RL, MG6RL |
| String inverters | SG-RS (SG3.0RS – SG10RS), SG-RT (SG3.0RT – SG20RT), SG-KTL / SG-KTL-M, SG-CX (SG30CX – SG110CX), SG-HX (SG250HX – SG350HX) |
| Batteries | Every battery connected to a hybrid inverter (for example SBR, SBH); its values are read through the inverter |
| Wallboxes | AC011E-01, AC22E-01, AC007-00: behind the inverter's WiNet-S or at their own address |
| Energy manager | iHomeManager |

A hybrid inverter with an unknown type code in the Sungrow hybrid range is still
added, as "Sungrow hybrid inverter (type 0x…)". Please open an issue with its
diagnostics so it can get its proper name.

In daily use since December 2026 on a real SH10RT-20 with a WiNet-S2 dongle, a battery
and an iHomeManager. All other models are tested against simulated devices
built from the published register maps; the hybrid model list is the same as in the
widely used community YAML package. Reports from other models are very welcome.

## Before you start: connect the devices

The integration reads the devices over your home network, so each one you want to add
needs an address there that Home Assistant can reach.

**Use a LAN cable.** A WiNet-S dongle may also answer over Wi-Fi, depending on its
firmware, but that is slower and less reliable. If values are missing or the connection
drops, try a cable first.

| Device | Where the cable goes |
|---|---|
| Inverter | The inverter's own LAN port if it has one, otherwise the LAN port of the WiNet-S dongle. The two can have different addresses. |
| iHomeManager | Its LAN port. Modbus must also be [switched on by an installer](#ihomemanager-an-installer-has-to-switch-on-modbus). |
| Wallbox | Its own network connection, or none if it is read through the inverter. |

- **Same network:** connect the devices to the same router or switch as Home Assistant.
  A guest network or a separate VLAN usually blocks the connection.
- **Fixed address:** let your router always give each device the same IP address (DHCP
  reservation). Otherwise the integration may lose the device when the address changes.
- **One program per dongle:** see [Good to know](#good-to-know).
- **Keep it local:** never forward the Modbus ports to the internet. Modbus TCP has no
  password.
- **Leave the wiring to a professional:** if a cover of the inverter, the iHomeManager or
  the wallbox has to be opened to connect the cable, ask your installer. There can be
  dangerous voltage behind it.

### iHomeManager: an installer has to switch on Modbus

The network cable alone is not enough. The Modbus server of the iHomeManager has to be
switched on in its settings, and that needs **installer access** in iSolarCloud. With a
normal owner account you usually cannot do it. Your installer, or their support, can do
it remotely. Ask them for this:

> Please switch on the Modbus TCP server (forwarding channel) of my iHomeManager for my
> local network, **without SSL**, on port 503 or 504, and tell me the port.

- **Why not port 502?** The iHomeManager often uses it, encrypted (SSL), for its link to
  the inverter. The integration needs an unencrypted port.
- **One connection per port:** if another program reads the iHomeManager too, ask for
  both ports and use one for each program.
- **Not switched on yet?** Then the iHomeManager accepts the connection and closes it
  again at once, and the integration shows *No answer from the device*.

## Installation

### Marketplace (Home Assistant 2026.11 and later) or HACS

1. Open **Settings → Marketplace**, or **HACS** on Home Assistant 2026.10 and older.
2. Search for **Sungrow LAN** and install it.
3. Restart Home Assistant.

### Manually

Copy `custom_components/sungrow_lan` into the `custom_components` folder of your
Home Assistant configuration and restart Home Assistant.

## Setup

**Settings → Devices & services → Add integration → Sungrow LAN**, then choose what
to add:

| Device | Address | Port | Unit ID |
|---|---|---|---|
| Inverter | the WiNet-S dongle or the inverter's LAN port | 502 | 1 |
| iHomeManager | the iHomeManager | 503 or 504 (without SSL) | 247 |
| Wallbox on its own | the wallbox | 516 (TLS) | 248 |

- **Wallbox behind the inverter:** tick *Look for a Sungrow wallbox connected to the
  inverter* when you add the inverter. The wallbox is then read through the same
  connection (units 3, 2 and 4 are tried) and shown as a device connected via the
  inverter.
- **iHomeManager:** an installer has to
  [switch on its Modbus server](#ihomemanager-an-installer-has-to-switch-on-modbus)
  first. Enter the unencrypted port you were given, usually 503 or 504. Its protocol asks
  for one second between two requests, so one read of it takes about seven seconds.
- **Options:** how often the devices are read, 10 to 300 seconds (default 15), and the
  [reading of your electricity meter](#electricity-meter-reading-estimated).
- **Reconfigure:** the address of a device can be changed later; the integration
  checks that the same device answers there.

## Energy dashboard

| Energy dashboard | Sensor |
|---|---|
| Solar production | *PV generation total* |
| Grid consumption | *Grid import total* |
| Return to grid | *Grid export total* |
| Battery: energy going in | *Battery charged total* |
| Battery: energy coming out | *Battery discharged total* |
| Individual device (wallbox) | *Charged energy total* of the wallbox |

All of them are `kWh` sensors with the state class `total_increasing`. A lifetime
counter never goes backwards: a reading that drops or jumps implausibly is ignored
until it repeats, and the last value survives a restart.

Power sensors use the signs of Home Assistant's energy dashboard:

- *Grid power*: positive while importing, negative while exporting;
- *Battery power*: positive while discharging, negative while charging;
- *Grid import power* / *Grid export power* and *Battery charging power* / *Battery
  discharging power* are the same values split into two sensors that are never
  negative.

**Who owns the grid meter?** Without an iHomeManager (the usual case) the grid meter
is connected to the inverter, and the inverter gets the grid entities. When an
iHomeManager manages your system, the grid meter belongs to it, and the inverter
reports no grid values. The inverter then gets
no grid entities; add the iHomeManager and take the grid values from there. The
iHomeManager's grid power is taken as positive while importing, as in other
projects; please report it if your values have the opposite sign.

**House consumption total.** The iHomeManager counts no energy for the house, so it
gets a *House consumption total* that balances its grid counters with the counters of
the inverters you added as well: PV + grid import + battery discharge -
battery charge - grid export, as the energy dashboard does. The counters started at different times,
so the number itself means little; what it grows by is the house's use (in a
statistic card with the change per day, for example). It reads nothing extra from the
devices, and it has no value while an inverter does not answer.

## Dashboard

![Dashboard with energy flow, today's energy, estimated meter reading, battery and wallbox (simulated devices)](images/dashboard-en.png)

The integration brings its own dashboard: the energy flow right now, today's energy, the
[estimated meter reading](#electricity-meter-reading-estimated), battery and wallbox, a
history view, and a view with every value of every device. It finds the entities itself,
shows only the parts you have, and changes nothing on your system.

1. Open **Settings → Dashboards → Add dashboard** and choose **Sungrow LAN**.
2. If your Home Assistant version does not offer it there, add an empty dashboard, open
   it, choose **Edit → ⋮ → Raw configuration editor** and enter:

   ```yaml
   strategy:
     type: custom:sungrow-lan
   ```

After an update of the integration, or when a device was added, reload the page in the
browser. The two cards can also be used in your own dashboards:
`custom:sungrow-lan-flow-card` and `custom:sungrow-lan-meter-card`, both without options.

## Electricity meter reading (estimated)

Enter once what your electricity meter shows, and the integration counts on from
there: **Settings → Devices & services → Sungrow LAN → Configure → Enter meter
reading**. You can enter grid import (usually 1.8.0 on the display) and, with a
two-way meter, grid export (2.8.0). Each one you enter becomes a sensor: *Grid import
meter reading (estimated)* and *Grid export meter reading (estimated)*. With an
iHomeManager, enter the reading in the iHomeManager's options, as the grid meter
belongs to it.

> **For your information only, not for billing.** The value is not a reading of the
> utility's meter. It is calculated from the one reading you entered and the counters of
> your Sungrow system. Do not use it for billing, neither with your supplier or grid
> operator nor with tenants, neighbours or an employer. Always read the meter itself
> for that. In Germany, section 33 of the Measurement and Verification Act
> ([MessEG](https://www.gesetze-im-internet.de/messeg/__33.html)) only allows measured
> values in commercial or official dealings that come from a measuring instrument used
> as intended; other countries have their own rules. This is not legal advice.

- **It drifts.** Sungrow's grid meter and the utility's meter have different
  tolerances. Compare them now and then and enter the current reading again.
- Energy used while Home Assistant was off is included, as the device keeps counting.
- **For the energy dashboard use *Grid import total* and *Grid export total*.** A
  corrected reading would appear there as energy used or fed in.
- Enter a new reading after your electricity meter or the Sungrow device was replaced.
- The reading stays in Home Assistant. It is not sent to the device or anywhere else,
  but it is part of the diagnostics file if you download one.

## Read-only: what that means

- The Modbus client in this integration only knows the two read functions; a request
  with any other function code is refused by the code itself, and the tests check
  that nothing else is ever sent.
- Settings such as the EMS mode, the state-of-charge limits or the export limit are
  shown as sensors (some of them as diagnostic entities). They can be used in
  automations and dashboards, but not changed.
- Controlling the system (forced charging, export limits, starting a charge) is
  deliberately not part of this integration.

## Good to know

- **Only a few connections.** WiNet-S dongles accept only a few Modbus TCP
  connections at the same time, and an iHomeManager or other tools may already use
  some of them. When a second program reads the same dongle, the dongle often drops
  one of the connections. So read each dongle with one program only: replace the
  other integration or YAML package, or put a Modbus TCP proxy in between that sends
  all requests over a single connection.
- **Parts that show up later** (a battery after a firmware update, a third MPP
  tracker that only answers in daylight) get their entities automatically: the
  entry reloads itself.
- **Values that are not there** (no battery, no meter) get no entities at all,
  instead of entities that always show zero.
- **Diagnostics:** on the device page, **Download diagnostics** gives what the device
  answered, without its address and serial number. Please attach it to issues.
- **Debug log:** add `custom_components.sungrow_lan: debug` to the `logger`
  configuration, or use **Enable debug logging** on the integration's page.

## Troubleshooting

| Message | Meaning |
|---|---|
| *No answer from the device* | Wrong address or port, Modbus not switched on (iHomeManager: only your installer can switch it on), or the device accepts no further connection (see above). |
| *Something answered, but not the expected Sungrow device* | Check the unit ID and the kind of device you picked. |
| *No Sungrow wallbox answered behind the inverter* | No wallbox at units 3, 2 or 4; untick the option to add the inverter alone. |
| *A different device answers at …* | The address now belongs to another device (a new DHCP lease, for example): change it with **Reconfigure**. |
| *Waiting … seconds before the next attempt* | The device did not answer; the integration waits a little longer after each failed attempt (up to 90 seconds). |

## Credits and sources

The code of this integration was written from scratch; no code was copied from other
projects. Register addresses, scale factors and the behaviour of the WiNet-S were
cross-checked against these projects, many thanks to their authors:

- [mkaiser/Sungrow-SHx-Inverter-Modbus-Home-Assistant](https://github.com/mkaiser/Sungrow-SHx-Inverter-Modbus-Home-Assistant)
  (MIT): the YAML package for hybrid and string inverters, and the register library
  and notes about WiNet-S behaviour in its `proper-ha-integration` branch.
- [Louisbertelsmann/Sungrow-Wallbox-Modbus-HomeAssistant](https://github.com/Louisbertelsmann/Sungrow-Wallbox-Modbus-HomeAssistant),
  based on [SunnyCrockett/Sungrow-Wallbox-Modbus-HomeAssistant](https://github.com/SunnyCrockett/Sungrow-Wallbox-Modbus-HomeAssistant):
  the wallbox registers (only the register facts were used).
- [Maximo101/sungrow_ems](https://github.com/Maximo101/sungrow_ems) (MIT): the
  iHomeManager registers.
- [TCzerny/ha-modbus-manager](https://github.com/TCzerny/ha-modbus-manager) (MIT) and
  the Sungrow templates of [evcc](https://github.com/evcc-io/evcc) (MIT): further
  cross-checks.

## Disclaimer

This project is not affiliated with, endorsed by or supported by Sungrow. "Sungrow",
"iSolarCloud" and "WiNet" are trademarks of their owner. Use at your own risk.

## License

[MIT](LICENSE)
