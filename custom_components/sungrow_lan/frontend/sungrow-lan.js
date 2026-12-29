/*
 * Dashboard for Sungrow LAN: a dashboard strategy and two cards.
 *
 * Add it under Settings > Dashboards > Add dashboard > Sungrow LAN, or with
 *
 *   strategy:
 *     type: custom:sungrow-lan
 *
 * The entities are found by the integration they belong to and by their
 * translation key, so renamed entities are found as well. It only shows
 * values: nothing here changes a setting or sends anything to a device.
 */

const DOMAIN = "sungrow_lan";
const HOME_MANAGER = "home_manager";
const WALLBOX = "wallbox";
const INVERTER = "inverter";
/** Power below this many watts is shown, but not animated as a flow. */
const IDLE_W = 10;

export const TEXTS = {
  en: {
    overview: "Overview",
    history: "History",
    devices: "Devices",
    live: "Right now",
    today: "Today",
    battery: "Battery",
    wallbox: "Wallbox",
    meter: "Electricity meter",
    power_day: "Power, last 24 hours",
    energy_month: "Energy per day, last 30 days",
    meter_history: "Estimated meter reading, last 12 months",
    solar: "Solar",
    grid: "Grid",
    home: "House",
    importing: "import",
    exporting: "export",
    charging: "charging",
    discharging: "discharging",
    estimated: "estimated",
    today_pv: "Solar",
    today_direct: "Used directly",
    today_import: "Grid import",
    today_export: "Grid export",
    today_self: "Self-consumption",
    today_house: "House",
    short_level: "Charge level",
    short_stored: "Stored",
    short_temperature: "Temperature",
    short_charged: "In today",
    short_discharged: "Out today",
    short_status: "Status",
    short_power: "Power",
    short_session: "Session",
    short_total: "Total",
    short_mode: "Mode",
    meter_import: "Grid import",
    meter_export: "Grid export",
    entered: "Entered on {date}: {value} kWh",
    meter_note:
      "For information only, not for billing: calculated from the reading you entered. Read the meter itself for billing.",
    meter_empty:
      "Enter once what your electricity meter shows, and the estimated reading is counted on here: Configure > Enter meter reading.",
    open_integration: "Open the integration",
    no_entities: "No Sungrow LAN device is set up yet, or its entities are disabled.",
    group_state: "State",
    group_power: "Power",
    group_mppt: "MPP trackers",
    group_phases: "Phases",
    group_battery: "Battery",
    group_energy: "Energy",
    group_settings: "Settings (read-only)",
  },
  de: {
    overview: "Übersicht",
    history: "Verlauf",
    devices: "Geräte",
    live: "Gerade jetzt",
    today: "Heute",
    battery: "Batterie",
    wallbox: "Wallbox",
    meter: "Stromzähler",
    power_day: "Leistung, letzte 24 Stunden",
    energy_month: "Energie pro Tag, letzte 30 Tage",
    meter_history: "Geschätzter Zählerstand, letzte 12 Monate",
    solar: "Solar",
    grid: "Netz",
    home: "Haus",
    importing: "Bezug",
    exporting: "Einspeisung",
    charging: "lädt",
    discharging: "entlädt",
    estimated: "geschätzt",
    today_pv: "Solar",
    today_direct: "Direkt genutzt",
    today_import: "Netzbezug",
    today_export: "Einspeisung",
    today_self: "Eigenverbrauch",
    today_house: "Haus",
    short_level: "Ladestand",
    short_stored: "Gespeichert",
    short_temperature: "Temperatur",
    short_charged: "Heute geladen",
    short_discharged: "Heute entladen",
    short_status: "Status",
    short_power: "Leistung",
    short_session: "Ladevorgang",
    short_total: "Gesamt",
    short_mode: "Modus",
    meter_import: "Netzbezug",
    meter_export: "Einspeisung",
    entered: "Eingetragen am {date}: {value} kWh",
    meter_note:
      "Nur zur Information, nicht zur Abrechnung: berechnet aus dem eingetragenen Stand. Lies für die Abrechnung den Zähler selbst ab.",
    meter_empty:
      "Trag einmal ein, was dein Stromzähler anzeigt, dann wird der geschätzte Stand hier weitergezählt: Konfigurieren > Zählerstand eintragen.",
    open_integration: "Integration öffnen",
    no_entities: "Es ist noch kein Sungrow-LAN-Gerät eingerichtet, oder seine Entitäten sind deaktiviert.",
    group_state: "Zustand",
    group_power: "Leistung",
    group_mppt: "MPP-Tracker",
    group_phases: "Phasen",
    group_battery: "Batterie",
    group_energy: "Energie",
    group_settings: "Einstellungen (nur Anzeige)",
  },
};

