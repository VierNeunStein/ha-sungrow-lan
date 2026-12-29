// Tests of the dashboard's logic, without a browser: node --test tests/*.test.mjs

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

// Imported as a data URL: the file has no package.json that would make it a module.
const COMPONENT = new URL("../custom_components/sungrow_lan/", import.meta.url);
const source = readFileSync(new URL("frontend/sungrow-lan.js", COMPONENT), "utf8");
const { TEXTS, findDevices, generateDashboard, meterDigits, pickEntities, readFlows, readValue, sumValues } = await import(
  `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`
);
const NAMES = JSON.parse(readFileSync(new URL("translations/en.json", COMPONENT), "utf8")).entity.sensor;

const INVERTER = ["pv_power", "running_state", "total_pv_energy", "daily_pv_energy", "mppt1_power", "ems_mode"];
const BATTERY = ["battery_power", "battery_level", "battery_stored_energy"];
const GRID = ["grid_power", "load_power", "total_grid_import_energy", "total_grid_export_energy"];
const MANAGER = ["inverter_power", "connected_devices", ...GRID, ...BATTERY, "total_house_energy"];

/** A hass object with the given devices: { name: { key: [state, unit] | key } }. */
function fakeHass(devices, language = "en") {
  const hass = { entities: {}, devices: {}, states: {}, locale: { language } };
  for (const [name, keys] of Object.entries(devices)) {
    hass.devices[name] = { name };
    for (const [key, value] of Object.entries(Array.isArray(keys) ? Object.fromEntries(keys.map((k) => [k, ["1", "W"]])) : keys)) {
      assert.ok(key in NAMES, `${key} is a value of the integration`);
      const entity_id = `sensor.renamed_${name}_${key}`;
      hass.entities[entity_id] = { entity_id, platform: "sungrow_lan", translation_key: key, device_id: name, name: key };
      hass.states[entity_id] = { state: value[0], attributes: { unit_of_measurement: value[1] } };
    }
  }
  return hass;
}

/** Every entity id used anywhere in a config. */
function usedEntities(value, found = new Set()) {
  if (typeof value === "string" && value.startsWith("sensor.")) found.add(value);
  else if (value && typeof value === "object") Object.values(value).forEach((child) => usedEntities(child, found));
  return found;
}

const cardTypes = (view) => view.sections.flatMap((section) => section.cards.map((card) => card.type));

test("both languages have the same texts", () => {
  assert.deepEqual(Object.keys(TEXTS.de).sort(), Object.keys(TEXTS.en).sort());
  assert.match(TEXTS.de.meter_note, /nicht zur Abrechnung/);
  assert.match(TEXTS.en.meter_note, /not for billing/);
});

test("devices are recognised by their values", () => {
  const hass = fakeHass({ Wallbox: ["charging_power"], Manager: MANAGER, Inverter: INVERTER });
  hass.entities["sensor.other"] = { entity_id: "sensor.other", platform: "other", translation_key: "pv_power" };
  assert.deepEqual(
    findDevices(hass).map((device) => [device.name, device.kind]),
    [["Inverter", "inverter"], ["Manager", "home_manager"], ["Wallbox", "wallbox"]],
  );
});

test("the iHomeManager's grid values win over an inverter's old ones; its battery is not counted twice", () => {
  const hass = fakeHass({ Inverter: [...INVERTER, ...BATTERY, ...GRID], Manager: MANAGER });
  const picked = pickEntities(findDevices(hass));
  assert.deepEqual(picked.grid, ["sensor.renamed_Manager_grid_power"]);
  assert.deepEqual(picked.home, ["sensor.renamed_Manager_load_power"]);
  assert.deepEqual(picked.battery, ["sensor.renamed_Inverter_battery_power"]);
});

test("power is added up over the inverters, in W whatever unit is shown", () => {
  const hass = fakeHass({ A: { pv_power: ["1.5", "kW"] }, B: { pv_power: ["700", "W"] } });
  const picked = pickEntities(findDevices(hass));
  assert.equal(readFlows(hass, picked).pv, 2200);
  hass.states[picked.pv[0]].state = "unavailable";
  assert.equal(readFlows(hass, picked).pv, null);
  assert.equal(sumValues(hass, []), null);
  assert.equal(readValue(hass, "sensor.missing"), null);
});

test("meter digits are cut off, not rounded", () => {
  assert.deepEqual(meterDigits(20001.2), ["020001", "2"]);
  assert.deepEqual(meterDigits(20001.29), ["020001", "2"]);
  assert.deepEqual(meterDigits(999.99), ["000999", "9"]);
  assert.deepEqual(meterDigits(1234567), ["1234567", "0"]);
  assert.deepEqual(meterDigits(null), ["––––––", "–"]);
});

test("the dashboard of a whole system", () => {
  const hass = fakeHass(
    {
      Inverter: [...INVERTER, ...BATTERY],
      Manager: [...MANAGER, "grid_import_meter_reading", "grid_export_meter_reading"],
      Wallbox: ["charging_status", "charging_power", "session_energy"],
    },
    "de-DE",
  );
  const { views } = generateDashboard(hass);
  assert.deepEqual(views.map((view) => view.title), ["Übersicht", "Verlauf", "Geräte"]);
  const types = cardTypes(views[0]);
  assert.ok(types.includes("custom:sungrow-lan-flow-card"));
  assert.ok(types.includes("custom:sungrow-lan-meter-card"));
  assert.ok(types.includes("statistic"), "today's import comes from the lifetime counter");
  assert.ok(usedEntities(views[1]).has("sensor.renamed_Manager_grid_import_meter_reading"));
  assert.deepEqual(usedEntities(views[2]), new Set(Object.keys(hass.states)), "the devices view shows every value");
  for (const id of usedEntities(views)) assert.ok(id in hass.states, id);
});

test("a system without a grid meter gets no meter card, and one without devices a hint", () => {
  const { views } = generateDashboard(fakeHass({ Inverter: INVERTER }));
  assert.ok(!cardTypes(views[0]).includes("custom:sungrow-lan-meter-card"));
  assert.equal(generateDashboard(fakeHass({})).views[0].cards[0].type, "markdown");
});

test("nothing in the dashboard can change anything", () => {
  assert.doesNotMatch(source, /callService|callApi|callWS|sendMessage|fetch\(|perform-action|call-service|https?:/);
});
