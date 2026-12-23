"""Node render tests for the Seneye card editors (v0.5.3).

Tester report: "Still no area in UI config of card to add
entity so readings in card. Unusable." Every card editor must
show ha-entity-picker fields for the entities it reads,
auto-fill them from Seneye entities in hass.states, and save
picks into config.entities. Skipped when node is absent.
"""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

CARD_JS = (
    Path(__file__).resolve().parents[1]
    / "custom_components" / "seneye" / "frontend" / "seneye-card.js"
)

HARNESS = r"""
const fs = require("fs");
class FakeEl {
  constructor(tag) {
    this.tagName = tag; this.dataset = {}; this.listeners = {};
    this.children = []; this._html = "";
  }
  set innerHTML(html) {
    this._html = html;
    this.pickers = [];
    const code = /<input id="slide-code"[^>]*value="([^"]*)"/.exec(html);
    this.codeInput = code ? new FakeEl("input") : null;
    if (this.codeInput) {
      this.codeInput.value = code[1];
      this.codeInput.focused = false;
      this.codeInput.focus = () => { this.codeInput.focused = true; };
      this.codeInput.setSelectionRange = (a, b) => {
        this.codeInput.selection = [a, b]; };
    }
    this.selects = [];
    const sre = /<select([^>]*)>/g;
    let sm;
    while ((sm = sre.exec(html))) {
      const sel = new FakeEl("select");
      const sid = /id="([^"]+)"/.exec(sm[1]);
      if (sid) sel.id = sid[1];
      const dkey = /data-entity-select="([^"]+)"/.exec(sm[1]);
      if (dkey) sel.dataset.entitySelect = dkey[1];
      sel.value = "";
      this.selects.push(sel);
    }
    const re = /<ha-entity-picker([^>]*)>/g;
    let m;
    while ((m = re.exec(html))) {
      const picker = new FakeEl("ha-entity-picker");
      const key = /data-entity-key="([^"]+)"/.exec(m[1]);
      if (key) picker.dataset.entityKey = key[1];
      const id = /id="([^"]+)"/.exec(m[1]);
      if (id) picker.id = id[1];
      this.pickers.push(picker);
    }
  }
  get innerHTML() { return this._html; }
  querySelectorAll(sel) {
    if (sel.includes("data-entity-select")) {
      return (this.selects || []).filter(
        (el) => el.dataset.entitySelect);
    }
    if (sel.includes("ha-entity-picker")) {
      return (this.pickers || []).filter((p) =>
        !sel.includes("[data-entity-key]") || p.dataset.entityKey);
    }
    return [];
  }
  querySelector(sel) {
    if (sel === "#slide-code") return this.codeInput || null;
    if (sel.startsWith("#")) {
      return (this.pickers || []).find((p) => p.id === sel.slice(1))
        || (this.selects || []).find((el) => el.id === sel.slice(1))
        || null;
    }
    return null;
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
  attachShadow() { this.shadowRoot = new FakeEl("shadow"); return this.shadowRoot; }
  dispatchEvent(event) { this.events.push(event); return true; }
}
global.HTMLElement = HTMLElement;
global.CustomEvent = class { constructor(type, init) {
  this.type = type; this.detail = init.detail; } };
global.window = globalThis;
const registry = new Map([["home-assistant", class {}],
  ["ha-entity-picker", class {}]]);
global.customElements = {
  get: (tag) => registry.get(tag),
  define: (tag, cls) => registry.set(tag, cls),
  whenDefined: () => Promise.resolve(),
};
global.document = { createElement: (tag) => new (registry.get(tag))() };
eval(fs.readFileSync(process.argv[1], "utf8"));

const states = {};
for (const key of ["temperature","ph","nh3","nh4","o2","light","lux",
  "par","kelvin","light_red","light_green","light_blue",
  "lux_light_red","lux_light_green","lux_light_blue","status",
  "slide_days_left","slide_expires","last_reading",
  "temperature_safe_min","temperature_safe_max","ph_safe_min",
  "ph_safe_max","nh3_safe_max","o2_safe_min"]) {
  states[`sensor.reef_${key}`] = { state: "1", attributes: {} };
}
for (const key of ["disconnected","out_of_water","wrong_slide",
  "slide_expired","stale_readings"]) {
  states[`binary_sensor.reef_${key}`] = { state: "off", attributes: {} };
}
states["switch.reef_maintenance"] = { state: "off", attributes: {} };
states["text.reef_activate_slide"] = { state: "", attributes: {} };
// One Reef tank (with a stale Light entity on it: Reef has
// no Light, so it must never fill or be offered).
const entities = {};
for (const id of Object.keys(states)) {
  entities[id] = { platform: "seneye", device_id: "dev-reef" };
}
const hass = { states, language: "en", entities,
  devices: { "dev-reef": { name: "Seneye Reef",
    model: "Seneye Reef" } } };
// Two tanks: a second tank must not steal picks, and with
// nothing picked auto-fill must fill nothing at all.
const hassMulti = {
  language: "en",
  states: { ...states,
    "sensor.other_temperature": { state: "2", attributes: {} },
    "sensor.other_ph": { state: "7", attributes: {} },
    "sensor.other_light": { state: "50", attributes: {} } },
  entities: { ...entities,
    "sensor.other_temperature":
      { platform: "seneye", device_id: "dev-other" },
    "sensor.other_ph":
      { platform: "seneye", device_id: "dev-other" },
    "sensor.other_light":
      { platform: "seneye", device_id: "dev-other" } },
  devices: { ...hass.devices,
    "dev-other": { name: "Seneye Home", model: "Seneye Home" } },
};

const out = {};
for (const tag of ["seneye-card","seneye-readings-card",
  "seneye-light-card","seneye-status-card","seneye-compact-card",
  "seneye-graph-card"]) {
  const editor = document.createElement(`${tag}-editor`);
  editor.hass = hass;
  editor.setConfig({ type: `custom:${tag}`, language: "en" });
  const changed = editor.events.filter(
    (e) => e.type === "config-changed");
  const config = changed.length
    ? changed[changed.length - 1].detail.config : editor._config;
  const pickers = editor.shadowRoot.querySelectorAll(
    "ha-entity-picker[data-entity-key]");
  out[tag] = {
    htmlPickers: (editor.shadowRoot.innerHTML
      .match(/<ha-entity-picker/g) || []).length,
    pickerKeys: pickers.map((p) => p.dataset.entityKey),
    pickerValues: Object.fromEntries(
      pickers.map((p) => [p.dataset.entityKey, p.value])),
    entities: config.entities || {},
  };
  // Roundtrip: change then clear the first picker.
  const first = pickers[0];
  first.fire("value-changed",
    { detail: { value: "sensor.picked_one" }, stopPropagation() {} });
  let last = editor.events[editor.events.length - 1].detail.config;
  out[tag].afterPick = last.entities[first.dataset.entityKey];
  const again = editor.shadowRoot.querySelectorAll(
    "ha-entity-picker[data-entity-key]")[0];
  again.fire("value-changed",
    { detail: { value: "" }, stopPropagation() {} });
  last = editor.events[editor.events.length - 1].detail.config;
  out[tag].afterClear = last.entities[first.dataset.entityKey] || null;
  out[tag].clearedEntities = last.cleared_entities || [];
  // UI after clearing: picker shows empty, not auto-filled back.
  out[tag].pickerAfterClear = editor.shadowRoot.querySelectorAll(
    "ha-entity-picker[data-entity-key]")[0].value;
  // Reopen the editor with the saved config: still cleared,
  // auto-fill must not refill it.
  const reopened = document.createElement(`${tag}-editor`);
  reopened.hass = hass;
  reopened.setConfig(JSON.parse(JSON.stringify(last)));
  const reopenedConfig = reopened.events.length
    ? reopened.events[reopened.events.length - 1].detail.config
    : reopened._config;
  out[tag].reopenPicker = reopened.shadowRoot.querySelectorAll(
    "ha-entity-picker[data-entity-key]")[0].value;
  out[tag].reopenEntity =
    reopenedConfig.entities?.[first.dataset.entityKey] || null;
  out[tag].reopenCleared = reopenedConfig.cleared_entities || [];
}
// Existing pick wins and steers auto-fill to the same tank.
const editor = document.createElement("seneye-card-editor");
editor.hass = hassMulti;
editor.setConfig({ type: "custom:seneye-card",
  entities: { temperature: "sensor.reef_temperature" } });
out.existing = editor.events[editor.events.length - 1]
  .detail.config.entities;
// Demo stub: hint shown, nothing auto-filled/saved.
const demoEditor = document.createElement("seneye-card-editor");
demoEditor.hass = hass;
demoEditor.setConfig({ type: "custom:seneye-card", demo: true,
  name: "Reef Tank", language: "en" });
out.demo = {
  html: demoEditor.shadowRoot.innerHTML,
  changed: demoEditor.events.filter(
    (e) => e.type === "config-changed").length,
};
// Slide code survives a hass re-render, focus included.
const card = document.createElement("seneye-status-card");
card.setConfig({ type: "custom:seneye-status-card",
  entities: { status: "sensor.reef_status",
    slide_days_left: "sensor.reef_slide_days_left",
    activate_slide: "text.reef_activate_slide" } });
card.hass = hass;
let codeInput = card.shadowRoot.querySelector("#slide-code");
codeInput.value = "ABC123";
codeInput.fire("input", {});
card.shadowRoot.activeElement = codeInput;
codeInput.selectionStart = 3;
codeInput.selectionEnd = 3;
card.hass = hass;  // re-render
codeInput = card.shadowRoot.querySelector("#slide-code");
out.slideCode = {
  value: codeInput.value,
  focused: !!codeInput.focused,
  selection: codeInput.selection || null,
};
// Rings/gauges look: demo renders dials + trend arrows +
// slide ring; tiles default unchanged; editor has Look pick.
for (const look of [undefined, "tiles", "rings", "gauges", "bogus"]) {
  const demoCard = document.createElement("seneye-card");
  demoCard.setConfig({ type: "custom:seneye-card", demo: true,
    language: "en", ...(look ? { look } : {}) });
  demoCard.hass = hass;
  const html = demoCard.shadowRoot.innerHTML;
  out[`look_${look || "default"}`] = {
    dials: (html.match(/class="tile dial/g) || []).length,
    tiles: (html.match(/class="tile (good|bad|")/g) || []).length,
    slideRing: html.includes('class="slide-ring'),
    slideBar: html.includes('class="bar"'),
    trendUp: html.includes("↗"), trendDown: html.includes("↘"),
    badDial: html.includes("dial rings bad") ||
      html.includes("dial gauges bad"),
  };
}
// Slide ring warns in last 7 days, red at 0.
for (const days of ["23", "7", "0", "45", "-3"]) {
  const slideCard = document.createElement("seneye-status-card");
  slideCard.setConfig({ type: "custom:seneye-status-card",
    look: "rings",
    entities: { slide_days_left: "sensor.slide_days" } });
  slideCard.hass = { language: "en", states: {
    "sensor.slide_days": { state: days, attributes: {} } } };
  const slideHtml = slideCard.shadowRoot.innerHTML;
  out[`slide_${days}`] = slideHtml
    .match(/class="slide-ring (\w+)"/)?.[1] || null;
  out[`slideAria_${days}`] = slideHtml
    .match(/aria-valuenow="([^"]+)"/)?.[1] || null;
}
const lookEditor = document.createElement("seneye-card-editor");
lookEditor.hass = hass;
lookEditor.setConfig({ type: "custom:seneye-card", look: "rings" });
out.lookEditor = lookEditor.shadowRoot.innerHTML
  .includes('<select id="look">');
// Device picker: at top, fills entities from that device,
// turns demo off.
const devEditor = document.createElement("seneye-card-editor");
devEditor.hass = hassMulti;
devEditor.setConfig({ type: "custom:seneye-card", demo: true,
  name: "Reef Tank", language: "en" });
const devHtml = devEditor.shadowRoot.innerHTML;
const devSelect = devEditor.shadowRoot.querySelector("#seneye_device");
devSelect.value = "dev-other";
devSelect.fire("change", { target: devSelect });
let devLast = devEditor.events[devEditor.events.length - 1]
  .detail.config;
out.devicePick = {
  deviceFirst: devHtml.indexOf("Seneye device") >= 0 &&
    devHtml.indexOf("Seneye device") <
      devHtml.indexOf("Tank name"),
  hasReef: devHtml.includes("Seneye Reef"),
  temperature: devLast.entities?.temperature || null,
  demo: devLast.demo ?? null,
  deviceId: devLast.device_id || null,
};
// Picking one entity in demo also turns demo off.
const pickEditor = document.createElement("seneye-card-editor");
pickEditor.hass = hass;
pickEditor.setConfig({ type: "custom:seneye-card", demo: true });
pickEditor.shadowRoot
  .querySelectorAll("ha-entity-picker[data-entity-key]")[0]
  .fire("value-changed", { detail: { value: "sensor.reef_temperature" },
    stopPropagation() {} });
out.demoPick = pickEditor.events[pickEditor.events.length - 1]
  .detail.config;
// Spectrum graphs: real RGB draws bars, unavailable RGB
// says so in place, no RGB entities stays clean, and the
// show_spectrum tick hides them. Editor offers the tick.
function spectrumCard(config, rgbState) {
  const c = document.createElement("seneye-light-card");
  c.setConfig({ type: "custom:seneye-light-card", ...config });
  const st = {};
  for (const key of ["par", "lux", "kelvin", "light"]) {
    st[`sensor.reef_${key}`] = { state: "1", attributes: {} };
  }
  if (rgbState !== null) {
    for (const key of ["light_red", "light_green", "light_blue"]) {
      const v = typeof rgbState === "object"
        ? rgbState[key] : rgbState;
      st[`sensor.reef_${key}`] = { state: v, attributes: {
        widget: "par",
        measured_at: new Date(Date.now() - 12 * 60000)
          .toISOString(),
      } };
    }
  }
  c.hass = { language: "en", states: st };
  return c.shadowRoot.innerHTML;
}
const rgbEntities = { par: "sensor.reef_par", lux: "sensor.reef_lux",
  kelvin: "sensor.reef_kelvin", light: "sensor.reef_light",
  light_red: "sensor.reef_light_red",
  light_green: "sensor.reef_light_green",
  light_blue: "sensor.reef_light_blue" };
// Stale demo:true with real entities must not hide real data.
out.demoReal = (() => {
  const c = document.createElement("seneye-card");
  c.setConfig({ type: "custom:seneye-card", demo: true,
    entities: { temperature: "sensor.reef_temperature" } });
  c.hass = { language: "en", states: {
    "sensor.reef_temperature":
      { state: "25.5", attributes: { unit_of_measurement: "°C" } } } };
  const html = c.shadowRoot.innerHTML;
  return html.includes("25.5") && !html.includes("DEMO");
})();
out.spectrum = {
  real: spectrumCard({ entities: rgbEntities }, "50")
    .includes("PAR spectrum"),
  // Tester R50 G100 B83: bars at exactly those percentages,
  // no generic curve and no nm axis.
  bars: (() => {
    const html = spectrumCard({ entities: rgbEntities },
      { light_red: "50", light_green: "100",
        light_blue: "83" });
    return html.includes("R 50%") && html.includes("G 100%")
      && html.includes("B 83%")
      && html.includes("As reported by Seneye")
      && !html.includes("curve") && !html.includes(">550<");
  })(),
  unavailable: spectrumCard({ entities: rgbEntities }, "unavailable")
    .includes("No spectrum data yet"),
  none: spectrumCard({ entities: { par: "sensor.reef_par" } }, null)
    .includes("PAR spectrum"),
  hidden: spectrumCard(
    { entities: rgbEntities, show_spectrum: false }, "50")
    .includes("PAR spectrum"),
  editorTick: (() => {
    const e = document.createElement("seneye-light-card-editor");
    e.hass = hass;
    e.setConfig({ type: "custom:seneye-light-card" });
    return e.shadowRoot.innerHTML.includes('id="show_spectrum"');
  })(),
};
// Group 4: title from source widget, partial/exact bars,
// measured age. Lux-only data is never titled PAR.
out.spectrumSource = (() => {
  function card(rgb, widget, extraEntities, extraStates) {
    const c = document.createElement("seneye-light-card");
    c.setConfig({ type: "custom:seneye-light-card",
      entities: { ...rgbEntities, ...(extraEntities || {}) } });
    const st = {};
    for (const key of ["par", "lux", "kelvin"]) {
      st[`sensor.reef_${key}`] = { state: "1", attributes: {} };
    }
    for (const [key, v] of Object.entries(rgb)) {
      st[`sensor.reef_${key}`] = { state: v, attributes: {
        widget,
        measured_at: new Date(Date.now() - 12 * 60000)
          .toISOString(),
      } };
    }
    Object.assign(st, extraStates || {});
    c.hass = { language: "en", states: st };
    return c.shadowRoot.innerHTML;
  }
  const luxOnly = card(
    { light_red: "20", light_green: "40", light_blue: "60" },
    "lux");
  const partial = card(
    { light_red: "50.6", light_green: "unavailable",
      light_blue: "120" }, "par");
  const noWidget = (() => {
    const c = document.createElement("seneye-light-card");
    c.setConfig({ type: "custom:seneye-light-card",
      entities: rgbEntities });
    const st = {};
    for (const key of ["light_red", "light_green", "light_blue"]) {
      st[`sensor.reef_${key}`] = { state: "50", attributes: {} };
    }
    c.hass = { language: "en", states: st };
    return c.shadowRoot.innerHTML;
  })();
  return {
    luxOnlyLux: luxOnly.includes("Lux spectrum"),
    luxOnlyPar: luxOnly.includes("PAR spectrum"),
    age: luxOnly.includes("measured 12 min ago"),
    partialExact: partial.includes("R 50.6%"),
    partialMissing: partial.includes("G not reported"),
    partialOver: partial.includes("B 120%"),
    partialPar: partial.includes("PAR spectrum"),
    noWidgetNeutral: noWidget.includes("Light spectrum")
      && !noWidget.includes("PAR spectrum"),
  };
})();
// No ha-entity-picker loaded: native selects still offer a
// place to enter every entity, and picking saves + demo off.
registry.delete("ha-entity-picker");
const fbEditor = document.createElement("seneye-card-editor");
fbEditor.hass = hass;
fbEditor.setConfig({ type: "custom:seneye-card", demo: true });
const fbSelects = fbEditor.shadowRoot
  .querySelectorAll("[data-entity-select]");
const fbTemp = fbSelects.find(
  (el) => el.dataset.entitySelect === "temperature");
fbTemp.value = "sensor.reef_temperature";
fbTemp.fire("change", { target: fbTemp });
out.fallback = {
  selects: fbSelects.length,
  html: fbEditor.shadowRoot.innerHTML.includes(
    'data-entity-select="temperature"'),
  config: fbEditor.events[fbEditor.events.length - 1]
    .detail.config,
};
// Compact card, all metrics ticked: every one shows,
// light metrics included; a ticked metric with no entity
// shows unavailable instead of vanishing.
out.compactAll = (() => {
  const keys = ["temperature","ph","nh3","nh4","o2","par",
    "lux","kelvin","light"];
  const entities = Object.fromEntries(
    keys.map((k) => [k, `sensor.reef_${k}`]));
  const c = document.createElement("seneye-compact-card");
  c.setConfig({ type: "custom:seneye-compact-card",
    readings: keys, entities });
  // No registry/model known: every ticked metric shows.
  c.hass = { language: "en", states };
  const html = c.shadowRoot.innerHTML;
  const missing = document.createElement("seneye-compact-card");
  missing.setConfig({ type: "custom:seneye-compact-card",
    readings: ["temperature", "par"],
    entities: { temperature: "sensor.reef_temperature" } });
  missing.hass = { language: "en", states };
  const missingHtml = missing.shadowRoot.innerHTML;
  return {
    items: (html.match(/class="strip-item/g) || []).length,
    keys: keys.filter((k) => html.includes(`data-key="${k}"`)),
    missingItems:
      (missingHtml.match(/class="strip-item/g) || []).length,
    missingUnavailable: missingHtml.includes("unavailable") &&
      missingHtml.includes('data-key="par"'),
  };
})();

// ---- Group 3: demo / cross-tank / model sets ----
// (fallback-select scenario above removed the picker element)
registry.set("ha-entity-picker", class {});
// Every demo card kind: DEMO badge, no alert, no buttons
// (feed included), no history graph, no "As reported".
out.demoCards = {};
for (const tag of ["seneye-card","seneye-readings-card",
  "seneye-light-card","seneye-status-card",
  "seneye-compact-card","seneye-graph-card"]) {
  const c = document.createElement(tag);
  c.setConfig({ type: `custom:${tag}`, demo: true,
    name: "Reef Tank", language: "en",
    feed_entity: "button.feeder", feed_label: "Feed" });
  c.hass = hass;
  // A tap / graph load in demo must not invent history.
  c._toggleHistory("temperature");
  c._loadHistory("temperature");
  const html = c.shadowRoot.innerHTML;
  out.demoCards[tag] = {
    badge: html.includes("DEMO — sample"),
    alert: html.includes('class="alert"'),
    buttons: html.includes("data-feed") ||
      html.includes("data-maintenance") ||
      html.includes("data-activate") ||
      html.includes('id="slide-code"'),
    asReported: html.includes("As reported by Seneye"),
    history: html.includes("last 24 hours") ||
      html.includes('class="history"') ||
      html.includes("data-graph-reading"),
    lightTile: html.includes('data-key="light"'),
    parTile: html.includes('data-key="par"'),
    luxSpectrum: html.includes("Lux spectrum"),
    demoSpectrumNote: html.includes(
      "Demo sample data — not reported by Seneye"),
    statusPill: html.includes('class="pill good"'),
    lightSection: html.includes(
      '<div class="section">Light</div>'),
  };
}
// Demo editor forces a device pick; a real editor offers no
// demo tick to turn on over real entities.
out.demoEditor = {
  html: demoEditor.shadowRoot.innerHTML,
  demoTick: demoEditor.shadowRoot.innerHTML.includes('id="demo"'),
  deviceRequired: demoEditor.shadowRoot.innerHTML
    .includes('id="seneye_device"'),
};
const realEditor = document.createElement("seneye-card-editor");
realEditor.hass = hass;
realEditor.setConfig({ type: "custom:seneye-card",
  entities: { temperature: "sensor.reef_temperature" } });
out.realEditorDemoTick =
  realEditor.shadowRoot.innerHTML.includes('id="demo"');

// Auto-fill: several tanks + nothing picked fills nothing
// and says pick a device; other-platform suffix twins never
// fill; a same-device tie fills nothing for that field.
function editorWith(h, config) {
  const e = document.createElement("seneye-card-editor");
  e.hass = h;
  e.setConfig(config || { type: "custom:seneye-card" });
  const changed = e.events.filter(
    (ev) => ev.type === "config-changed");
  return { editor: e,
    config: changed.length
      ? changed[changed.length - 1].detail.config : e._config,
    html: e.shadowRoot.innerHTML,
    pickerKeys: e.shadowRoot
      .querySelectorAll("ha-entity-picker[data-entity-key]")
      .map((pk) => pk.dataset.entityKey),
    pickerValues: Object.fromEntries(e.shadowRoot
      .querySelectorAll("ha-entity-picker[data-entity-key]")
      .map((pk) => [pk.dataset.entityKey, pk.value])) };
}
out.multiBlank = editorWith(hassMulti);
out.multiBlank = {
  entities: out.multiBlank.config.entities || {},
  pickMessage: out.multiBlank.html.includes(
    "More than\n      one Seneye tank found") ||
    out.multiBlank.html.includes("one Seneye tank found"),
  tempPicker: out.multiBlank.pickerValues.temperature,
};
const evilHass = {
  language: "en",
  states: {
    "sensor.evil_temperature": { state: "99", attributes: {} },
    "sensor.evil_light": { state: "1", attributes: {} },
    "sensor.evil_status": { state: "Connected", attributes: {} },
    "switch.evil_maintenance": { state: "off", attributes: {} },
  },
  entities: Object.fromEntries(
    ["sensor.evil_temperature", "sensor.evil_light",
     "sensor.evil_status", "switch.evil_maintenance"]
      .map((id) => [id, { platform: "other",
        device_id: "dev-evil" }])),
  devices: { "dev-evil": { name: "Not Seneye" } },
};
const evil = editorWith(evilHass);
out.otherPlatform = {
  entities: evil.config.entities || {},
  tempPicker: evil.pickerValues.temperature,
  deviceOptions: evil.html.includes("Not Seneye"),
};
// Other-platform twin beside the real Seneye device: the
// Seneye entity fills, the twin never does.
const twinHass = {
  language: "en",
  states: { ...states,
    "sensor.evil_temperature": { state: "99", attributes: {} } },
  entities: { ...entities,
    "sensor.evil_temperature":
      { platform: "other", device_id: "dev-evil" } },
  devices: { ...hass.devices,
    "dev-evil": { name: "Not Seneye" } },
};
out.platformTwin = editorWith(twinHass).config.entities || {};
// Same device, two temperature entities: tie -> no fill for
// temperature, other fields still fill from that device.
// Range sensor line beats the number setting (no tie).
const tieHass = {
  language: "en",
  states: { ...states,
    "sensor.tank_temperature": { state: "3", attributes: {} },
    "number.reef_temperature_safe_min_setting":
      { state: "24", attributes: {} } },
  entities: { ...entities,
    "sensor.tank_temperature":
      { platform: "seneye", device_id: "dev-reef" },
    "number.reef_temperature_safe_min_setting":
      { platform: "seneye", device_id: "dev-reef" } },
  devices: hass.devices,
};
out.sameDeviceTie = editorWith(tieHass).config.entities || {};
// Manual other-platform pick anchors nothing: no fill.
out.unanchored = editorWith(hassMulti, {
  type: "custom:seneye-card",
  entities: { temperature: "sensor.evil_temperature" },
}).config.entities || {};

// Device switch replaces whole map + name, resets cleared,
// prunes unsupported readings; duplicate names get id labels.
const switchEditor = document.createElement("seneye-card-editor");
switchEditor.hass = hassMulti;
// Saved cross-tank config: no auto-fill pass before switch.
switchEditor._autofillDone = true;
switchEditor.setConfig({ type: "custom:seneye-card",
  name: "Old Reef Name", device_id: "dev-reef",
  readings: ["temperature", "par", "light"],
  cleared_entities: ["ph"],
  entities: { temperature: "sensor.reef_temperature",
    ph: "sensor.reef_ph", par: "sensor.reef_par",
    status: "sensor.reef_status" } });
const switchSelect =
  switchEditor.shadowRoot.querySelector("#seneye_device");
switchSelect.value = "dev-other";
switchSelect.fire("change", { target: switchSelect });
out.deviceSwitch =
  switchEditor.events[switchEditor.events.length - 1]
    .detail.config;
const dupHass = {
  language: "en",
  states: {
    "sensor.a_temperature": { state: "1", attributes: {} },
    "sensor.b_temperature": { state: "2", attributes: {} } },
  entities: {
    "sensor.a_temperature":
      { platform: "seneye", device_id: "dev-aaa111" },
    "sensor.b_temperature":
      { platform: "seneye", device_id: "dev-bbb222" } },
  devices: {
    "dev-aaa111": { name: "Tank", model: "Seneye Home" },
    "dev-bbb222": { name: "Tank", model: "Seneye Pond" } },
};
out.duplicateNames = editorWith(dupHass).html;
out.staleDevice = editorWith(hassMulti, {
  type: "custom:seneye-card", device_id: "dev-gone",
  entities: { temperature: "sensor.reef_temperature" },
}).html.includes("Picked Seneye device not found");

// Model offers: Reef no Light, Home no PAR; Home lux/kelvin
// only when reported. Auto-fill respects the same sets.
out.reefEditor = (() => {
  const r = editorWith(hass, { type: "custom:seneye-card",
    device_id: "dev-reef" });
  return { pickerKeys: r.pickerKeys,
    entities: r.config.entities || {},
    lightReading: r.html.includes('data-reading="light"'),
    parReading: r.html.includes('data-reading="par"') };
})();
function homeHass(extraKeys) {
  const st = {}; const en = {};
  for (const key of ["temperature","ph","nh3","light","status",
    "light_red","light_green","light_blue", ...extraKeys]) {
    st[`sensor.home_${key}`] = { state: "1", attributes: {} };
    en[`sensor.home_${key}`] =
      { platform: "seneye", device_id: "dev-home" };
  }
  // Stale PAR entity on the Home device: never fill/offer.
  st["sensor.home_par"] = { state: "9", attributes: {} };
  en["sensor.home_par"] =
    { platform: "seneye", device_id: "dev-home" };
  return { language: "en", states: st, entities: en,
    devices: { "dev-home": { name: "Home Tank",
      model: "Seneye Home" } } };
}
out.homeEditor = (() => {
  const r = editorWith(homeHass([]),
    { type: "custom:seneye-card", device_id: "dev-home" });
  return { pickerKeys: r.pickerKeys,
    entities: r.config.entities || {},
    parReading: r.html.includes('data-reading="par"'),
    lightReading: r.html.includes('data-reading="light"'),
    luxReading: r.html.includes('data-reading="lux"'),
    kelvinReading: r.html.includes('data-reading="kelvin"'),
    parSpectrumLabel: r.html.includes("PAR spectrum"),
    // Picker label is source-neutral: the primary spectrum
    // is titled by whichever widget supplied it.
    luxSpectrumLabel: r.html.includes(
      "Spectrum red entity (PAR or Lux, as reported)") };
})();
out.homeLuxEditor = (() => {
  const r = editorWith(homeHass(["lux"]),
    { type: "custom:seneye-card", device_id: "dev-home" });
  return { pickerKeys: r.pickerKeys,
    entities: r.config.entities || {},
    luxReading: r.html.includes('data-reading="lux"'),
    kelvinReading: r.html.includes('data-reading="kelvin"') };
})();
// Compact strip by model: Reef drops ticked Light, Home
// drops ticked PAR and unreported Lux.
function compactKeys(config) {
  const c = document.createElement("seneye-compact-card");
  c.setConfig({ type: "custom:seneye-compact-card", ...config });
  c.hass = { language: "en", states };
  return [...c.shadowRoot.innerHTML
    .matchAll(/data-key="([^"]+)"/g)].map((m) => m[1]);
}
out.compactReef = compactKeys({ model: "reef",
  readings: ["temperature", "light", "par"],
  entities: { temperature: "sensor.reef_temperature",
    light: "sensor.reef_light", par: "sensor.reef_par" } });
out.compactHome = compactKeys({ model: "home",
  readings: ["temperature", "light", "par", "lux"],
  entities: { temperature: "sensor.reef_temperature",
    light: "sensor.reef_light", par: "sensor.reef_par" } });
out.compactHomeLux = compactKeys({ model: "home",
  readings: ["light", "lux", "kelvin"],
  entities: { light: "sensor.reef_light",
    lux: "sensor.reef_lux" } });
// Home light card: Lux spectrum label, never PAR spectrum.
out.homeSpectrum = (() => {
  const c = document.createElement("seneye-light-card");
  c.setConfig({ type: "custom:seneye-light-card", model: "home",
    entities: { light: "sensor.reef_light",
      light_red: "sensor.reef_light_red",
      light_green: "sensor.reef_light_green",
      light_blue: "sensor.reef_light_blue" } });
  c.hass = { language: "en", states };
  const html = c.shadowRoot.innerHTML;
  return { lux: html.includes("Lux spectrum"),
    par: html.includes("PAR spectrum"),
    parTile: html.includes('data-key="par"') };
})();

console.log(JSON.stringify(out));
"""