const language = (hass) => hass.locale?.language || hass.language || "en";
const texts = (hass) => (language(hass).startsWith("de") ? TEXTS.de : TEXTS.en);

/* ---------- Finding the entities ---------- */

/** Return the Sungrow devices, each with its kind and its entity ids by key. */
export function findDevices(hass) {
  const devices = new Map();
  for (const entity of Object.values(hass.entities || {})) {
    if (entity.platform !== DOMAIN || !entity.translation_key || entity.hidden) continue;
    const id = entity.device_id || "";
    if (!devices.has(id)) {
      const device = hass.devices?.[id];
      devices.set(id, { name: device?.name_by_user || device?.name || "Sungrow", keys: {} });
    }
    devices.get(id).keys[entity.translation_key] = entity.entity_id;
  }
  const has = (keys, ...names) => names.some((name) => name in keys);
  const found = [...devices.values()];
  for (const device of found) {
    if (has(device.keys, "charging_status", "charging_power", "session_energy")) device.kind = WALLBOX;
    else if (has(device.keys, "inverter_power", "connected_devices")) device.kind = HOME_MANAGER;
    else device.kind = INVERTER;
  }
  const order = [INVERTER, HOME_MANAGER, WALLBOX];
  return found.sort((a, b) => order.indexOf(a.kind) - order.indexOf(b.kind) || a.name.localeCompare(b.name));
}

/** Choose which entities stand for the sun, the grid, the house, the battery and the wallbox. */
export function pickEntities(devices) {
  const of = (kind) => devices.filter((device) => device.kind === kind);
  const inverters = of(INVERTER);
  const managers = of(HOME_MANAGER);
  const all = (list, key) => list.map((device) => device.keys[key]).filter(Boolean);
  // The grid meter belongs to the iHomeManager where there is one; an inverter
  // may still have old grid entities that stand still.
  const gridDevice = [...managers, ...inverters].find((device) => device.keys.grid_power);
  const batteryDevices = inverters.filter((device) => device.keys.battery_power);
  const batteries = batteryDevices.length ? batteryDevices : managers.filter((device) => device.keys.battery_power);
  const wallboxes = of(WALLBOX);
  const ownPower = all(wallboxes, "charging_power");
  return {
    inverters,
    gridDevice,
    batteries,
    wallboxes,
    pv: all(inverters, "pv_power"),
    grid: gridDevice ? [gridDevice.keys.grid_power] : [],
    home: gridDevice?.keys.load_power ? [gridDevice.keys.load_power] : [],
    battery: all(batteries, "battery_power"),
    batteryLevel: all(batteries, "battery_level"),
    wallbox: ownPower.length ? ownPower : all(managers, "charger_power").slice(0, 1),
    meters: {
      import: all([...managers, ...inverters], "grid_import_meter_reading")[0],
      export: all([...managers, ...inverters], "grid_export_meter_reading")[0],
    },
  };
}

/* ---------- Reading values ---------- */

const FACTORS = { W: 1, kW: 1e3, MW: 1e6, GW: 1e9, Wh: 1e-3, kWh: 1, MWh: 1e3, GWh: 1e6, "%": 1 };

/** Return the value in W, kWh or %, whatever unit the user chose; null if there is none. */
export function readValue(hass, entityId) {
  const state = hass.states[entityId];
  if (!state || state.state === "" || Number.isNaN(Number(state.state))) return null;
  return Number(state.state) * (FACTORS[state.attributes.unit_of_measurement] ?? 1);
}

/** Return the sum, or null if one of the values is missing: a part of a sum would be wrong. */
export function sumValues(hass, entityIds) {
  if (!entityIds.length) return null;
  const values = entityIds.map((id) => readValue(hass, id));
  return values.includes(null) ? null : values.reduce((a, b) => a + b, 0);
}

function formatPower(hass, watts) {
  if (watts === null) return "–";
  const kilo = Math.abs(watts) >= 1000;
  const number = new Intl.NumberFormat(language(hass), {
    maximumFractionDigits: kilo ? 2 : 0,
    minimumFractionDigits: kilo ? 2 : 0,
  }).format(kilo ? watts / 1000 : watts);
  return `${number} ${kilo ? "kW" : "W"}`;
}

