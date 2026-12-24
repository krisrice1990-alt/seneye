"""Card/editor/dashboard frontend batch (simulated, no HA).

Per-tank heater/feed/photo scoping, editor opening a
generated card without resurrecting unticked readings or
dirtying the config, unit-consistent judging, late
Lux/Kelvin cache invalidation, heater control edges,
auto-fill edges, RGB asymmetries, stale/maintenance alert
gating, editor i18n, 7d axis dates, RGB outage breaks and
the HA-theme accent source.
"""

import asyncio
import json
import os
import pathlib
import shutil
import subprocess
import unittest

import test_ha_wiring as wiring

view_cards = wiring.view_cards

config_flow = wiring.config_flow
const = wiring.const
dashboard_mod = wiring.dashboard_mod
FakeEntry = wiring.FakeEntry

ROOT = pathlib.Path(__file__).resolve().parent.parent
CARD_JS = (
    ROOT / "custom_components" / "seneye" / "frontend"
    / "seneye-card.js"
)

HARNESS = r"""
const fs = require("fs");
class FakeEl {
  constructor(tag) {
    this.tagName = tag; this.dataset = {}; this.listeners = {};
    this._html = ""; this.elements = [];
    this.classList = { _set: new Set(),
      add: (c) => this.classList._set.add(c),
      contains: (c) => this.classList._set.has(c) };
  }
  set innerHTML(html) {
    this._html = html; this.elements = [];
    const tagRe =
      /<(button|input|select|ha-entity-picker|div|span)\b([^>]*)>/g;
    let m;
    while ((m = tagRe.exec(html))) {
      const [, tag, attrs] = m;
      const el = new FakeEl(tag);
      const id = /id="([^"]+)"/.exec(attrs);
      if (id) el.id = id[1];
      const cls = /class="([^"]*)"/.exec(attrs);
      el.className = cls ? cls[1] : "";
      for (const c of el.className.split(/\s+/).filter(Boolean)) {
        el.classList._set.add(c);
      }
      const dataRe = /data-([a-z-]+)(?:="([^"]*)")?/g;
      let d;
      while ((d = dataRe.exec(attrs))) {
        const camel = d[1].replace(/-([a-z])/g,
          (_, ch) => ch.toUpperCase());
        el.dataset[camel] = d[2] ?? "";
      }
      el.disabled = /\bdisabled\b/.test(attrs);
      el.checked = /\bchecked\b/.test(attrs);
      const value = /value="([^"]*)"/.exec(attrs);
      el.value = value ? value[1] : "";
      if (tag === "select") {
        const close = html.indexOf("</select>", tagRe.lastIndex);
        const inner = close >= 0
          ? html.slice(tagRe.lastIndex, close) : "";
        el.options = [...inner.matchAll(
          /<option value="([^"]*)"([^>]*)>([^<]*)<\/option>/g)]
          .map((o) => ({ value: o[1],
            selected: /\bselected\b/.test(o[2]), label: o[3] }));
        const chosen = el.options.find((o) => o.selected);
        el.value = chosen ? chosen.value
          : (el.options[0]?.value ?? "");
      }
      el.focus = () => { el.focused = true; };
      el.setSelectionRange = () => {};
      this.elements.push(el);
    }
  }
  get innerHTML() { return this._html; }
  _matches(el, sel) {
    sel = sel.trim();
    if (sel.startsWith("#")) return el.id === sel.slice(1);
    const attr = /\[([a-z-]+)(?:="([^"]*)")?\]/.exec(sel);
    const before = attr ? sel.slice(0, attr.index) : sel;
    if (before.startsWith(".")) {
      if (!el.classList.contains(before.slice(1))) return false;
    } else if (before && el.tagName !== before) return false;
    if (attr) {
      if (attr[1].startsWith("data-")) {
        const camel = attr[1].slice(5).replace(/-([a-z])/g,
          (_, ch) => ch.toUpperCase());
        if (!(camel in el.dataset)) return false;
        if (attr[2] !== undefined &&
            el.dataset[camel] !== attr[2]) return false;
      } else if (attr[1] === "id" && el.id !== attr[2]) {
        return false;
      }
    }
    return true;
  }
  querySelectorAll(sel) {
    const parts = sel.split(",");
    return this.elements.filter((el) =>
      parts.some((part) => this._matches(el, part)));
  }
  querySelector(sel) {
    return this.querySelectorAll(sel)[0] || null;
  }
  addEventListener(name, fn) {
    (this.listeners[name] = this.listeners[name] || []).push(fn);
  }
  fire(name, event) {
    for (const fn of this.listeners[name] || []) fn(event);
  }
}
class HTMLElement extends FakeEl {
  constructor() { super("element"); this.events = []; }
  attachShadow() {
    this.shadowRoot = new FakeEl("shadow");
    return this.shadowRoot;
  }
  dispatchEvent(event) { this.events.push(event); return true; }
}
global.HTMLElement = HTMLElement;
global.CustomEvent = class {
  constructor(type, init) {
    this.type = type; this.detail = init.detail;
  }
};
global.window = globalThis;
global.confirm = () => true;
const registry = new Map([["home-assistant", class {}],
  ["ha-entity-picker", class {}]]);
global.customElements = {
  get: (tag) => registry.get(tag),
  define: (tag, cls) => registry.set(tag, cls),
  whenDefined: () => Promise.resolve(),
};
global.document = {
  createElement: (tag) => new (registry.get(tag))() };
eval(fs.readFileSync(process.argv[1], "utf8"));

const out = {};
function tankHass(prefix, model, extraKeys, extraStates) {
  const states = {};
  const entities = {};
  for (const key of ["temperature", "ph", "nh3", "nh4", "o2",
      "light", "lux", "par", "kelvin", "light_red",
      "light_green", "light_blue", "status",
      "slide_days_left", "last_reading",
      ...(extraKeys || [])]) {
    states[`sensor.${prefix}_${key}`] =
      { state: "1", attributes: {} };
  }
  Object.assign(states, extraStates || {});
  for (const id of Object.keys(states)) {
    entities[id] = { platform: "seneye",
      device_id: `dev-${prefix}` };
  }
  return { language: "en", states, entities,
    devices: { [`dev-${prefix}`]:
      { name: `Tank ${prefix}`, model } } };
}
const reefHass = tankHass("reef", "Seneye Reef");

// 3. Editor tank switch clears heater/feed/photo.
out.deviceSwitch = (() => {
  const hass = tankHass("reef", "Seneye Reef");
  hass.states["sensor.other_temperature"] =
    { state: "2", attributes: {} };
  hass.entities["sensor.other_temperature"] =
    { platform: "seneye", device_id: "dev-other" };
  hass.devices["dev-other"] =
    { name: "Tank other", model: "Seneye Home" };
  const editor = document.createElement("seneye-card-editor");
  editor.hass = hass;
  editor.setConfig({ type: "custom:seneye-card",
    device_id: "dev-reef",
    heater_entity: "climate.reef_heater",
    heater_switch_entity: "switch.reef_heater",
    feed_entity: "button.reef_feeder",
    photo: "https://example.com/reef.jpg",
    entities: { temperature: "sensor.reef_temperature" } });
  const select = editor.shadowRoot.querySelector("#seneye_device");
  select.value = "dev-other";
  select.fire("change", { target: select });
  const config = editor.events[editor.events.length - 1]
    .detail.config;
  return { heater: config.heater_entity || null,
    heaterSwitch: config.heater_switch_entity || null,
    feed: config.feed_entity || null,
    photo: config.photo || null,
    temperature: config.entities?.temperature || null };
})();

// 4. Opening a generated card: no save, no resurrection,
// marker kept; first user change drops the marker.
out.generatedOpen = (() => {
  const editor = document.createElement("seneye-card-editor");
  editor.hass = reefHass;
  const config = { type: "custom:seneye-card",
    seneye_generated: true, name: "Reef", language: "en",
    tile_size: "medium", layout: "full", theme: "dark",
    readings: ["temperature", "ph"],
    show_spectrum: false, show_status: false,
    entities: { temperature: "sensor.reef_temperature",
      ph: "sensor.reef_ph" } };
  editor.setConfig(JSON.parse(JSON.stringify(config)));
  const savesOnOpen = editor.events.filter(
    (e) => e.type === "config-changed").length;
  const afterOpen = JSON.parse(JSON.stringify(editor._config));
  editor._changed({ name: "Renamed" });
  const afterChange = editor.events[editor.events.length - 1]
    .detail.config;
  return { savesOnOpen, afterOpen,
    markerAfterChange: afterChange.seneye_generated ?? null,
    entitiesAfterChange: afterChange.entities };
})();

// 4b. Hand-made card autofill: unticked/off sections stay
// off, saved defaults are not stripped by opening.
out.autofillExclusions = (() => {
  const editor = document.createElement("seneye-card-editor");
  editor.hass = reefHass;
  editor.setConfig({ type: "custom:seneye-card",
    device_id: "dev-reef", language: "en",
    tile_size: "medium", layout: "full",
    readings: ["temperature"],
    show_spectrum: false, show_status: false,
    entities: { temperature: "sensor.reef_temperature" } });
  const config = editor.events.length
    ? editor.events[editor.events.length - 1].detail.config
    : editor._config;
  return { entities: config.entities || {},
    language: config.language ?? null,
    tileSize: config.tile_size ?? null,
    layout: config.layout ?? null,
    readings: config.readings };
})();

// 12. Dead stored id re-fills; live unavailable pick stays.
out.deadRefill = (() => {
  const hass = tankHass("reef", "Seneye Reef");
  hass.states["sensor.reef_ph"] =
    { state: "unavailable", attributes: {} };
  const editor = document.createElement("seneye-card-editor");
  editor.hass = hass;
  editor.setConfig({ type: "custom:seneye-card",
    device_id: "dev-reef",
    entities: { temperature: "sensor.old_temperature",
      ph: "sensor.reef_ph" } });
  const config = editor.events[editor.events.length - 1]
    .detail.config;
  return { temperature: config.entities.temperature,
    ph: config.entities.ph };
})();

// 12. Disabled entity loses to a live one; PUR fills on
// Reef, never on Home; Home distinct Lux fills primary
// slots; Reef distinct Lux never fills.
out.autofillEdges = (() => {
  const hass = tankHass("reef", "Seneye Reef",
    ["pur", "lux_light_red", "lux_light_green",
     "lux_light_blue"]);
  hass.states["sensor.reef2_temperature"] =
    { state: "25", attributes: {} };
  hass.entities["sensor.reef2_temperature"] =
    { platform: "seneye", device_id: "dev-reef",
      disabled_by: "user" };
  const editor = document.createElement("seneye-card-editor");
  editor.hass = hass;
  editor.setConfig({ type: "custom:seneye-card",
    device_id: "dev-reef" });
  const reef = editor.events[editor.events.length - 1]
    .detail.config.entities;
  const home = tankHass("home", "Seneye Home",
    ["pur", "lux_light_red", "lux_light_green",
     "lux_light_blue"]);
  for (const key of ["light_red", "light_green",
      "light_blue", "par"]) {
    delete home.states[`sensor.home_${key}`];
    delete home.entities[`sensor.home_${key}`];
  }
  for (const key of ["lux_light_red", "lux_light_green",
      "lux_light_blue"]) {
    home.states[`sensor.home_${key}`].attributes =
      { widget: "lux" };
  }
  const homeEditor = document.createElement("seneye-card-editor");
  homeEditor.hass = home;
  homeEditor.setConfig({ type: "custom:seneye-card",
    device_id: "dev-home" });
  const homeEntities = homeEditor.events.length
    ? homeEditor.events[homeEditor.events.length - 1]
        .detail.config.entities
    : homeEditor._config.entities;
  return { reefTemperature: reef.temperature,
    reefPur: reef.pur || null,
    reefLuxLight: reef.lux_light_red || null,
    homePur: homeEntities?.pur || null,
    homePrimaryRed: homeEntities?.light_red || null,
    homeDistinctRed: homeEntities?.lux_light_red || null };
})();

// 6. Late Lux: same config, Lux registers/reports later.
out.lateLux = (() => {
  const card = document.createElement("seneye-readings-card");
  card.setConfig({ type: "custom:seneye-readings-card",
    model: "home", readings: ["light", "lux"],
    entities: { light: "sensor.home_light",
      temperature: "sensor.home_temperature",
      status: "sensor.home_status" } });
  const base = { language: "en", states: {
    "sensor.home_light": { state: "50", attributes: {} },
    "sensor.home_temperature": { state: "25", attributes: {} },
    "sensor.home_status": { state: "Connected",
      attributes: { reported_readings: ["light"] } } },
    entities: {
      "sensor.home_light": { platform: "seneye",
        device_id: "dev-home" },
      "sensor.home_temperature": { platform: "seneye",
        device_id: "dev-home" },
      "sensor.home_status": { platform: "seneye",
        device_id: "dev-home" } },
    devices: { "dev-home": { name: "Home",
      model: "Seneye Home" } } };
  card.hass = base;
  const before = card.shadowRoot.innerHTML;
  card.hass = { ...base, states: { ...base.states,
      "sensor.home_lux": { state: "1200", attributes: {} },
      "sensor.home_status": { state: "Connected",
        attributes: { reported_readings: ["light", "lux"] } } },
    entities: { ...base.entities,
      "sensor.home_lux": { platform: "seneye",
        device_id: "dev-home" } } };
  const after = card.shadowRoot.innerHTML;
  return { luxBefore: before.includes('data-key="lux"'),
    luxAfter: after.includes('data-key="lux"'),
    luxValue: after.includes("1200") };
})();

// 5+14. Fahrenheit judging with no double conversion;
// stale and maintenance gating.
function alertCard(tempAttrs, tempState, extra) {
  const card = document.createElement("seneye-card");
  card.setConfig({ type: "custom:seneye-card",
    readings: ["temperature"],
    entities: { temperature: "sensor.t_temperature",
      temperature_safe_min: "sensor.t_temp_min",
      temperature_safe_max: "sensor.t_temp_max",
      ph: "sensor.t_ph", ph_safe_min: "sensor.t_ph_min",
      ph_safe_max: "sensor.t_ph_max",
      nh3: "sensor.t_nh3", nh3_safe_max: "sensor.t_nh3_max",
      o2: "sensor.t_o2", o2_safe_min: "sensor.t_o2_min",
      status: "sensor.t_status",
      maintenance_switch: "switch.t_maintenance" } });
  const lim = (v) => ({ state: String(v),
    attributes: { confirmed: true } });
  card.hass = { language: "en", states: {
    "sensor.t_temperature": { state: tempState,
      attributes: { unit_of_measurement: "°F", ...tempAttrs } },
    "sensor.t_temp_min": lim(75.2),
    "sensor.t_temp_max": lim(80.6),
    "sensor.t_ph": { state: "8.1", attributes: {} },
    "sensor.t_ph_min": lim(7.8), "sensor.t_ph_max": lim(8.5),
    "sensor.t_nh3": { state: "0.001", attributes: {} },
    "sensor.t_nh3_max": lim(0.02),
    "sensor.t_o2": { state: "7.7", attributes: {} },
    "sensor.t_o2_min": lim(6.5),
    "sensor.t_status": { state: "Connected", attributes: {} },
    "switch.t_maintenance": { state: "off", attributes: {} },
    ...(extra || {}) } };
  return card.shadowRoot.innerHTML;
}
out.units = {
  inRange: alertCard({}, "77"),
  high: alertCard({}, "86"),
  stale: alertCard({ live: false }, "86"),
  maintenance: alertCard(
    { maintenance_active: true }, "86"),
};

// 7. Heater controls.
out.heater = (() => {
  const calls = [];
  function heaterCard(attrs, state) {
    const card = document.createElement("seneye-card");
    card.setConfig({ type: "custom:seneye-card",
      heater_entity: "climate.heater",
      entities: { temperature: "sensor.reef_temperature" } });
    card.hass = { language: "en",
      states: {
        "sensor.reef_temperature": { state: "25",
          attributes: { unit_of_measurement: "°C" } },
        "climate.heater": { state: state || "off",
          attributes: attrs } },
      callService: (domain, service, data) => {
        calls.push({ domain, service, data });
        return Promise.resolve();
      } };
    return card;
  }
  const modes = heaterCard({ hvac_modes: ["off", "heat_cool"],
    temperature: 25, target_temp_step: 0.25,
    min_temp: 10, max_temp: 32 });
  const modesHtml = modes.shadowRoot.innerHTML;
  modes.shadowRoot.querySelectorAll("[data-heater-mode]")
    .find((b) => b.dataset.heaterMode === "heat_cool")
    .fire("click", {});
  const auto = heaterCard({ hvac_modes: ["off", "auto"],
    temperature: 25 });
  const autoHtml = auto.shadowRoot.innerHTML;
  const step = heaterCard({ hvac_modes: ["heat", "off"],
    temperature: 25, target_temp_step: 0.25,
    min_temp: 10, max_temp: 32 }, "heat");
  const plus = () => step.shadowRoot
    .querySelectorAll("[data-heater-target-step]")
    .find((b) => b.dataset.heaterTargetStep === "1");
  plus().fire("click", {});
  plus().fire("click", {});
  const confirm = heaterCard({ hvac_modes: ["heat", "off"],
    temperature: 25 }, "heat");
  confirm.shadowRoot.querySelectorAll("[data-heater-mode]")
    .find((b) => b.dataset.heaterMode === "off")
    .fire("click", {});
  const confirmShown = confirm.shadowRoot.innerHTML
    .includes("data-heater-confirm-off");
  confirm._heaterConfirmAt = Date.now() - 20000;
  const confirmHtmlAfterExpiry = confirm._heaterConfirmHtml(
    "climate.heater");
  confirm._heaterConfirmOffAction();
  return { modesHtml, autoHtml, calls, confirmShown,
    confirmHtmlAfterExpiry };
})();

// 13. RGB chips: Lux-only set, spectrum tick hides both.
out.rgbChips = (() => {
  function graphCard(config, states) {
    const card = document.createElement("seneye-graph-card");
    card.setConfig({ type: "custom:seneye-graph-card",
      reading: "temperature", ...config });
    card.hass = { language: "en", states,
      callApi: () => Promise.resolve([[]]) };
    return card;
  }
  const luxStates = {
    "sensor.h_temperature": { state: "25", attributes: {} },
    "sensor.h_lux_light_red": { state: "10",
      attributes: { widget: "lux" } },
    "sensor.h_lux_light_green": { state: "20",
      attributes: { widget: "lux" } },
    "sensor.h_lux_light_blue": { state: "30",
      attributes: { widget: "lux" } } };
  const luxOnly = graphCard({ model: "home",
    entities: { temperature: "sensor.h_temperature",
      lux_light_red: "sensor.h_lux_light_red",
      lux_light_green: "sensor.h_lux_light_green",
      lux_light_blue: "sensor.h_lux_light_blue" } }, luxStates);
  const off = graphCard({ model: "home",
    show_spectrum: false, reading: "rgb",
    entities: { temperature: "sensor.h_temperature",
      lux_light_red: "sensor.h_lux_light_red",
      lux_light_green: "sensor.h_lux_light_green",
      lux_light_blue: "sensor.h_lux_light_blue" } }, luxStates);
  return { luxHtml: luxOnly.shadowRoot.innerHTML,
    offHtml: off.shadowRoot.innerHTML,
    offReading: off._graphReading() };
})();

// 13b. Parameter selector renderable-only.
out.parameter = (() => {
  function editor(config) {
    const e = document.createElement("seneye-graph-card-editor");
    e.hass = reefHass;
    e.setConfig({ type: "custom:seneye-graph-card", ...config });
    const select = e.shadowRoot.querySelector("#reading");
    return select ? select.options.map((o) => o.value) : [];
  }
  return {
    none: editor({ entities: {
      temperature: "sensor.reef_temperature" },
      cleared_entities: ["light_red", "light_green",
        "light_blue", "lux_light_red", "lux_light_green",
        "lux_light_blue"] }),
    spectrum: editor({ entities: {
      temperature: "sensor.reef_temperature",
      light_red: "sensor.reef_light_red" } }),
    savedRgbNoSpectrum: editor({ reading: "rgb", entities: {
      temperature: "sensor.reef_temperature" },
      cleared_entities: ["light_red", "light_green",
        "light_blue", "lux_light_red", "lux_light_green",
        "lux_light_blue"] }),
  };
})();

// Accent: stub default, editor selector, theme CSS.
out.accent = (() => {
  const stub = registry.get("seneye-card").getStubConfig();
  const editor = document.createElement("seneye-card-editor");
  editor.hass = reefHass;
  editor.setConfig({ type: "custom:seneye-card",
    accent: "theme",
    entities: { temperature: "sensor.reef_temperature" } });
  const select = editor.shadowRoot
    .querySelector("#accent_source");
  const selectValue = select.value;
  const editorHtml = editor.shadowRoot.innerHTML;
  select.value = "preset";
  select.fire("change", { target: select });
  const afterPreset = editor.events[editor.events.length - 1]
    .detail.config.accent ?? null;
  const card = document.createElement("seneye-card");
  card.setConfig({ type: "custom:seneye-card",
    accent: "theme", preset: "pond",
    entities: { temperature: "sensor.reef_temperature" } });
  card.hass = reefHass;
  const saved = document.createElement("seneye-card");
  saved.setConfig({ type: "custom:seneye-card",
    preset: "pond",
    entities: { temperature: "sensor.reef_temperature" } });
  saved.hass = reefHass;
  return { stub, selectValue, editorHtml,
    afterPreset, themeHtml: card.shadowRoot.innerHTML,
    savedHtml: saved.shadowRoot.innerHTML };
})();

// 17. Editor i18n where translations exist.
out.editorI18n = (() => {
  const editor = document.createElement("seneye-card-editor");
  editor.hass = reefHass;
  editor.setConfig({ type: "custom:seneye-card",
    language: "es",
    entities: { temperature: "sensor.reef_temperature" } });
  return editor.shadowRoot.innerHTML;
})();

// 17. RGB outage break + 7d axis dates (async history).
out.history = {};
const histCard = document.createElement("seneye-graph-card");
histCard.setConfig({ type: "custom:seneye-graph-card",
  reading: "rgb",
  entities: { temperature: "sensor.reef_temperature",
    light_red: "sensor.reef_light_red",
    light_green: "sensor.reef_light_green",
    light_blue: "sensor.reef_light_blue" } });
const now = Date.now();
const rows = [
  { state: "10", last_changed:
    new Date(now - 20 * 3600000).toISOString() },
  { state: "20", last_changed:
    new Date(now - 19 * 3600000).toISOString() },
  { state: "unavailable", last_changed:
    new Date(now - 18 * 3600000).toISOString() },
  { state: "30", last_changed:
    new Date(now - 2 * 3600000).toISOString() },
  { state: "40", last_changed:
    new Date(now - 1 * 3600000).toISOString() }];
histCard.hass = { language: "en",
  states: {
    "sensor.reef_temperature": { state: "25", attributes: {} },
    "sensor.reef_light_red": { state: "40", attributes: {} },
    "sensor.reef_light_green": { state: "40", attributes: {} },
    "sensor.reef_light_blue": { state: "40", attributes: {} } },
  callApi: () => Promise.resolve([rows]) };
const weekCard = document.createElement("seneye-graph-card");
weekCard.setConfig({ type: "custom:seneye-graph-card",
  reading: "temperature",
  entities: { temperature: "sensor.reef_temperature" } });
weekCard._historyHours = 168;
weekCard.hass = { language: "en",
  states: { "sensor.reef_temperature":
    { state: "25", attributes: {} } },
  callApi: () => Promise.resolve([rows]) };

setTimeout(() => {
  out.history.rgbHtml = histCard.shadowRoot.innerHTML;
  out.history.weekHtml = weekCard.shadowRoot.innerHTML;
  console.log(JSON.stringify(out));
}, 50);
"""