DEFINE_HARNESS = r"""
const fs = require("fs");
const vm = require("vm");
const code = fs.readFileSync(process.argv[1], "utf8");
function scenario({ haMarker, readyState }) {
  const registry = new Map();
  const timers = [];
  const listeners = {};
  class HTMLElement {}
  const sandbox = {
    console,
    HTMLElement,
    CustomEvent: class { constructor(t, i) { this.type = t; } },
    setTimeout: (fn, ms) => { timers.push(ms); return timers.length; },
    customElements: {
      get: (tag) => registry.get(tag),
      define: (tag, cls) => registry.set(tag, cls),
      whenDefined: () => new Promise(() => {}),  // never resolves
    },
    document: {
      readyState,
      currentScript: { src: "file:///demo/seneye-card.js" },
      createElement: () => ({}),
      querySelector: (sel) =>
        haMarker && sel === "home-assistant" ? {} : null,
      addEventListener: (name, fn) => { listeners[name] = fn; },
    },
  };
  sandbox.window = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(code, sandbox);
  const before = registry.has("seneye-card");
  if (listeners.DOMContentLoaded) listeners.DOMContentLoaded();
  return { before, after: registry.has("seneye-card"), timers };
}
console.log(JSON.stringify({
  // HA page, frontend still booting: no define, no timeout.
  haBooting: scenario({ haMarker: true, readyState: "complete" }),
  // Plain demo page: defines without waiting.
  demo: scenario({ haMarker: false, readyState: "complete" }),
  // Demo page still parsing: defines at DOMContentLoaded.
  demoLoading: scenario({ haMarker: false, readyState: "loading" }),
}));
"""