function moreInfo(element, entityId) {
  element.dispatchEvent(new CustomEvent("hass-more-info", { bubbles: true, composed: true, detail: { entityId } }));
}

/* ---------- Energy flow card ---------- */

/** Places on the 400 x 360 drawing. */
const PLACES = { pv: [200, 62], grid: [62, 180], home: [338, 180], battery: [200, 298], wallbox: [338, 298] };
const HUB = [200, 180];
const RADIUS = 46;
const RING = 2 * Math.PI * RADIUS;
const ICONS = {
  pv: "mdi:solar-power-variant",
  grid: "mdi:transmission-tower",
  home: "mdi:home-lightning-bolt",
  battery: "mdi:battery-high",
  wallbox: "mdi:ev-station",
};
const PATHS = {
  pv: `M200 ${62 + RADIUS} V${HUB[1]}`,
  grid: `M${62 + RADIUS} 180 H${HUB[0]}`,
  home: `M${HUB[0]} 180 H${338 - RADIUS}`,
  battery: `M200 ${298 - RADIUS} V${HUB[1]}`,
  wallbox: `M338 ${180 + RADIUS} V${298 - RADIUS}`,
};

/** Return the flows in W. ``home`` is positive into the house, the others positive towards the hub. */
export function readFlows(hass, picked) {
  const flows = {
    pv: sumValues(hass, picked.pv),
    grid: sumValues(hass, picked.grid),
    home: sumValues(hass, picked.home),
    battery: sumValues(hass, picked.battery),
    wallbox: sumValues(hass, picked.wallbox),
  };
  const levels = picked.batteryLevel.map((id) => readValue(hass, id)).filter((level) => level !== null);
  flows.level = levels.length ? levels.reduce((a, b) => a + b, 0) / levels.length : null;
  return flows;
}

const FLOW_STYLE = `
  :host { display: block; height: 100%; }
  ha-card { height: 100%; box-sizing: border-box; padding: 12px; display: flex; align-items: center; justify-content: center;
    --pv: var(--energy-solar-color, #ff9800); --import: var(--energy-grid-consumption-color, #488fc2);
    --export: var(--energy-grid-return-color, #8353d1); --charge: var(--energy-battery-in-color, #f06292);
    --discharge: var(--energy-battery-out-color, #4db6ac); --load: var(--primary-color, #03a9f4); --car: #43a047; }
  .flow { position: relative; width: 100%; max-width: 460px; aspect-ratio: 400 / 360; container-type: inline-size; }
  svg { position: absolute; inset: 0; width: 100%; height: 100%; }
  .line { fill: none; stroke: var(--divider-color, #ccc); stroke-width: 2.5; stroke-linecap: round; }
  .line.active { stroke: var(--color); opacity: .35; }
  .dots { fill: none; stroke: var(--color); stroke-width: 7; stroke-linecap: round; stroke-dasharray: 0 26; opacity: 0; }
  .dots.active { opacity: 1; animation: flow var(--speed, 2s) linear infinite; }
  .dots.active.reverse { animation-direction: reverse; }
  @keyframes flow { from { stroke-dashoffset: 26; } to { stroke-dashoffset: 0; } }
  @media (prefers-reduced-motion: reduce) { .dots.active { animation: none; } }
  .hub { fill: var(--card-background-color, #fff); stroke: var(--divider-color, #ccc); stroke-width: 2.5; }
  .ring { fill: var(--card-background-color, #fff); stroke: var(--color); stroke-width: 3.5; }
  .ring.track { opacity: .25; }
  .ring.level { fill: none; stroke-width: 5; stroke-linecap: round; transition: stroke-dasharray .6s; }
  .node { position: absolute; width: 23%; aspect-ratio: 1; transform: translate(-50%, -50%); border: 0; padding: 0;
    background: none; border-radius: 50%; cursor: pointer; font: inherit; color: var(--primary-text-color);
    display: flex; flex-direction: column; align-items: center; justify-content: center; line-height: 1.2; }
  .node:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 3px; }
  .node ha-icon { color: var(--color); --mdc-icon-size: clamp(18px, 7cqw, 30px); }
  .value { font-size: clamp(11px, 4cqw, 17px); font-weight: 600; white-space: nowrap; }
  .note { font-size: clamp(9px, 2.8cqw, 12px); color: var(--secondary-text-color); white-space: nowrap; }
`;