def _require_node():
    if os.environ.get("SENEYE_REQUIRE_NODE") and not shutil.which(
        "node"
    ):
        raise AssertionError(
            "SENEYE_REQUIRE_NODE is set but node is missing"
        )


_require_node()


@unittest.skipUnless(shutil.which("node"), "node not available")
class CardFrontendBatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        proc = subprocess.run(
            ["node", "-e", HARNESS, str(CARD_JS)],
            capture_output=True, text=True, timeout=60,
        )
        if proc.returncode != 0:
            raise AssertionError(
                f"node harness failed:\n{proc.stderr}"
            )
        cls.out = json.loads(proc.stdout)

    def test_editor_tank_switch_clears_heater_feed_photo(self):
        out = self.out["deviceSwitch"]
        self.assertIsNone(out["heater"])
        self.assertIsNone(out["heaterSwitch"])
        self.assertIsNone(out["feed"])
        self.assertIsNone(out["photo"])
        self.assertEqual(
            out["temperature"], "sensor.other_temperature"
        )

    def test_generated_card_open_does_not_dirty(self):
        out = self.out["generatedOpen"]
        self.assertEqual(out["savesOnOpen"], 0)
        self.assertEqual(
            out["afterOpen"]["readings"],
            ["temperature", "ph"],
        )
        self.assertEqual(
            set(out["afterOpen"]["entities"]),
            {"temperature", "ph"},
        )
        self.assertTrue(out["afterOpen"]["seneye_generated"])
        self.assertEqual(out["afterOpen"]["language"], "en")
        self.assertEqual(out["afterOpen"]["tile_size"], "medium")
        self.assertIsNone(out["markerAfterChange"])

    def test_autofill_never_resurrects_unticked_or_off(self):
        out = self.out["autofillExclusions"]
        entities = out["entities"]
        # Unticked readings and off sections stay unfilled.
        for key in ("ph", "nh3", "par", "lux", "light_red",
                    "status", "slide_days_left"):
            self.assertNotIn(key, entities)
        self.assertEqual(out["readings"], ["temperature"])
        # Opening did not strip saved default-valued keys.
        self.assertEqual(out["language"], "en")
        self.assertEqual(out["tileSize"], "medium")
        self.assertEqual(out["layout"], "full")

    def test_dead_stored_id_refills_live_pick_stays(self):
        out = self.out["deadRefill"]
        self.assertEqual(
            out["temperature"], "sensor.reef_temperature"
        )
        self.assertEqual(out["ph"], "sensor.reef_ph")

    def test_autofill_edges(self):
        out = self.out["autofillEdges"]
        self.assertEqual(
            out["reefTemperature"], "sensor.reef_temperature"
        )
        self.assertEqual(out["reefPur"], "sensor.reef_pur")
        self.assertIsNone(out["reefLuxLight"])
        self.assertIsNone(out["homePur"])
        self.assertEqual(
            out["homePrimaryRed"], "sensor.home_lux_light_red"
        )
        self.assertIsNone(out["homeDistinctRed"])

    def test_late_lux_counts_without_config_change(self):
        out = self.out["lateLux"]
        self.assertFalse(out["luxBefore"])
        self.assertTrue(out["luxAfter"])
        self.assertTrue(out["luxValue"])

    def test_fahrenheit_judging_no_double_conversion(self):
        units = self.out["units"]
        self.assertNotIn("Outside your user limits",
                         units["inRange"])
        self.assertIn("tile good", units["inRange"])
        self.assertIn("Outside your user limits", units["high"])
        self.assertIn("80.6 °F", units["high"])

    def test_stale_and_maintenance_do_not_banner(self):
        units = self.out["units"]
        self.assertNotIn("Outside your user limits",
                         units["stale"])
        self.assertIn("not judged as live", units["stale"])
        self.assertNotIn("tile bad", units["stale"])
        self.assertNotIn("Outside your user limits",
                         units["maintenance"])
        self.assertIn("alerts paused", units["maintenance"])

    def test_heater_modes_step_accumulation_confirm_expiry(self):
        out = self.out["heater"]
        self.assertIn('data-heater-mode="heat_cool"',
                      out["modesHtml"])
        self.assertIn('data-heater-mode="auto"', out["autoHtml"])
        calls = out["calls"]
        self.assertEqual(
            calls[0]["data"]["hvac_mode"], "heat_cool"
        )
        steps = [c["data"]["temperature"] for c in calls
                 if c["service"] == "set_temperature"]
        # 0.25 step respected; second tap accumulates.
        self.assertEqual(steps, [25.25, 25.5])
        self.assertTrue(out["confirmShown"])
        self.assertEqual(out["confirmHtmlAfterExpiry"], "")
        # Stale confirm sent no off call.
        self.assertFalse(any(
            c["data"].get("hvac_mode") == "off" for c in calls
        ))

    def test_rgb_chip_lux_only_and_spectrum_tick(self):
        out = self.out["rgbChips"]
        self.assertIn('data-graph-reading="rgb"', out["luxHtml"])
        self.assertIn('data-graph-reading="raw"', out["luxHtml"])
        self.assertNotIn('data-graph-reading="rgb"',
                         out["offHtml"])
        self.assertNotIn('data-graph-reading="raw"',
                         out["offHtml"])
        self.assertEqual(out["offReading"], "temperature")

    def test_parameter_selector_renderable_only(self):
        out = self.out["parameter"]
        self.assertNotIn("rgb", out["none"])
        self.assertNotIn("raw", out["none"])
        self.assertIn("rgb", out["spectrum"])
        self.assertIn("raw", out["spectrum"])
        self.assertIn("rgb", out["savedRgbNoSpectrum"])

    def test_accent_source_selector_and_theme_css(self):
        out = self.out["accent"]
        self.assertEqual(out["stub"]["accent"], "theme")
        self.assertEqual(out["selectValue"], "theme")
        self.assertIn('id="accent_source"', out["editorHtml"])
        self.assertIn("Preset colour", out["editorHtml"])
        self.assertIn("Custom colour below", out["editorHtml"])
        self.assertIsNone(out["afterPreset"])
        self.assertIn("accent-theme", out["themeHtml"])
        self.assertIn("--divider-color", out["themeHtml"])
        self.assertIn(
            "--accent: var(--primary-color", out["themeHtml"]
        )
        # Saved card with no accent key keeps preset colour.
        self.assertIn("--accent: #42a5f5", out["savedHtml"])
        self.assertNotIn("accent-theme\"", out["savedHtml"]
                         .split("--seneye-line")[0][-200:])

    def test_editor_labels_use_translations(self):
        html = self.out["editorI18n"]
        self.assertIn("Temperatura", html)
        self.assertIn("Ocultar encabezado", html)

    def test_rgb_history_breaks_and_7d_axis_dates(self):
        history = self.out["history"]
        # 3 channels x 2 segments across the outage.
        self.assertEqual(
            history["rgbHtml"].count('class="rgb-shade"'), 6
        )
        self.assertRegex(
            history["weekHtml"],
            r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"
            r" \d+",
        )