@unittest.skipUnless(shutil.which("node"), "node not available")
class CardEditorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        proc = subprocess.run(
            ["node", "-e", HARNESS, str(CARD_JS)],
            capture_output=True, text=True, timeout=30,
        )
        assert proc.returncode == 0, proc.stderr
        cls.out = json.loads(proc.stdout)

    def test_every_editor_has_entity_pickers(self):
        expected = {
            "seneye-card": {"temperature", "par", "light_red",
                            "temperature_safe_min", "status",
                            "disconnected", "maintenance_switch",
                            "activate_slide"},
            "seneye-readings-card": {"temperature", "nh3", "o2",
                                     "ph_safe_max"},
            "seneye-light-card": {"par", "lux", "kelvin",
                                  "lux_light_blue"},
            "seneye-status-card": {"status", "slide_days_left",
                                   "slide_expired",
                                   "maintenance_switch"},
            # Reef: PAR/Lux/Kelvin offered, Light never.
            "seneye-compact-card": {"temperature", "ph", "status",
                                    "nh4", "o2", "par", "lux",
                                    "kelvin"},
            "seneye-graph-card": {"temperature", "par",
                                  "o2_safe_min"},
        }
        for tag, keys in expected.items():
            with self.subTest(tag=tag):
                result = self.out[tag]
                self.assertTrue(keys <= set(result["pickerKeys"]))
                self.assertGreaterEqual(
                    result["htmlPickers"], len(result["pickerKeys"]))
                # Auto-filled from hass.states and saved to config.
                for key in keys:
                    self.assertTrue(
                        result["entities"][key].startswith(
                            ("sensor.reef_", "binary_sensor.reef_",
                             "switch.reef_", "text.reef_")),
                        (tag, key, result["entities"].get(key)),
                    )
                    self.assertEqual(
                        result["pickerValues"][key],
                        result["entities"][key],
                    )

    def test_picker_roundtrip_into_config_entities(self):
        for tag, result in self.out.items():
            if not tag.startswith("seneye-"):
                continue
            with self.subTest(tag=tag):
                self.assertEqual(result["afterPick"], "sensor.picked_one")
                self.assertIsNone(result["afterClear"])
                # Clear sticks in the UI and across reopen:
                # remembered in config, never auto-filled back.
                first_key = result["pickerKeys"][0]
                self.assertEqual(result["clearedEntities"], [first_key])
                self.assertEqual(result["pickerAfterClear"], "")
                self.assertEqual(result["reopenPicker"], "")
                self.assertIsNone(result["reopenEntity"])
                self.assertEqual(result["reopenCleared"], [first_key])

    def test_demo_stub_hint_and_no_autofill(self):
        self.assertIn("Demo data is on", self.out["demo"]["html"])
        self.assertIn("Pick your Seneye device",
                      self.out["demo"]["html"])
        self.assertEqual(self.out["demo"]["changed"], 0)

    def test_slide_code_survives_rerender(self):
        self.assertEqual(self.out["slideCode"]["value"], "ABC123")
        self.assertTrue(self.out["slideCode"]["focused"])
        self.assertEqual(self.out["slideCode"]["selection"], [3, 3])

    def test_define_timing_ha_vs_demo(self):
        proc = subprocess.run(
            ["node", "-e", DEFINE_HARNESS, str(CARD_JS)],
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout)
        # HA page: never defines early, no timeout fallback.
        self.assertFalse(out["haBooting"]["before"])
        self.assertFalse(out["haBooting"]["after"])
        self.assertEqual(out["haBooting"]["timers"], [])
        # Demo pages define without <home-assistant>.
        self.assertTrue(out["demo"]["before"])
        self.assertFalse(out["demoLoading"]["before"])
        self.assertTrue(out["demoLoading"]["after"])

    def test_rings_gauges_look(self):
        # Default + explicit tiles + bogus: tiles, no dials,
        # slide bar, exactly as before.
        for key in ("look_default", "look_tiles", "look_bogus"):
            self.assertEqual(self.out[key]["dials"], 0, key)
            self.assertGreater(self.out[key]["tiles"], 0, key)
            self.assertTrue(self.out[key]["slideBar"], key)
            self.assertFalse(self.out[key]["slideRing"], key)
        for key in ("look_rings", "look_gauges"):
            self.assertGreater(self.out[key]["dials"], 0, key)
            self.assertTrue(self.out[key]["slideRing"], key)
            self.assertFalse(self.out[key]["slideBar"], key)
            # Demo never judges: no red dial from sample data.
            self.assertFalse(self.out[key]["badDial"], key)
            self.assertTrue(self.out[key]["trendUp"], key)
            self.assertTrue(self.out[key]["trendDown"], key)
        self.assertEqual(self.out["slide_23"], "good")
        self.assertEqual(self.out["slide_7"], "warn")
        self.assertEqual(self.out["slide_0"], "bad")
        # aria-valuenow clamps to its 0-30 range.
        self.assertEqual(self.out["slideAria_45"], "30")
        self.assertEqual(self.out["slideAria_-3"], "0")
        self.assertTrue(self.out["lookEditor"])

    def test_device_picker_fills_entities_and_kills_demo(self):
        pick = self.out["devicePick"]
        # Device picker is the first field, before tank name.
        self.assertTrue(pick["deviceFirst"])
        self.assertTrue(pick["hasReef"])
        # dev-other only has other_temperature: filled from
        # that device, demo off, device remembered.
        self.assertEqual(pick["temperature"],
                         "sensor.other_temperature")
        self.assertIsNone(pick["demo"])
        self.assertEqual(pick["deviceId"], "dev-other")
        # Picking a single entity in demo turns demo off too.
        self.assertNotIn("demo", self.out["demoPick"])
        self.assertEqual(
            self.out["demoPick"]["entities"]["temperature"],
            "sensor.reef_temperature")

    def test_fallback_selects_without_entity_picker(self):
        fb = self.out["fallback"]
        self.assertGreaterEqual(fb["selects"], 8)
        self.assertTrue(fb["html"])
        self.assertEqual(
            fb["config"]["entities"]["temperature"],
            "sensor.reef_temperature")
        self.assertNotIn("demo", fb["config"])

    def test_existing_entities_win_and_steer_autofill(self):
        self.assertEqual(
            self.out["existing"]["temperature"],
            "sensor.reef_temperature",
        )
        self.assertEqual(
            self.out["existing"]["ph"], "sensor.reef_ph")
    def test_demo_does_not_hide_real_entities(self):
        self.assertTrue(self.out["demoReal"])

    def test_compact_all_metrics_show(self):
        compact = self.out["compactAll"]
        self.assertEqual(compact["items"], 9)
        self.assertEqual(len(compact["keys"]), 9)
        self.assertEqual(compact["missingItems"], 2)
        self.assertTrue(compact["missingUnavailable"])

    def test_demo_badged_no_alert_buttons_history(self):
        for tag, result in self.out["demoCards"].items():
            with self.subTest(tag=tag):
                self.assertTrue(result["badge"])
                self.assertFalse(result["alert"])
                self.assertFalse(result["buttons"])
                self.assertFalse(result["asReported"])
                self.assertFalse(result["history"])
                self.assertFalse(result["statusPill"])
                # Demo models a Reef: PAR tile, no Light tile.
                self.assertFalse(result["lightTile"])
                self.assertFalse(result["lightSection"])
        light = self.out["demoCards"]["seneye-light-card"]
        self.assertTrue(light["parTile"])
        # No Lux spectrum duplicated from the PAR sample.
        self.assertFalse(light["luxSpectrum"])
        self.assertTrue(light["demoSpectrumNote"])
        # Editor forces the device pick in demo; a real card
        # has no demo tick to turn on over its entities.
        self.assertTrue(self.out["demoEditor"]["demoTick"])
        self.assertIn("Do not save it as demo",
                      self.out["demoEditor"]["html"])
        self.assertFalse(self.out["realEditorDemoTick"])

    def test_autofill_same_device_platform_and_ties(self):
        # Several tanks, nothing picked: fill nothing.
        self.assertEqual(self.out["multiBlank"]["entities"], {})
        self.assertEqual(self.out["multiBlank"]["tempPicker"], "")
        self.assertTrue(self.out["multiBlank"]["pickMessage"])
        # Other platforms never fill, whatever the suffix.
        self.assertEqual(self.out["otherPlatform"]["entities"], {})
        self.assertEqual(
            self.out["otherPlatform"]["tempPicker"], "")
        self.assertFalse(self.out["otherPlatform"]["deviceOptions"])
        # Seneye entity wins over an other-platform twin.
        self.assertEqual(
            self.out["platformTwin"]["temperature"],
            "sensor.reef_temperature")
        # Same-device tie: temperature fills nothing, the
        # rest still fills from that one device; the range
        # sensor line beats the number setting.
        tie = self.out["sameDeviceTie"]
        self.assertNotIn("temperature", tie)
        self.assertEqual(tie["ph"], "sensor.reef_ph")
        self.assertEqual(
            tie["temperature_safe_min"],
            "sensor.reef_temperature_safe_min")
        # Unanchored manual pick: nothing fills around it.
        self.assertEqual(
            self.out["unanchored"],
            {"temperature": "sensor.evil_temperature"})

    def test_device_switch_replaces_and_duplicate_names(self):
        switch = self.out["deviceSwitch"]
        # Whole map from the new device: no old-tank keys.
        self.assertEqual(
            switch["entities"],
            {"temperature": "sensor.other_temperature",
             "ph": "sensor.other_ph",
             "light": "sensor.other_light"})
        self.assertEqual(switch["name"], "Seneye Home")
        self.assertEqual(switch["device_id"], "dev-other")
        self.assertEqual(switch["model"], "home")
        self.assertNotIn("cleared_entities", switch)
        self.assertNotIn("demo", switch)
        # PAR reading pruned for Home; Light kept.
        self.assertEqual(
            switch["readings"], ["temperature", "light"])
        html = self.out["duplicateNames"]
        self.assertIn("Tank (dev-aaa111)", html)
        self.assertIn("Tank (dev-bbb222)", html)
        self.assertTrue(self.out["staleDevice"])

    def test_model_metric_offers(self):
        reef = self.out["reefEditor"]
        self.assertNotIn("light", reef["pickerKeys"])
        self.assertIn("par", reef["pickerKeys"])
        self.assertFalse(reef["lightReading"])
        self.assertTrue(reef["parReading"])
        # Stale Light entity on the Reef never fills.
        self.assertNotIn("light", reef["entities"])
        self.assertEqual(
            reef["entities"]["par"], "sensor.reef_par")

        home = self.out["homeEditor"]
        self.assertNotIn("par", home["pickerKeys"])
        self.assertIn("light", home["pickerKeys"])
        self.assertFalse(home["parReading"])
        self.assertTrue(home["lightReading"])
        # Lux/Kelvin unreported on this Home: not offered.
        self.assertNotIn("lux", home["pickerKeys"])
        self.assertNotIn("kelvin", home["pickerKeys"])
        self.assertFalse(home["luxReading"])
        self.assertFalse(home["kelvinReading"])
        # Stale PAR entity on the Home never fills; spectrum
        # pickers are labelled Lux, never PAR.
        self.assertNotIn("par", home["entities"])
        self.assertEqual(
            home["entities"]["light"], "sensor.home_light")
        self.assertFalse(home["parSpectrumLabel"])
        self.assertTrue(home["luxSpectrumLabel"])

        home_lux = self.out["homeLuxEditor"]
        self.assertIn("lux", home_lux["pickerKeys"])
        self.assertTrue(home_lux["luxReading"])
        self.assertEqual(
            home_lux["entities"]["lux"], "sensor.home_lux")
        self.assertNotIn("kelvin", home_lux["pickerKeys"])
        self.assertFalse(home_lux["kelvinReading"])

        # Compact strip drops ticked unsupported metrics.
        self.assertEqual(
            self.out["compactReef"], ["temperature", "par"])
        self.assertEqual(
            self.out["compactHome"], ["temperature", "light"])
        self.assertEqual(
            self.out["compactHomeLux"], ["light", "lux"])
        # Home spectrum graph is Lux, never PAR.
        self.assertTrue(self.out["homeSpectrum"]["lux"])
        self.assertFalse(self.out["homeSpectrum"]["par"])
        self.assertFalse(self.out["homeSpectrum"]["parTile"])

    def test_spectrum_graphs(self):
        spec = self.out["spectrum"]
        self.assertTrue(spec["real"])
        self.assertTrue(spec["bars"])
        self.assertTrue(spec["unavailable"])
        self.assertFalse(spec["none"])
        self.assertFalse(spec["hidden"])
        self.assertTrue(spec["editorTick"])
        # Group 4: source-titled, partial, exact, aged.
        src = self.out["spectrumSource"]
        self.assertTrue(src["luxOnlyLux"])
        self.assertFalse(src["luxOnlyPar"])
        self.assertTrue(src["age"])
        self.assertTrue(src["partialExact"])
        self.assertTrue(src["partialMissing"])
        self.assertTrue(src["partialOver"])
        self.assertTrue(src["partialPar"])
        self.assertTrue(src["noWidgetNeutral"])


if __name__ == "__main__":
    unittest.main()