/* ---------- Meter card ---------- */

/** Return the digits before and after the point as a meter shows them: cut off, not rounded. */
export function meterDigits(value) {
  if (value === null) return ["––––––", "–"];
  // One more decimal first, or 20001.2 would be cut to 20001.1 by its binary form.
  const tenths = Math.floor(Math.round(value * 1000) / 100);
  return [String(Math.floor(tenths / 10)).padStart(6, "0"), String(tenths % 10)];
}

const METER_STYLE = `
  :host { display: block; height: 100%; }
  ha-card { height: 100%; box-sizing: border-box; padding: 16px; display: flex; flex-direction: column; gap: 16px;
    justify-content: center; container-type: inline-size; }
  .row { display: block; width: 100%; border: 0; padding: 0; background: none; font: inherit; text-align: start;
    color: var(--primary-text-color); cursor: pointer; border-radius: 8px; }
  .row:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 4px; }
  .head { display: flex; align-items: center; gap: 8px; margin-bottom: 8px; font-weight: 500; flex-wrap: wrap; }
  .head ha-icon { color: var(--color); --mdc-icon-size: 20px; }
  .code { color: var(--secondary-text-color); font-size: 12px; font-weight: 400; }
  .chip { margin-inline-start: auto; font-size: 12px; font-weight: 500; padding: 2px 10px; border-radius: 12px;
    color: var(--primary-text-color); border: 1px solid var(--warning-color, #ffa600); }
  .digits { display: flex; align-items: center; gap: clamp(2px, 1cqw, 4px); }
  .digit { flex: 0 1 38px; min-width: 0; text-align: center; padding: 6px 0; border-radius: 5px; color: #fff;
    font: 600 clamp(18px, 7.5cqw, 28px)/1.2 ui-monospace, "Roboto Mono", Menlo, Consolas, monospace;
    background: linear-gradient(#111, #3a3a3a 45%, #3a3a3a 55%, #111); box-shadow: inset 0 0 0 1px #0006; }
  .digit.tenth { background: linear-gradient(#7f1010, #c62828 45%, #c62828 55%, #7f1010); }
  .unit { margin-inline-start: 6px; color: var(--secondary-text-color); }
  .entered, .hint { color: var(--secondary-text-color); font-size: 12px; line-height: 1.45; }
  .entered { margin-top: 6px; }
  .hint { border-top: 1px solid var(--divider-color); padding-top: 12px; }
  .empty { display: flex; flex-direction: column; align-items: center; text-align: center; gap: 12px; line-height: 1.5; }
  .empty ha-icon { color: var(--secondary-text-color); --mdc-icon-size: 40px; }
  a { color: var(--primary-color); font-weight: 500; }
`;
const METER_ROWS = {
  import: { code: "1.8.0", icon: "mdi:transmission-tower-import", color: "var(--energy-grid-consumption-color, #488fc2)" },
  export: { code: "2.8.0", icon: "mdi:transmission-tower-export", color: "var(--energy-grid-return-color, #8353d1)" },
};

/* ---------- Dashboard ---------- */

/** Group a device's values for the devices view, in the order shown. The first match counts. */
const GROUPS = [
  ["group_mppt", /^mppt/],
  ["group_energy", /energy$|meter_reading$|^session_/],
  [
    "group_settings",
    /^(ems_mode|min_soc|max_soc|.*limit.*|battery_forced_.*|backup_mode|reserved_soc.*|charger_(mode|enabled)|grid_draw_permitted|current_setting|phase_mode|battery_max_.*|(min|max)_charging_power)$/,
  ],
  ["group_battery", /^(battery|bms)_/],
  ["group_phases", /phase_[abc]|^grid_frequency$/],
  ["group_power", /power(_factor)?$/],
  ["group_state", /./],
];
const GROUP_ORDER = [
  "group_state",
  "group_power",
  "group_battery",
  "group_energy",
  "group_mppt",
  "group_phases",
  "group_settings",
];

const heading = (text, icon, style = "title") => ({ type: "heading", heading: text, icon, heading_style: style });