def _device(device_id, name):
    return {
        "device_id": device_id,
        "name": name,
        "model": "Seneye Reef",
        "type_code": "3",
        "entities": {
            "temperature": f"sensor.{name}_temperature",
            "ph": f"sensor.{name}_ph",
            "status": f"sensor.{name}_status",
        },
        "range_values": {},
        "range_confirmed": True,
    }


def _settings(**options):
    base = {
        "dashboard_heater_entity": "climate.heater",
        "dashboard_feed_entity": "button.feeder",
        "dashboard_photo": "https://example.com/tank.jpg",
    }
    base.update(options)
    return dashboard_mod.DashboardSettings.from_options(base)


def _view_text(view):
    return json.dumps(view)


class TankScopingTests(unittest.TestCase):
    def test_validate_and_scope_matrix(self):
        validate = const.validate_dashboard_tank_pick
        scoped = const.dashboard_tank_scoped
        self.assertEqual(validate(12), "12")
        self.assertEqual(validate(" 12 "), "12")
        self.assertEqual(validate("a b"), "")
        self.assertEqual(validate(None), "")
        self.assertTrue(scoped("", "1", 1))
        self.assertFalse(scoped("", "1", 2))
        self.assertTrue(scoped("2", "2", 2))
        self.assertFalse(scoped("2", "1", 2))
        self.assertTrue(scoped(2, "2", 2))

    def test_multi_tank_unscoped_shows_nowhere(self):
        devices = [_device("1", "reef"), _device("2", "home")]
        for form in ("card", "seneye", "compact", "grouped"):
            config = dashboard_mod.build_dashboard_config(
                form, "entry-1", devices, _settings()
            )
            text = json.dumps(config)
            self.assertNotIn("climate.heater", text, form)
            self.assertNotIn("button.feeder", text, form)
            self.assertNotIn("tank.jpg", text, form)

    def test_multi_tank_scoped_shows_only_on_its_tank(self):
        devices = [_device("1", "reef"), _device("2", "home")]
        settings = _settings(
            dashboard_heater_tank="2",
            dashboard_feed_tank="2",
            dashboard_photo_tank="1",
        )
        config = dashboard_mod.build_dashboard_config(
            "card", "entry-1", devices, settings
        )
        reef, home = config["views"][:2]
        self.assertNotIn("climate.heater", _view_text(reef))
        self.assertNotIn("button.feeder", _view_text(reef))
        self.assertIn("tank.jpg", _view_text(reef))
        self.assertIn("climate.heater", _view_text(home))
        self.assertIn("button.feeder", _view_text(home))
        self.assertNotIn("tank.jpg", _view_text(home))
        # Built-in form: heater tile + photo scoped too.
        config = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1", devices, settings
        )
        reef, home = config["views"][:2]
        self.assertNotIn("climate.heater", _view_text(reef))
        self.assertIn("climate.heater", _view_text(home))
        self.assertIn("tank.jpg", _view_text(reef))
        self.assertNotIn("tank.jpg", _view_text(home))

    def test_single_tank_unscoped_still_shows(self):
        config = dashboard_mod.build_dashboard_config(
            "card", "entry-1", [_device("1", "reef")],
            _settings(),
        )
        text = json.dumps(config)
        self.assertIn("climate.heater", text)
        self.assertIn("button.feeder", text)
        self.assertIn("tank.jpg", text)

    def test_generated_cards_carry_marker(self):
        config = dashboard_mod.build_dashboard_config(
            "card", "entry-1", [_device("1", "reef")],
            _settings(),
        )
        cards = view_cards(config["views"][0])
        custom = [c for c in cards
                  if str(c.get("type", "")).startswith("custom:")]
        self.assertTrue(custom)
        self.assertTrue(all(
            c.get("seneye_generated") is True for c in custom
        ))