/** Return the views of the dashboard. */
export function generateDashboard(hass) {
  const text = texts(hass);
  const devices = findDevices(hass);
  if (!devices.length) {
    return {
      views: [{ title: text.overview, path: "overview", cards: [{ type: "markdown", content: text.no_entities }] }],
    };
  }
  const picked = pickEntities(devices);
  // Without the device's name in front, where that is not needed to tell devices apart.
  const name = (id) => hass.entities[id]?.name || undefined;
  const tile = (entity, color, more = {}) => ({
    type: "tile",
    entity,
    name: name(entity),
    color,
    grid_options: { columns: 6 },
    ...more,
  });
  const labelled = (device, id, many) => (many ? `${device.name} ${name(id) ?? ""}`.trim() : name(id));

  const shortName = (label, device, list) => (list.length > 1 ? `${text[label]} ${device.name}` : text[label]);

  // Today: a daily counter where the device has one, else what the lifetime counter grew by.
  const today = [];
  const addToday = (label, sources, daily, total, color) => {
    for (const device of sources) {
      const short = shortName(label, device, sources);
      const id = device.keys[daily];
      if (id) today.push(tile(id, color, { name: short }));
      else if (device.keys[total]) {
        today.push({
          type: "statistic",
          entity: device.keys[total],
          name: short,
          stat_type: "change",
          period: { calendar: { period: "day" } },
          grid_options: { columns: 6 },
        });
      }
    }
  };
  const gridDevices = picked.gridDevice ? [picked.gridDevice] : [];
  addToday("today_pv", picked.inverters, "daily_pv_energy", "total_pv_energy", "orange");
  addToday("today_direct", picked.inverters, "daily_direct_consumption_energy", "", "light-green");
  addToday("today_import", gridDevices, "daily_grid_import_energy", "total_grid_import_energy", "blue");
  addToday("today_export", gridDevices, "daily_grid_export_energy", "total_grid_export_energy", "deep-purple");
  addToday("today_self", gridDevices, "self_consumption_today", "", "green");
  addToday("today_house", gridDevices, "", "total_house_energy", "blue");

  const battery = picked.batteries.flatMap((device) => {
    const { keys } = device;
    const cards = [];
    if (keys.battery_level) {
      cards.push(
        tile(keys.battery_level, "teal", {
          name: shortName("short_level", device, picked.batteries),
          grid_options: { columns: 12 },
          features: [{ type: "bar-gauge" }],
        }),
      );
    }
    for (const [key, label, color] of [
      ["battery_stored_energy", "short_stored", "teal"],
      ["battery_temperature", "short_temperature", "red"],
      ["daily_battery_charge_energy", "short_charged", "pink"],
      ["daily_battery_discharge_energy", "short_discharged", "teal"],
    ]) {
      if (keys[key]) cards.push(tile(keys[key], color, { name: shortName(label, device, picked.batteries) }));
    }
    return cards;
  });

  const wallbox = (
    picked.wallboxes.length ? picked.wallboxes : devices.filter((device) => device.keys.charger_status)
  ).flatMap((device, _index, list) =>
    [
      ["charging_status", "short_status"],
      ["charging_power", "short_power"],
      ["session_energy", "short_session"],
      ["total_energy", "short_total"],
      ["charger_status", "short_status"],
      ["charger_power", "short_power"],
      ["charger_mode", "short_mode"],
    ]
      .filter(([key]) => device.keys[key])
      .map(([key, label]) => tile(device.keys[key], "green", { name: shortName(label, device, list) })),
  );

  const section = (title, icon, cards) => ({ type: "grid", cards: [heading(title, icon), ...cards] });
  const meters = Object.values(picked.meters).filter(Boolean);
  const overview = [section(text.live, "mdi:lightning-bolt", [{ type: "custom:sungrow-lan-flow-card" }])];
  if (today.length) overview.push(section(text.today, "mdi:calendar-today", today));
  // Without grid counters nothing could be entered, so the hint would lead nowhere.
  if (meters.length || picked.gridDevice) {
    overview.push(section(text.meter, "mdi:counter", [{ type: "custom:sungrow-lan-meter-card" }]));
  }
  if (battery.length) overview.push(section(text.battery, "mdi:battery-high", battery));
  if (wallbox.length) overview.push(section(text.wallbox, "mdi:ev-station", wallbox));

  const views = [
    { title: text.overview, path: "overview", icon: "mdi:solar-power-variant", type: "sections", max_columns: 3, sections: overview },
  ];

  const colored = (ids, color) => ids.map((entity) => ({ entity, name: entityLabel(entity), color }));
  const entityLabel = (id) => {
    const device = devices.find((candidate) => Object.values(candidate.keys).includes(id));
    return labelled(device, id, device.kind === INVERTER && picked.inverters.length > 1);
  };
  const totals = (list, key) => list.map((device) => device.keys[key]).filter(Boolean);
  const wide = { columns: "full", rows: 6 };
  const history = [];
  const addHistory = (title, icon, card) =>
    history.push({ type: "grid", column_span: 2, cards: [heading(title, icon), { ...card, grid_options: wide }] });
  const powers = [
    ...colored(picked.pv, "#ff9800"),
    ...colored(picked.home, "#03a9f4"),
    ...colored(picked.grid, "#8353d1"),
    ...colored(picked.battery, "#26a69a"),
    ...colored(picked.wallbox, "#43a047"),
  ];
  if (powers.length) {
    addHistory(text.power_day, "mdi:chart-line", { type: "history-graph", hours_to_show: 24, entities: powers });
  }
  const energies = [
    ...colored(totals(picked.inverters, "total_pv_energy"), "#ff9800"),
    ...colored(totals(gridDevices, "total_grid_import_energy"), "#488fc2"),
    ...colored(totals(gridDevices, "total_grid_export_energy"), "#8353d1"),
  ];
  if (energies.length) {
    addHistory(text.energy_month, "mdi:chart-bar", {
      type: "statistics-graph",
      chart_type: "bar",
      period: "day",
      days_to_show: 30,
      stat_types: ["change"],
      entities: energies,
    });
  }
  if (meters.length) {
    addHistory(text.meter_history, "mdi:counter", {
      type: "statistics-graph",
      chart_type: "line",
      period: "month",
      days_to_show: 365,
      stat_types: ["state"],
      fit_y_data: true,
      entities: meters.map((entity, index) => ({ entity, name: name(entity), color: index ? "#8353d1" : "#488fc2" })),
    });
  }
  if (history.length) {
    views.push({ title: text.history, path: "history", icon: "mdi:chart-line", type: "sections", max_columns: 2, sections: history });
  }

  views.push({
    title: text.devices,
    path: "devices",
    icon: "mdi:information-outline",
    type: "sections",
    max_columns: 3,
    sections: devices.map((device) => {
      const groups = {};
      for (const [key, id] of Object.entries(device.keys)) {
        (groups[GROUPS.find(([, pattern]) => pattern.test(key))[0]] ??= []).push({ entity: id, name: name(id) });
      }
      const icon = { [INVERTER]: "mdi:solar-power", [HOME_MANAGER]: "mdi:home-automation", [WALLBOX]: "mdi:ev-station" };
      return {
        type: "grid",
        cards: [
          heading(device.name, icon[device.kind]),
          ...GROUP_ORDER.filter((group) => groups[group]).flatMap((group) => [
            heading(text[group], undefined, "subtitle"),
            { type: "entities", entities: groups[group] },
          ]),
        ],
      };
    }),
  });
  return { title: "Sungrow", views };
}

/* ---------- The elements ---------- */

/**
 * Create the cards and the strategy, and register them.
 *
 * Home Assistant's app replaces the browser's element registry and HTMLElement
 * with its own while it starts. This file is small and often runs before that:
 * what is registered then is gone afterwards, and the dashboard would only
 * show a timeout. So the classes are created once the app itself is there.
 */
function registerElements() {
  /** What both cards share: they find their entities themselves and redraw only on a change. */
  class SungrowCard extends HTMLElement {
    setConfig(config) {
      this._config = config;
    }

    set hass(hass) {
      const before = this._hass;
      this._hass = hass;
      if (!before || before.entities !== hass.entities || before.devices !== hass.devices || texts(before) !== texts(hass)) {
        this._picked = pickEntities(findDevices(hass));
        this._watched = this.watched(this._picked);
        this.build();
      } else if (before.locale === hass.locale && this._watched.every((id) => before.states[id] === hass.states[id])) {
        return;
      }
      this.update();
    }

    get root() {
      return this.shadowRoot || this.attachShadow({ mode: "open" });
    }

    getCardSize() {
      return 6;
    }

    getGridOptions() {
      return { columns: 12, rows: "auto", min_columns: 6 };
    }
  }

  class SungrowFlowCard extends SungrowCard {
    watched(picked) {
      return [picked.pv, picked.grid, picked.home, picked.battery, picked.batteryLevel, picked.wallbox].flat();
    }

    build() {
      const nodes = Object.keys(PLACES).filter((key) => this._picked[key].length);
      const svg = nodes
        .map((key) => {
          const [x, y] = PLACES[key];
          const ring =
            key === "battery"
              ? `<circle class="ring track" cx="${x}" cy="${y}" r="${RADIUS}"/>
                 <circle class="ring level" cx="${x}" cy="${y}" r="${RADIUS}" stroke-dasharray="0 ${RING}" transform="rotate(-90 ${x} ${y})"/>`
              : `<circle class="ring" cx="${x}" cy="${y}" r="${RADIUS}"/>`;
          return `<g id="${key}"><path class="line" d="${PATHS[key]}"/><path class="dots" d="${PATHS[key]}"/>${ring}</g>`;
        })
        .join("");
      const buttons = nodes
        .map(
          (key) => `<button class="node" id="${key}-node" style="left:${PLACES[key][0] / 4}%;top:${PLACES[key][1] / 3.6}%">
            <ha-icon icon="${ICONS[key]}"></ha-icon><span class="value"></span><span class="note"></span></button>`,
        )
        .join("");
      this.root.innerHTML = `<style>${FLOW_STYLE}</style><ha-card><div class="flow">
        <svg viewBox="0 0 400 360" aria-hidden="true">${svg}<circle class="hub" cx="${HUB[0]}" cy="${HUB[1]}" r="9"/></svg>
        ${buttons}</div></ha-card>`;
      this._nodes = nodes;
      for (const key of nodes) {
        this.root.getElementById(`${key}-node`).addEventListener("click", () => moreInfo(this, this._picked[key][0]));
      }
    }

    update() {
      const text = texts(this._hass);
      const flows = readFlows(this._hass, this._picked);
      const grid = flows.grid ?? 0;
      const battery = flows.battery ?? 0;
      const looks = {
        pv: { color: "var(--pv)", note: text.solar },
        grid: {
          color: grid < 0 ? "var(--export)" : "var(--import)",
          note: Math.abs(grid) < IDLE_W ? text.grid : grid < 0 ? text.exporting : text.importing,
        },
        home: { color: "var(--load)", note: text.home },
        battery: {
          color: battery < 0 ? "var(--charge)" : "var(--discharge)",
          note: flows.level === null ? text.battery : `${Math.round(flows.level)} %`,
          // The colour and the moving dots show the direction; this says it to a screen reader.
          spoken: Math.abs(battery) < IDLE_W ? "" : battery < 0 ? text.charging : text.discharging,
        },
        wallbox: { color: "var(--car)", note: text.wallbox },
      };
      const names = { pv: text.solar, grid: text.grid, home: text.home, battery: text.battery, wallbox: text.wallbox };
      for (const key of this._nodes) {
        const value = flows[key];
        const { color, note, spoken = "" } = looks[key];
        const group = this.root.getElementById(key);
        const node = this.root.getElementById(`${key}-node`);
        const active = value !== null && Math.abs(value) >= IDLE_W;
        group.style.setProperty("--color", color);
        node.style.setProperty("--color", color);
        group.style.setProperty("--speed", `${Math.max(0.5, 2.6 - Math.log10(Math.max(10, Math.abs(value ?? 0))) * 0.5)}s`);
        for (const line of group.querySelectorAll("path")) {
          line.classList.toggle("active", active);
          line.classList.toggle("reverse", active && value < 0);
        }
        // The direction shows whether it is import or export, so there is no minus sign.
        const shown = formatPower(this._hass, value === null ? null : Math.abs(value));
        node.querySelector(".value").textContent = shown;
        node.querySelector(".note").textContent = note;
        node.setAttribute("aria-label", `${names[key]}: ${shown} ${note} ${spoken}`.trim());
      }
      const ring = this.root.querySelector(".ring.level");
      if (ring) {
        const part = (RING * Math.min(100, Math.max(0, flows.level ?? 0))) / 100;
        ring.setAttribute("stroke-dasharray", `${part} ${RING}`);
        ring.style.visibility = part > 0 ? "visible" : "hidden";
      }
    }
  }

  class SungrowMeterCard extends SungrowCard {
    watched(picked) {
      return Object.values(picked.meters).filter(Boolean);
    }

    build() {
      const text = texts(this._hass);
      const rows = Object.keys(METER_ROWS).filter((key) => this._picked.meters[key]);
      const digits = `${'<span class="digit"></span>'.repeat(6)}<span class="digit tenth"></span>`;
      const body = rows.length
        ? rows
            .map(
              (key) => `<button class="row" id="${key}" style="--color:${METER_ROWS[key].color}">
                <div class="head"><ha-icon icon="${METER_ROWS[key].icon}"></ha-icon><span>${text[`meter_${key}`]}</span>
                  <span class="code">${METER_ROWS[key].code}</span><span class="chip">${text.estimated}</span></div>
                <div class="digits" aria-hidden="true">${digits}<span class="unit">kWh</span></div>
                <div class="entered"></div></button>`,
            )
            .join("") + `<div class="hint">${text.meter_note}</div>`
        : `<div class="empty"><ha-icon icon="mdi:counter"></ha-icon><div>${text.meter_empty}</div>
            <a href="/config/integrations/integration/${DOMAIN}">${text.open_integration}</a></div>`;
      this.root.innerHTML = `<style>${METER_STYLE}</style><ha-card>${body}</ha-card>`;
      this._rows = rows;
      for (const key of rows) {
        this.root.getElementById(key).addEventListener("click", () => moreInfo(this, this._picked.meters[key]));
      }
    }

    update() {
      const text = texts(this._hass);
      const number = new Intl.NumberFormat(language(this._hass), { maximumFractionDigits: 3 });
      for (const key of this._rows) {
        const id = this._picked.meters[key];
        const row = this.root.getElementById(key);
        const value = readValue(this._hass, id);
        const [whole, tenth] = meterDigits(value);
        const cells = row.querySelectorAll(".digit:not(.tenth)");
        // A meter with more digits than usual gets its extra ones in the first field.
        const extra = whole.length - cells.length;
        cells.forEach((cell, index) => {
          cell.textContent = index === 0 ? whole.slice(0, extra + 1) : whole[index + extra];
        });
        row.querySelector(".tenth").textContent = tenth;
        const attributes = this._hass.states[id]?.attributes ?? {};
        const entered = attributes.entered_at
          ? text.entered
              .replace("{date}", new Date(attributes.entered_at).toLocaleDateString(language(this._hass)))
              .replace("{value}", number.format(attributes.entered_reading))
          : "";
        row.querySelector(".entered").textContent = entered;
        const shown = value === null ? "–" : number.format(Number(`${whole}.${tenth}`));
        row.setAttribute("aria-label", `${text[`meter_${key}`]} (${text.estimated}): ${shown} kWh. ${entered}`);
      }
    }
  }

  class SungrowDashboardStrategy extends HTMLElement {
    static async generate(_config, hass) {
      return generateDashboard(hass);
    }
  }

  for (const [tag, element] of [
    ["sungrow-lan-flow-card", SungrowFlowCard],
    ["sungrow-lan-meter-card", SungrowMeterCard],
    ["ll-strategy-dashboard-sungrow-lan", SungrowDashboardStrategy],
  ]) {
    if (!customElements.get(tag)) customElements.define(tag, element);
  }
}

/* ---------- Registration ---------- */

if (globalThis.customElements) {
  customElements.whenDefined("home-assistant").then(registerElements);
  const german = (navigator.language || "").startsWith("de");
  window.customCards = window.customCards || [];
  window.customCards.push(
    {
      type: "sungrow-lan-flow-card",
      name: german ? "Sungrow: Energiefluss" : "Sungrow: energy flow",
      description: german ? "Solar, Netz, Batterie und Haus, gerade jetzt" : "Solar, grid, battery and house, right now",
    },
    {
      type: "sungrow-lan-meter-card",
      name: german ? "Sungrow: Zählerstand (geschätzt)" : "Sungrow: meter reading (estimated)",
      description: german ? "Nur zur Information, nicht zur Abrechnung" : "For information only, not for billing",
    },
  );
  // Offered under "Add dashboard" by Home Assistant versions that know this list.
  window.customStrategies = window.customStrategies || [];
  window.customStrategies.push({
    type: "sungrow-lan",
    strategyType: "dashboard",
    name: "Sungrow LAN",
    description: german
      ? "Energiefluss, Tageswerte, Batterie und geschätzter Zählerstand"
      : "Energy flow, today's energy, battery and estimated meter reading",
  });
}