class TankPickOptionsTests(unittest.TestCase):
    def _entry(self, options=None):
        entry = FakeEntry(options=options or {})

        class Device:
            def __init__(self, description):
                self.description = description

        class Coordinator:
            data = {"1": Device("Reef Tank"),
                    "2": Device("Home Tank")}

        entry.runtime_data = Coordinator()
        return entry

    def test_form_offers_tanks_and_save_keeps_picks(self):
        entry = self._entry()
        flow = config_flow.SeneyeConfigFlow \
            .async_get_options_flow(entry)
        result = asyncio.run(flow.async_step_card_look())
        schema = result["data_schema"]
        schema = getattr(schema, "schema", schema)
        fields = {key.key: value for key, value in schema.items()}
        for field in ("dashboard_heater_tank",
                      "dashboard_feed_tank",
                      "dashboard_photo_tank"):
            self.assertIn(field, fields)
            self.assertEqual(
                fields[field].selector_name, "SelectSelector"
            )
        created = asyncio.run(flow.async_step_card_look({
            "dashboard_heater_entity": "climate.heater",
            "dashboard_heater_tank": "2",
            "dashboard_feed_tank": "1",
            "dashboard_photo_tank": "",
        }))
        self.assertEqual(created["type"], "create_entry")
        self.assertEqual(
            created["data"]["dashboard_heater_tank"], "2"
        )
        self.assertEqual(
            created["data"]["dashboard_feed_tank"], "1"
        )
        self.assertEqual(
            created["data"]["dashboard_photo_tank"], ""
        )

    def test_invalid_tank_pick_errors_and_partial_keeps(self):
        entry = self._entry(
            {"dashboard_heater_tank": "2"}
        )
        flow = config_flow.SeneyeConfigFlow \
            .async_get_options_flow(entry)
        created = asyncio.run(flow.async_step_card_look({
            "dashboard_heater_tank": "99",
        }))
        self.assertEqual(created["type"], "form")
        self.assertIn(
            "dashboard_heater_tank", created["errors"]
        )
        # Partial submit keeps the stored tank pick.
        created = asyncio.run(flow.async_step_card_look({}))
        self.assertEqual(
            created["data"]["dashboard_heater_tank"], "2"
        )

    def test_stored_pick_survives_unloaded_coordinator(self):
        entry = FakeEntry(
            options={"dashboard_heater_tank": "7"}
        )
        flow = config_flow.SeneyeConfigFlow \
            .async_get_options_flow(entry)
        created = asyncio.run(flow.async_step_card_look({}))
        self.assertEqual(
            created["data"]["dashboard_heater_tank"], "7"
        )


if __name__ == "__main__":
    unittest.main()
