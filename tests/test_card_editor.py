"""Node render tests for the Seneye card editors (v0.5.3).

Tester report: "Still no area in UI config of card to add
entity so readings in card. Unusable." Every card editor must
show ha-entity-picker fields for the entities it reads,
auto-fill them from Seneye entities in hass.states, and save
picks into config.entities. Skipped when node is absent locally; CI sets
SENEYE_REQUIRE_NODE=1 so card tests can never silently skip there.
"""

import json
import os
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
    this.children = []; this._html = ""; this.classList = {
      _set: new Set(),
      add: (c) => this.classList._set.add(c),
      contains: (c) => this.classList._set.has(c),
    };
  }
  set innerHTML(html) {
    this._html = html;
    this.elements = [];
    const tagRe = /<(button|input|select|ha-entity-picker|div|span)\b([^>]*)>/g;
    let m;
    while ((m = tagRe.exec(html))) {
      const [, tag, attrs] = m;
      const el = new FakeEl(tag);
      el.attrs = attrs;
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
          /<option value="([^"]*)"([^>]*)>/g)]
          .map((o) => ({ value: o[1],
            selected: /\bselected\b/.test(o[2]) }));
        const chosen = el.options.find((o) => o.selected);
        el.value = chosen ? chosen.value
          : (el.options[0]?.value ?? "");
      }
      if (el.id === "slide-code") {
        el.focused = false;
        el.focus = () => { el.focused = true; };
        el.setSelectionRange = (a, b) => { el.selection = [a, b]; };
      }
      el.focus = el.focus || (() => { el.focused = true; });
      el.setSelectionRange = el.setSelectionRange ||
        ((a, b) => { el.selection = [a, b]; });
      this.elements.push(el);
    }
    this.pickers = this.elements.filter(
      (el) => el.tagName === "ha-entity-picker");
    this.selects = this.elements.filter(
      (el) => el.tagName === "select");
    this.codeInput = this.elements.find(
      (el) => el.id === "slide-code") || null;
  }
  get innerHTML() { return this._html; }
  _matches(el, sel) {
    sel = sel.trim();
    if (sel.startsWith("#")) return el.id === sel.slice(1);
    const attr = /\[([a-z-]+)(?:="([^"]*)")?\]/.exec(sel);
    const before = attr ? sel.slice(0, attr.index) : sel;
    if (before.startsWith(".")) {
      if (!el.classList.contains(before.slice(1))) return false;
    } else if (before && el.tagName !== before) {
      return false;
    }
    if (attr) {
      if (attr[1].startsWith("data-")) {
        const camel = attr[1].slice(5).replace(/-([a-z])/g,
          (_, ch) => ch.toUpperCase());
        if (!(camel in el.dataset)) return false;
        if (attr[2] !== undefined &&
            el.dataset[camel] !== attr[2]) return false;
      } else if (attr[1] === "id") {
        if (el.id !== attr[2]) return false;
      }
    }
    return true;
  }
  querySelectorAll(sel) {
    const parts = sel.split(",");
    return (this.elements || []).filter((el) =>
      parts.some((part) => this._matches(el, part)));
  }
  querySelector(sel) {
    if (sel === "#slide-code") return this.codeInput || null;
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
  attachShadow() { this.shadowRoot = new FakeEl("shadow"); return this.shadowRoot; }
  dispatchEvent(event) { this.events.push(event); return true; }
}
global.HTMLElement = HTMLElement;
global.CustomEvent = class { constructor(type, init) {
  this.type = type; this.detail = init.detail; } };
global.window = globalThis;
global.confirm = () => true;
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
// Write-only text entity: native value None, so the real
// HA state is "unknown", never "".
states["text.reef_activate_slide"] =
  { state: "unknown", attributes: {} };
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
// Legacy saved demo:true in the editor: no demo hint or
// tick, auto-fill fills the one real tank and the saved
// config drops the demo flag.
const demoEditor = document.createElement("seneye-card-editor");
demoEditor.hass = hass;
demoEditor.setConfig({ type: "custom:seneye-card", demo: true,
  name: "Reef Tank", language: "en" });
out.demo = {
  html: demoEditor.shadowRoot.innerHTML,
  changed: demoEditor.events.filter(
    (e) => e.type === "config-changed").length,
  config: demoEditor.events.length
    ? demoEditor.events[demoEditor.events.length - 1]
        .detail.config : demoEditor._config,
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
// Rings/gauges look: real entities render dials + trend
// arrows + slide ring; tiles default unchanged; editor
// has Look pick.
const lookEntities = {};
for (const key of ["temperature","ph","nh3","nh4","o2","par",
  "lux","kelvin","light_red","light_green","light_blue",
  "status","slide_days_left","temperature_safe_min",
  "temperature_safe_max","ph_safe_min","ph_safe_max",
  "nh3_safe_max","o2_safe_min"]) {
  lookEntities[key] = `sensor.reef_${key}`;
}
const lookStates = { ...states,
  "sensor.reef_temperature": { state: "25.5", attributes: {
    unit_of_measurement: "°C", trend: 1 } },
  "sensor.reef_ph": { state: "8.1", attributes: { trend: -1 } },
  "sensor.reef_nh3": { state: "0.008", attributes: {} },
  "sensor.reef_o2": { state: "7.7", attributes: {} },
  "sensor.reef_slide_days_left": { state: "23", attributes: {} },
  "sensor.reef_status": { state: "Connected", attributes: {} },
  "sensor.reef_temperature_safe_min": { state: "24",
    attributes: { confirmed: true } },
  "sensor.reef_temperature_safe_max": { state: "27",
    attributes: { confirmed: true } },
  "sensor.reef_ph_safe_min": { state: "7.8",
    attributes: { confirmed: true } },
  "sensor.reef_ph_safe_max": { state: "8.5",
    attributes: { confirmed: true } },
  "sensor.reef_nh3_safe_max": { state: "0.02",
    attributes: { confirmed: true } },
  "sensor.reef_o2_safe_min": { state: "6.5",
    attributes: { confirmed: true } },
};
for (const look of [undefined, "tiles", "rings", "gauges", "bogus"]) {
  const lookCard = document.createElement("seneye-card");
  lookCard.setConfig({ type: "custom:seneye-card",
    model: "reef", entities: lookEntities,
    language: "en", ...(look ? { look } : {}) });
  lookCard.hass = { ...hass, states: lookStates };
  const html = lookCard.shadowRoot.innerHTML;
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
    .match(/class="bar"[^>]*>\s*<div class="(\w+)"/)?.[1] || null;
  out[`slideAria_${days}`] = slideHtml
    .match(/aria-valuenow="([^"]+)"/)?.[1] || null;
}
const lookEditor = document.createElement("seneye-card-editor");
lookEditor.hass = hass;
lookEditor.setConfig({ type: "custom:seneye-card", look: "rings" });
out.lookEditor = lookEditor.shadowRoot.innerHTML
  .includes('<select id="look">');
// Device picker: at top, fills entities from that device;
// a legacy demo flag is dropped from the saved config.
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
// Picking one entity with a legacy demo flag drops it too.
const pickEditor = document.createElement("seneye-card-editor");
pickEditor.hass = hass;
pickEditor.setConfig({ type: "custom:seneye-card", demo: true });
pickEditor.shadowRoot
  .querySelectorAll("ha-entity-picker[data-entity-key]")[0]
  .fire("value-changed", { detail: { value: "sensor.reef_temperature" },
    stopPropagation() {} });
out.demoPick = pickEditor.events[pickEditor.events.length - 1]
  .detail.config;
// Spectrum graphs: real RGB draws the B/G/R curve,
// unavailable RGB says so in place with the reason, no RGB
// entities shows the honest placeholder (never silently
// absent), and the show_spectrum tick hides them.
function spectrumCard(config, rgbState) {
  const c = document.createElement("seneye-light-card");
  c.setConfig({ type: "custom:seneye-light-card", ...config });
  const st = {};
  for (const key of ["par", "lux", "kelvin", "light"]) {
    st[`sensor.reef_${key}`] = { state: "1", attributes: {} };
  }
  if (rgbState !== null) {
    // One timestamp for every channel: calling Date.now()
    // per channel can cross a millisecond boundary and
    // the card then honestly reports different times.
    const measuredAt = new Date(Date.now() - 12 * 60000)
      .toISOString();
    for (const key of ["light_red", "light_green", "light_blue"]) {
      const v = typeof rgbState === "object"
        ? rgbState[key] : rgbState;
      st[`sensor.reef_${key}`] = { state: v, attributes: {
        widget: "par",
        measured_at: measuredAt,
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
    .includes("RAW Spectrum (PAR)"),
  // Tester R50 G100 B83: curve through the points in
  // blue, green, red order at exactly those percentages,
  // no reference overlay, no nm axis.
  curve: (() => {
    const html = spectrumCard({ entities: rgbEntities },
      { light_red: "50", light_green: "100",
        light_blue: "83" });
    return html.includes("R 50%") && html.includes("G 100%")
      && html.includes("B 83%")
      && html.indexOf("B 83%") < html.indexOf("G 100%")
      && html.indexOf("G 100%") < html.indexOf("R 50%")
      && !html.includes("curve connects those three reported points")
      && !html.includes("not a measured wavelength spectrum")
      && !html.includes("polyline") && !html.includes(">550<")
      && !html.includes("#e8e8e8")
      && html.includes("seneye-spectrum-gradient");
  })(),
  zero: (() => {
    const html = spectrumCard({ entities: rgbEntities },
      { light_red: "0", light_green: "0", light_blue: "0" });
    return html.includes("B 0%") && html.includes("G 0%")
      && html.includes("R 0%") && !html.includes("#e8e8e8");
  })(),
  unavailable: spectrumCard({ entities: rgbEntities }, "unavailable")
    .includes("No spectrum data yet"),
  none: (() => {
    const html = spectrumCard(
      { entities: { par: "sensor.reef_par" } }, null);
    return html.includes("No spectrum data yet")
      && html.includes("not set up")
      && !html.includes("RAW Spectrum (PAR)");
  })(),
  hidden: spectrumCard(
    { entities: rgbEntities, show_spectrum: false }, "50")
    .includes("RAW Spectrum (PAR)"),
  editorTick: (() => {
    const e = document.createElement("seneye-light-card-editor");
    e.hass = hass;
    e.setConfig({ type: "custom:seneye-light-card" });
    return e.shadowRoot.innerHTML.includes('id="show_spectrum"');
  })(),
};
// Anchors + shade: extremities anchored at 0, gradient shade under the curve, no
// anchor on a missing side, flat at 0 with lights off.
// Card plot: left edge x=30, right edge x=312, anchor cy = py(0) = 124.0.
out.spectrumAnchors = (() => {
  const count = (html, needle) => html.split(needle).length - 1;
  const full = spectrumCard({ entities: rgbEntities },
    { light_red: "50", light_green: "100", light_blue: "83" });
  const noBlue = spectrumCard({ entities: rgbEntities },
    { light_red: "50", light_green: "100",
      light_blue: "unavailable" });
  const noRed = spectrumCard({ entities: rgbEntities },
    { light_red: "unavailable", light_green: "100",
      light_blue: "83" });
  const noGreen = spectrumCard({ entities: rgbEntities },
    { light_red: "50", light_green: "unavailable",
      light_blue: "83" });
  const zero = spectrumCard({ entities: rgbEntities },
    { light_red: "0", light_green: "0", light_blue: "0" });
  const greenOnly = spectrumCard({ entities: rgbEntities },
    { light_red: "unavailable", light_green: "40",
      light_blue: "unavailable" });
  return {
    fullAnchors: count(full, 'class="spectrum-anchor"'),
    fullLeft: full.includes(
      '<circle class="spectrum-anchor" cx="30.0" cy="124.0"'),
    fullRight: full.includes(
      '<circle class="spectrum-anchor" cx="312.0" cy="124.0"'),
    fullShade: count(full, 'class="spectrum-shade"'),
    fullShadeFill: full.includes(
      'fill="url(#seneye-spectrum-gradient)" fill-opacity="0.28"'),
    // v0.5.41: caption blurb moved to the info modal.
    fullCaption: !full.includes(
      "edges anchor at 0; points at representative wavelengths"),
    // Colour word over nm on the x-axis; extreme anchors
    // violet (400 nm end) and deep red (700 nm end).
    axisLabels: [">Blue</text>", ">450 nm</text>",
      ">Green</text>", ">530 nm</text>", ">Red</text>",
      ">660 nm</text>"].every((t) => full.includes(t)),
    anchorColours: full.includes('fill="#7e57c2"')
      && full.includes('fill="#b71c1c"'),
    noBlueAnchors: count(noBlue, 'class="spectrum-anchor"'),
    noBlueLeft: noBlue.includes('cx="30.0"'),
    noBlueCaption: !noBlue.includes("right edge anchors at 0")
      && !noBlue.includes("left edge anchors"),
    noRedAnchors: count(noRed, 'class="spectrum-anchor"'),
    noRedRight: noRed.includes('cx="312.0"'),
    noRedCaption: !noRed.includes("left edge anchors at 0"),
    noGreenAnchors: count(noGreen, 'class="spectrum-anchor"'),
    noGreenShade: count(noGreen, 'class="spectrum-shade"'),
    noGreenCaption: !noGreen.includes(
      "no curve across the missing channel"),
    zeroAnchors: count(zero, 'class="spectrum-anchor"'),
    zeroShade: count(zero, 'class="spectrum-shade"'),
    zeroFlat: zero.includes(
        '<circle class="spectrum-anchor" cx="30.0" cy="124.0"')
      && zero.includes(
        '<circle class="spectrum-anchor" cx="312.0" cy="124.0"'),
    greenOnlyAnchor: greenOnly.includes("spectrum-anchor"),
    greenOnlyShade: greenOnly.includes("spectrum-shade"),
  };
})();
// Group 4: title from source widget, partial/exact curve,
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
    const measuredAt = new Date(Date.now() - 12 * 60000)
      .toISOString();
    for (const [key, v] of Object.entries(rgb)) {
      st[`sensor.reef_${key}`] = { state: v, attributes: {
        widget,
        measured_at: measuredAt,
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
    luxOnlyLux: luxOnly.includes("RAW Spectrum (Lux)"),
    luxOnlyPar: luxOnly.includes("RAW Spectrum (PAR)"),
    age: /measured 1[12] min ago/.test(luxOnly),
    partialExact: partial.includes("R 50.6%"),
    partialMissing: partial.includes("G not reported"),
    // v0.5.41: RGB blurb is in the info modal only.
    partialCaption: !partial.includes(
        "only the two reported points are shown")
      && !partial.includes("three reported points"),
    partialOver: partial.includes("B 120%"),
    partialPar: partial.includes("RAW Spectrum (PAR)"),
    noWidgetNeutral: noWidget.includes("RAW Spectrum")
      && !noWidget.includes("RAW Spectrum (PAR)"),
  };
})();
// No ha-entity-picker loaded: native selects still offer a
// place to enter every entity, and picking saves (legacy
// demo flag dropped).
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

// ---- Group 3: legacy demo / cross-tank / model sets ----
// (fallback-select scenario above removed the picker element)
registry.set("ha-entity-picker", class {});
// Every card kind saved with demo:true and no entities:
// honest placeholders, no sample readings, no DEMO badge,
// no fake status/spectrum/history.
out.demoCards = {};
for (const tag of ["seneye-card","seneye-readings-card",
  "seneye-light-card","seneye-status-card",
  "seneye-compact-card","seneye-graph-card"]) {
  const c = document.createElement(tag);
  c.setConfig({ type: `custom:${tag}`, demo: true,
    name: "Reef Tank", language: "en",
    feed_entity: "button.feeder", feed_label: "Feed" });
  c.hass = hass;
  // A tap / graph load with nothing picked must not invent
  // history: it says the entity is not picked.
  c._toggleHistory("temperature");
  const html = c.shadowRoot.innerHTML;
  out.demoCards[tag] = {
    badge: html.includes("DEMO"),
    sampleValues: [">25.6<", ">12400<", ">16500<", ">182<"]
      .some((v) => html.includes(v)),
    emptyNote: html.includes("No Seneye entities picked yet"),
    placeholder: html.includes("entity not picked"),
    statusPillGood: html.includes('class="pill good"'),
    spectrumNote: html.includes("Demo sample data"),
    feedReason: html.includes("entity not found (button.feeder)"),
  };
}
// Stub configs (card picker preview): no demo flag, no
// entities, honest name; preview renders placeholders.
out.stubConfigs = {};
for (const tag of ["seneye-card","seneye-readings-card",
  "seneye-light-card","seneye-status-card",
  "seneye-compact-card","seneye-graph-card"]) {
  const cls = registry.get(tag);
  const stub = cls.getStubConfig();
  const c = document.createElement(tag);
  c.setConfig({ type: `custom:${tag}`, ...stub });
  c.hass = hass;
  out.stubConfigs[tag] = {
    stub,
    emptyNote: c.shadowRoot.innerHTML.includes(
      "No Seneye entities picked yet"),
    badge: c.shadowRoot.innerHTML.includes("DEMO"),
  };
}
// Legacy demo editor: no demo tick; a real editor neither.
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
// Saved cross-tank config; auto-fill on open only adds
// entities, it must not prune the saved readings pick.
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
    parSpectrumLabel: r.html.includes("RAW Spectrum (PAR)"),
    // Picker label is source-neutral: the primary spectrum
    // is titled by whichever widget supplied it.
    luxSpectrumLabel: r.html.includes(
      "RAW Spectrum (Lux) red entity (PAR or Lux, as reported)") };
})();
out.homeLuxEditor = (() => {
  const r = editorWith(homeHass(["lux"]),
    { type: "custom:seneye-card", device_id: "dev-home" });
  return { pickerKeys: r.pickerKeys,
    entities: r.config.entities || {},
    luxReading: r.html.includes('data-reading="lux"'),
    kelvinReading: r.html.includes('data-reading="kelvin"') };
})();
// Simulated real HA shapes: standard Lux/Kelvin/distinct-Lux
// entities exist hidden on this Home but were never
// reported (unavailable/unknown, no reading attributes;
// status reported_readings does not list them), so the
// editor must not offer or fill them. Existence is not a
// report. Kelvin unknown *with* its kelvin_note (0 in
// darkness) and Lux unavailable while disconnected but
// listed in reported_readings do count as reported.
out.homeReportedEditor = (() => {
  const hidden = homeHass(["lux", "kelvin", "lux_light_red",
    "lux_light_green", "lux_light_blue"]);
  hidden.states["sensor.home_lux"] =
    { state: "unavailable", attributes: {} };
  hidden.states["sensor.home_kelvin"] =
    { state: "unknown", attributes: {} };
  for (const key of ["lux_light_red", "lux_light_green",
      "lux_light_blue"]) {
    hidden.states[`sensor.home_${key}`] =
      { state: "unavailable", attributes: {} };
  }
  hidden.states["sensor.home_status"] = { state: "Connected",
    attributes: { reported_readings:
      ["temperature", "ph", "nh3", "light"] } };
  const r = editorWith(hidden,
    { type: "custom:seneye-card", device_id: "dev-home" });
  const reported = homeHass(["lux", "kelvin"]);
  reported.states["sensor.home_lux"] =
    { state: "unavailable", attributes: {} };
  reported.states["sensor.home_kelvin"] =
    { state: "unknown",
      attributes: { kelvin_note: "0 in darkness" } };
  reported.states["sensor.home_status"] =
    { state: "Disconnected",
      attributes: { reported_readings:
        ["temperature", "light", "lux", "kelvin"] } };
  const r2 = editorWith(reported,
    { type: "custom:seneye-card", device_id: "dev-home" });
  // Generic PUR on Home/Pond: never a picker, reading or
  // saved entity (PUR is a Reef light reading).
  const pur = editorWith(homeHass([]),
    { type: "custom:seneye-card", device_id: "dev-home",
      readings: ["light", "pur"],
      entities: { pur: "sensor.home_pur",
        light: "sensor.home_light" } });
  pur.editor._changed({ name: "Home Tank" });
  const purEvents = pur.editor.events.filter(
    (ev) => ev.type === "config-changed");
  const purConfig = purEvents[purEvents.length - 1]
    .detail.config;
  return {
    hiddenPickerKeys: r.pickerKeys,
    hiddenEntities: r.config.entities || {},
    hiddenLuxReading: r.html.includes('data-reading="lux"'),
    hiddenKelvinReading:
      r.html.includes('data-reading="kelvin"'),
    reportedPickerKeys: r2.pickerKeys,
    reportedEntities: r2.config.entities || {},
    purPicker: pur.pickerKeys.includes("pur"),
    purReading: pur.html.includes('data-reading="pur"'),
    purSaved: "pur" in (purConfig.entities || {}) ||
      (purConfig.readings || []).includes("pur"),
  };
})();
// Card minors (simulated): mixed-widget spectrum channels
// titled honestly, duplicate reading keys deduped, and an
// unreported distinct Lux set not hiding the primary.
out.cardMinors = (() => {
  const mixed = document.createElement("seneye-light-card");
  mixed.setConfig({ type: "custom:seneye-light-card",
    entities: { light_red: "sensor.x_light_red",
      light_green: "sensor.x_light_green",
      light_blue: "sensor.x_light_blue" } });
  mixed.hass = { language: "en", states: {
    "sensor.x_light_red": { state: "50", attributes: {
      widget: "par",
      measured_at: "2026-12-22T00:00:00Z" } },
    "sensor.x_light_green": { state: "60", attributes: {
      widget: "lux",
      measured_at: "2026-12-22T01:00:00Z" } },
    "sensor.x_light_blue": { state: "70", attributes: {
      widget: "par",
      measured_at: "2026-12-22T00:00:00Z" } } } };
  const mixedHtml = mixed.shadowRoot.innerHTML;
  const dup = document.createElement("seneye-readings-card");
  dup.setConfig({ type: "custom:seneye-readings-card",
    readings: ["temperature", "temperature", "ph",
      "temperature"],
    entities: { temperature: "sensor.reef_temperature",
      ph: "sensor.reef_ph" } });
  dup.hass = { language: "en", states };
  const dupHtml = dup.shadowRoot.innerHTML;
  const homeDistinct = document.createElement(
    "seneye-light-card");
  homeDistinct.setConfig({ type: "custom:seneye-light-card",
    model: "home",
    entities: { light_red: "sensor.h_light_red",
      light_green: "sensor.h_light_green",
      light_blue: "sensor.h_light_blue",
      lux_light_red: "sensor.h_lux_light_red",
      lux_light_green: "sensor.h_lux_light_green",
      lux_light_blue: "sensor.h_lux_light_blue" } });
  const hdStates = {};
  for (const [key, v] of [["light_red", "20"],
      ["light_green", "40"], ["light_blue", "60"]]) {
    hdStates[`sensor.h_${key}`] = { state: v,
      attributes: { widget: "lux" } };
  }
  for (const key of ["lux_light_red", "lux_light_green",
      "lux_light_blue"]) {
    hdStates[`sensor.h_${key}`] =
      { state: "unavailable", attributes: {} };
  }
  homeDistinct.hass = { language: "en", states: hdStates };
  const hdHtml = homeDistinct.shadowRoot.innerHTML;
  // Both widgets with identical B/G/R: one spectrum graph,
  // the PAR one; the Lux copy is not drawn again.
  const both = document.createElement("seneye-light-card");
  both.setConfig({ type: "custom:seneye-light-card",
    model: "reef",
    entities: { light_red: "sensor.b_light_red",
      light_green: "sensor.b_light_green",
      light_blue: "sensor.b_light_blue",
      lux_light_red: "sensor.b_lux_light_red",
      lux_light_green: "sensor.b_lux_light_green",
      lux_light_blue: "sensor.b_lux_light_blue" } });
  const bothStates = {};
  for (const [key, v] of [["light_red", "62"],
      ["light_green", "100"], ["light_blue", "85"]]) {
    bothStates[`sensor.b_${key}`] = { state: v,
      attributes: { widget: "par" } };
  }
  for (const [key, v] of [["lux_light_red", "62"],
      ["lux_light_green", "100"], ["lux_light_blue", "85"]]) {
    bothStates[`sensor.b_${key}`] = { state: v,
      attributes: { widget: "lux" } };
  }
  both.hass = { language: "en", states: bothStates };
  const bothHtml = both.shadowRoot.innerHTML;
  // Primary with no data but distinct Lux reporting: the
  // Lux graph is the one shown.
  const luxDistinct = document.createElement(
    "seneye-light-card");
  luxDistinct.setConfig({ type: "custom:seneye-light-card",
    model: "reef",
    entities: { light_red: "sensor.b_light_red",
      light_green: "sensor.b_light_green",
      light_blue: "sensor.b_light_blue",
      lux_light_red: "sensor.b_lux_light_red",
      lux_light_green: "sensor.b_lux_light_green",
      lux_light_blue: "sensor.b_lux_light_blue" } });
  const ldStates = { ...bothStates };
  for (const key of ["light_red", "light_green",
      "light_blue"]) {
    ldStates[`sensor.b_${key}`] = { state: "unavailable",
      attributes: {} };
  }
  luxDistinct.hass = { language: "en", states: ldStates };
  const ldHtml = luxDistinct.shadowRoot.innerHTML;
  return {
    mixedNeutralTitle:
      mixedHtml.includes("<figcaption>RAW Spectrum"),
    mixedNote: mixedHtml.includes("mixed widgets"),
    mixedNoParTitle: !mixedHtml.includes(
      "<figcaption>RAW Spectrum (PAR)"),
    mixedDifferentTimes:
      mixedHtml.includes("different times"),
    duplicateTiles:
      (dupHtml.match(/data-key="temperature"/g) || []).length,
    homePrimaryBars: hdHtml.includes("R 20%") &&
      hdHtml.includes("RAW Spectrum (Lux)"),
    bothOneGraph:
      (bothHtml.match(/class="spectrum-curve"/g) || [])
        .length === 1,
    bothParShown: bothHtml.includes("RAW Spectrum (PAR)"),
    bothLuxHidden: !bothHtml.includes("RAW Spectrum (Lux)"),
    luxDistinctShown: ldHtml.includes("RAW Spectrum (Lux)")
      && (ldHtml.match(/class="spectrum-curve"/g) || [])
        .length === 1,
  };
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
  return { lux: html.includes("RAW Spectrum (Lux)"),
    par: html.includes("RAW Spectrum (PAR)"),
    parTile: html.includes('data-key="par"') };
})();

// ---- Group 5: vanishing / all-clear ----
(async () => {
const tick = () => new Promise((r) => setTimeout(r, 0));
function cardHtml(tag, config, hassObj) {
  const c = document.createElement(tag);
  c.setConfig({ type: `custom:${tag}`, ...config });
  c.hass = hassObj;
  return c;
}
const st = (state, attributes) =>
  ({ state, attributes: attributes || {} });

// Status pill: exact Connected only is green.
out.statusPill = {};
for (const [name, statusState, extra] of [
  ["connected", st("Connected"), {}],
  ["connectedAttrs", st("Connected",
    { disconnected: false, stale: false,
      reading_age_minutes: 5 }), {}],
  ["stale", st("Connected",
    { disconnected: false, stale: true,
      reading_age_minutes: 180 }), {}],
  ["freshUnknown", st("Connected",
    { disconnected: null, stale: null }), {}],
  ["unknown", st("unknown"), {}],
  ["unavailable", st("unavailable"), {}],
  ["offline", st("Offline"), {}],
  ["connectedish", st("Connected-ish"), {}],
  ["disconnected", st("Disconnected"), {}],
  ["attrDisconnected", st("Connected",
    { disconnected: true, stale: false }), {}],
  ["outOfWater", st("Connected",
    { disconnected: false, stale: false,
      out_of_water: true }), {}],
  ["missingEntity", null, {}],
  ["notPicked", undefined, {}],
  ["hidden", st("Connected"), { show_status: false }],
]) {
  const entities = statusState === undefined ? {}
    : { status: "sensor.reef_status" };
  const hassObj = { language: "en", states:
    statusState ? { "sensor.reef_status": statusState } : {} };
  const html = cardHtml("seneye-compact-card",
    { entities, readings: [], ...extra }, hassObj)
    .shadowRoot.innerHTML;
  out.statusPill[name] = {
    good: html.includes('class="pill good"'),
    warn: html.includes('class="pill warn"'),
    bad: html.includes('class="pill bad"'),
    html,
  };
  delete out.statusPill[name].html;
  out.statusPill[name].text =
    (html.match(/<span class="pill [^"]*"[^>]*>([^<]*)<\/span>/) || [])[1] || null;
}

// Problem pills: unavailable/unknown/missing never all-clear.
out.problems = (() => {
  const entities = {
    status: "sensor.reef_status",
    disconnected: "binary_sensor.reef_disconnected",
    out_of_water: "binary_sensor.reef_out_of_water",
    wrong_slide: "binary_sensor.reef_wrong_slide",
    slide_expired: "binary_sensor.reef_slide_expired",
    stale_readings: "binary_sensor.reef_stale_readings",
    slide_days_left: "sensor.reef_slide_days_left",
    last_reading: "sensor.reef_last_reading",
  };
  const hassObj = { language: "en", states: {
    "sensor.reef_status": st("Connected",
      { disconnected: false, stale: true,
        reading_age_minutes: 200 }),
    "binary_sensor.reef_disconnected": st("unavailable"),
    "binary_sensor.reef_out_of_water": st("unknown"),
    // wrong_slide entity missing from hass entirely
    "binary_sensor.reef_slide_expired": st("off"),
    "binary_sensor.reef_stale_readings": st("off"),
    "sensor.reef_slide_days_left": st("10"),
    "sensor.reef_last_reading": st("2026-12-22T00:00:00Z"),
  } };
  const html = cardHtml("seneye-status-card",
    { entities }, hassObj).shadowRoot.innerHTML;
  const noneHtml = cardHtml("seneye-status-card",
    { entities: { status: "sensor.reef_status" } },
    hassObj).shadowRoot.innerHTML;
  return {
    disconnectedWarn: html.includes(
      'data-problem="disconnected"') &&
      html.includes("Disconnected: unavailable"),
    outUnknown: html.includes("Out of water: unknown"),
    wrongMissing: html.includes("Wrong slide: entity not found"),
    expiredOffAbsent: !html.includes(
      'data-problem="slide_expired"'),
    staleFromAttrs: html.includes(
      'data-problem="stale_readings" data-source="status-attributes"') &&
      html.includes("reading age 200 min"),
    noneNotSetUp: noneHtml.includes(
      "Problem sensors not set up"),
    lastFooter: html.includes("Last reading:"),
  };
})();

// Alerts: unavailable reading/range is not in-range.
out.alertUnknown = (() => {
  function readingsHtml(entities, statesObj, extra) {
    return cardHtml("seneye-readings-card",
      { entities, readings: ["temperature"], ...(extra || {}) },
      { language: "en", states: statesObj }).shadowRoot.innerHTML;
  }
  const rangeEntities = {
    temperature: "sensor.t",
    temperature_safe_min: "sensor.tmin",
    temperature_safe_max: "sensor.tmax",
  };
  const inRange = readingsHtml(rangeEntities, {
    "sensor.t": st("25", { unit_of_measurement: "°C" }),
    "sensor.tmin": st("24"), "sensor.tmax": st("27") });
  const rangeUnavailable = readingsHtml(rangeEntities, {
    "sensor.t": st("25"), "sensor.tmin": st("unavailable"),
    "sensor.tmax": st("27") });
  const readingUnavailable = readingsHtml(rangeEntities, {
    "sensor.t": st("unavailable"), "sensor.tmin": st("24"),
    "sensor.tmax": st("27") });
  const noRange = readingsHtml(
    { temperature: "sensor.t" }, { "sensor.t": st("25") });
  const partial = readingsHtml(
    { temperature: "sensor.t",
      temperature_safe_min: "sensor.tmin" },
    { "sensor.t": st("25"), "sensor.tmin": st("24") });
  const outRange = readingsHtml(rangeEntities, {
    "sensor.t": st("30"), "sensor.tmin": st("24"),
    "sensor.tmax": st("27") });
  const statusAlert = cardHtml("seneye-status-card",
    { entities: { ...rangeEntities,
        status: "sensor.reef_status" },
      show_alert: true },
    { language: "en", states: {
      "sensor.t": st("30"), "sensor.tmin": st("24"),
      "sensor.tmax": st("27"),
      "sensor.reef_status": st("Connected") } })
    .shadowRoot.innerHTML;
  return {
    inRangeGood: inRange.includes('class="tile good"'),
    inRangeNoUnknown: !inRange.includes("user limits not checked"),
    rangeUnavailableUnknown:
      rangeUnavailable.includes('class="tile unknown"') &&
      rangeUnavailable.includes("user limits not checked") &&
      !rangeUnavailable.includes('class="tile good"'),
    readingUnavailableUnknown:
      readingUnavailable.includes("user limits not checked") &&
      readingUnavailable.includes("unavailable"),
    noRangeUnknown: noRange.includes("user limits not checked") &&
      noRange.includes("entity not picked"),
    partialUnknown: partial.includes('class="tile unknown"') &&
      !partial.includes('class="tile good"'),
    outRangeBad: outRange.includes('class="tile bad"') &&
      outRange.includes("Outside your user limits"),
    statusNoAlert: !statusAlert.includes('class="alert"'),
  };
})();

// Placeholder tiles on every kind, with the real reason.
out.placeholders = (() => {
  const tempOnly = { temperature: "sensor.reef_temperature" };
  const hassObj = { language: "en", states: {
    "sensor.reef_temperature": st("25") } };
  const full = cardHtml("seneye-card",
    { entities: tempOnly, readings: ["temperature", "par"] },
    hassObj).shadowRoot.innerHTML;
  const readings = cardHtml("seneye-readings-card",
    { entities: tempOnly }, hassObj).shadowRoot.innerHTML;
  const light = cardHtml("seneye-light-card",
    { entities: { par: "sensor.reef_par" } },
    { language: "en", states: {
      "sensor.reef_par": st("100") } }).shadowRoot.innerHTML;
  const rings = cardHtml("seneye-readings-card",
    { entities: tempOnly, look: "rings" },
    hassObj).shadowRoot.innerHTML;
  const compactMissing = cardHtml("seneye-compact-card",
    { entities: { temperature: "sensor.gone" },
      readings: ["temperature"] },
    hassObj).shadowRoot.innerHTML;
  const statusSlide = cardHtml("seneye-status-card",
    { entities: { status: "sensor.reef_status" } },
    { language: "en", states: {
      "sensor.reef_status": st("Connected") } })
    .shadowRoot.innerHTML;
  return {
    fullPar: full.includes('data-key="par"') &&
      full.includes("entity not picked"),
    readingsPh: readings.includes('data-key="ph"') &&
      readings.includes("entity not picked"),
    lightLux: light.includes('data-key="lux"') &&
      light.includes("entity not picked"),
    ringsPh: rings.includes('data-key="ph"'),
    compactNotFound: compactMissing.includes(
      "entity not found (sensor.gone)"),
    slideMissing: statusSlide.includes("slide-missing") &&
      statusSlide.includes("slide_days_left: entity not picked"),
  };
})();

// Slide: expiry rendered, days derived, negative honest.
out.slideInfo = (() => {
  const day = 86400000;
  const future = new Date(Date.now() + 10 * day).toISOString();
  const past25h = new Date(Date.now() - 25 * 3600000).toISOString();
  function slideHtml(entities, statesObj, extra) {
    return cardHtml("seneye-status-card",
      { entities, ...(extra || {}) },
      { language: "en", states: statesObj }).shadowRoot.innerHTML;
  }
  const derived = slideHtml(
    { slide_days_left: "sensor.days",
      slide_expires: "sensor.expires",
      status: "sensor.reef_status" },
    { "sensor.days": st("unavailable"),
      "sensor.expires": st(future),
      "sensor.reef_status": st("Connected") });
  const negative = slideHtml(
    { slide_days_left: "sensor.days",
      slide_expires: "sensor.expires" },
    { "sensor.days": st("-3"),
      "sensor.expires": st(past25h) });
  const expiredDerived = slideHtml(
    { slide_expires: "sensor.expires" },
    { "sensor.expires": st(past25h) });
  const fromAttrs = slideHtml(
    { status: "sensor.reef_status" },
    { "sensor.reef_status": st("Connected",
        { slide_expires: future }) });
  const ringNegative = slideHtml(
    { slide_days_left: "sensor.days" },
    { "sensor.days": st("-3") }, { look: "rings" });
  return {
    derivedDays: derived.includes("10 days left"),
    derivedExpiry: derived.includes(
      `expires ${future.slice(0, 10)}`),
    derivedNote: derived.includes("days derived from expiry"),
    negativeText: negative.includes("expired by 3 days"),
    negativeExpiry: negative.includes(
      `expired ${past25h.slice(0, 10)}`),
    negativeWidth: negative.includes('style="width:0%"'),
    expiredDerived: expiredDerived.includes("expired by 1 day"),
    fromAttrs: fromAttrs.includes("10 days left"),
    ringNegative: ringNegative.includes("expired by 3 days") &&
      ringNegative.includes('class="bad"') && !ringNegative.includes('slide-ring'),
  };
})();

// Graph: picked missing reading, no substitution.
out.graphMissing = await (async () => {
  const calls = [];
  const hassObj = { language: "en",
    states: { "sensor.reef_temperature": st("25") },
    callApi: async (...args) => { calls.push(args); return [[]]; } };
  const c = cardHtml("seneye-graph-card",
    { reading: "ph",
      entities: { temperature: "sensor.reef_temperature" } },
    hassObj);
  await tick();
  const html = c.shadowRoot.innerHTML;
  const home = cardHtml("seneye-graph-card",
    { reading: "par", model: "home",
      entities: { light: "sensor.reef_light" } },
    { language: "en", states: {
        "sensor.reef_light": st("50") },
      callApi: async () => [[]] });
  await tick();
  const homeHtml = home.shadowRoot.innerHTML;
  return {
    pickedPh: html.includes('data-graph-key="ph"') &&
      html.includes("pH:") &&
      html.includes("entity not picked"),
    chipPhActive: html.includes(
      'data-graph-reading="ph"') &&
      html.includes("chip active unavailable"),
    noTempSubstitution: !html.includes(
      'data-graph-key="temperature"'),
    noHistoryCall: calls.length === 0,
    historyReason: html.includes("no other reading substituted"),
    homeParUnsupported: homeHtml.includes(
      'data-graph-key="par"') &&
      homeHtml.includes("not a home reading"),
  };
})();

// Buttons: missing/disabled with reason, domain check,
// service errors surfaced, activate code kept on failure.
out.buttons = await (async () => {
  const missing = cardHtml("seneye-status-card",
    { entities: {
        maintenance_switch: "switch.gone",
        activate_slide: "text.gone" },
      feed_entity: "button.gone" },
    { language: "en", states: {} }).shadowRoot.innerHTML;
  const calls = [];
  const feedCard = (feedId) => cardHtml("seneye-status-card",
    { entities: { status: "sensor.reef_status" },
      feed_entity: feedId },
    { language: "en",
      states: { "sensor.reef_status": st("Connected"),
        [feedId]: st("off") },
      callService: (...args) => { calls.push(args); } });
  const lock = feedCard("lock.door");
  const lockHtml = lock.shadowRoot.innerHTML;
  lock.shadowRoot.querySelector("[data-feed]")
    .fire("click", {});
  const lockCalls = calls.length;
  for (const feedId of ["button.feeder", "switch.pump",
      "input_boolean.feed", "script.feed", "timer.feed"]) {
    const c = feedCard(feedId);
    c.shadowRoot.querySelector("[data-feed]").fire("click", {});
  }
  // Service failure: maintenance.
  const failCard = cardHtml("seneye-status-card",
    { entities: { maintenance_switch: "switch.maint" } },
    { language: "en",
      states: { "switch.maint": st("off") },
      callService: () => Promise.reject(new Error("boom")) });
  failCard.shadowRoot.querySelector("[data-maintenance]")
    .fire("click", {});
  await tick(); await tick();
  const failHtml = failCard.shadowRoot.innerHTML;
  // Activate failure keeps code; success clears it.
  let activateFails = true;
  const actCard = cardHtml("seneye-status-card",
    { entities: { activate_slide: "text.activate" } },
    { language: "en",
      states: { "text.activate": st("unknown") },
      callService: () => activateFails
        ? Promise.reject(new Error("bad code"))
        : Promise.resolve() });
  let code = actCard.shadowRoot.querySelector("#slide-code");
  code.value = "ABC123";
  code.fire("input", {});
  actCard.shadowRoot.querySelector("[data-activate]")
    .fire("click", {});
  await tick(); await tick();
  const actFailHtml = actCard.shadowRoot.innerHTML;
  const actFailCode =
    actCard.shadowRoot.querySelector("#slide-code")?.value;
  activateFails = false;
  actCard.shadowRoot.querySelector("[data-activate]")
    .fire("click", {});
  await tick(); await tick();
  const actOkCode =
    actCard.shadowRoot.querySelector("#slide-code")?.value;
  // Real HA shapes (simulated): activate-slide is a
  // write-only text entity, state "unknown"; maintenance
  // is "unknown" until Seneye reports it. Neither disables
  // its button. Maintenance unknown is an on/off pair
  // calling turn_on/turn_off, never a blind toggle.
  // Unavailable still disables both, with the reason.
  const unknownCalls = [];
  const unknownCard = cardHtml("seneye-status-card",
    { entities: { maintenance_switch: "switch.maint",
        activate_slide: "text.activate" } },
    { language: "en",
      states: { "switch.maint": st("unknown"),
        "text.activate": st("unknown") },
      callService: (...args) => unknownCalls.push(args) });
  const unknownHtml = unknownCard.shadowRoot.innerHTML;
  const maintBtns = unknownCard.shadowRoot
    .querySelectorAll("[data-maintenance]");
  for (const btn of maintBtns) btn.fire("click", {});
  const unavailCard = cardHtml("seneye-status-card",
    { entities: { maintenance_switch: "switch.maint",
        activate_slide: "text.activate" } },
    { language: "en",
      states: { "switch.maint": st("unavailable"),
        "text.activate": st("unavailable") },
      callService: (...args) => unknownCalls.push(args) });
  const unavailHtml = unavailCard.shadowRoot.innerHTML;
  const unavailBtns = [
    ...unavailCard.shadowRoot
      .querySelectorAll("[data-maintenance]"),
    ...unavailCard.shadowRoot
      .querySelectorAll("[data-activate]")];
  for (const btn of unavailBtns) btn.fire("click", {});
  return {
    activateUnknownEnabled:
      !!unknownCard.shadowRoot.querySelector("#slide-code") &&
      !unknownCard.shadowRoot
        .querySelector("[data-activate]").disabled,
    maintenanceUnknownPair:
      maintBtns.length === 2 &&
      maintBtns.every((btn) => !btn.disabled) &&
      unknownHtml.includes("Maintenance on") &&
      unknownHtml.includes("Maintenance off") &&
      unknownHtml.includes("unknown"),
    maintenanceUnknownCalls: unknownCalls.map(
      (c) => `${c[0]}.${c[1]}`),
    unavailableDisabled:
      unavailBtns.length === 2 &&
      unavailBtns.every((btn) => btn.disabled) &&
      !unavailCard.shadowRoot.querySelector("#slide-code") &&
      unavailHtml.includes("unavailable"),
    missingDisabled:
      (missing.match(/disabled/g) || []).length >= 3,
    missingReason: missing.includes(
      "entity not found (switch.gone)") &&
      missing.includes("entity not found (text.gone)") &&
      missing.includes("entity not found (button.gone)"),
    lockDisabled: lockHtml.includes("unsupported feed entity") &&
      lockHtml.includes("disabled"),
    lockNoCall: lockCalls === 0,
    feedServices: calls.map((c) => `${c[0]}.${c[1]}`),
    serviceError: failHtml.includes("service-error") &&
      failHtml.includes("Maintenance failed: boom"),
    activateError: actFailHtml.includes(
      "Activate slide failed: bad code"),
    activateCodeKept: actFailCode === "ABC123",
    activateCodeCleared: actOkCode === "",
  };
})();

// Editor: late hass retry, device list, saved picker values.
out.editorLate = (() => {
  const e = document.createElement("seneye-card-editor");
  e.hass = { language: "en", states: {}, entities: {},
    devices: {} };
  e.setConfig({ type: "custom:seneye-card" });
  const beforeHtml = e.shadowRoot.innerHTML;
  e.hass = hass;
  const changed = e.events.filter(
    (ev) => ev.type === "config-changed");
  const config = changed.length
    ? changed[changed.length - 1].detail.config : e._config;
  const picker = e.shadowRoot
    .querySelectorAll("ha-entity-picker[data-entity-key]")
    .find((pk) => pk.dataset.entityKey === "temperature");
  return {
    beforeNoDevice: beforeHtml.includes(
      "No Seneye device found yet"),
    afterDevice: e.shadowRoot.innerHTML.includes("Seneye Reef"),
    filled: config.entities?.temperature || null,
    pickerSaved: picker?.value || null,
    pickerEqualsSaved: picker?.value ===
      config.entities?.temperature,
  };
})();
out.editorLateEntity = (() => {
  const mk = (keys) => {
    const statesObj = {}; const entities = {};
    for (const key of keys) {
      statesObj[`sensor.reef_${key}`] = st("1");
      entities[`sensor.reef_${key}`] =
        { platform: "seneye", device_id: "dev-reef" };
    }
    return { language: "en", states: statesObj, entities,
      devices: hass.devices };
  };
  const e = document.createElement("seneye-card-editor");
  e.hass = mk(["temperature"]);
  e.setConfig({ type: "custom:seneye-card" });
  const first = e._config.entities?.temperature || null;
  e.hass = mk(["temperature", "ph"]);
  return { first, ph: e._config.entities?.ph || null };
})();

// Editor fields = what the kind renders.
out.editorFields = {};
for (const tag of ["seneye-card", "seneye-readings-card",
    "seneye-light-card", "seneye-status-card",
    "seneye-compact-card", "seneye-graph-card"]) {
  const e = document.createElement(`${tag}-editor`);
  e.hass = hass;
  e.setConfig({ type: `custom:${tag}` });
  const html = e.shadowRoot.innerHTML;
  const keys = e.shadowRoot
    .querySelectorAll("ha-entity-picker[data-entity-key]")
    .map((pk) => pk.dataset.entityKey);
  out.editorFields[tag] = {
    keys,
    alert: html.includes('id="show_alert"'),
    statusToggle: html.includes('id="show_status"'),
    feed: html.includes('id="feed_entity"'),
    buttonsToggle: html.includes('id="hide_buttons"'),
    spectrum: html.includes('id="show_spectrum"'),
    readings: html.includes("data-reading="),
  };
}

// readings: [] honoured in editor and card.
out.readingsEmpty = (() => {
  const e = document.createElement("seneye-readings-card-editor");
  e.hass = hass;
  e.setConfig({ type: "custom:seneye-readings-card",
    readings: ["temperature"] });
  const box = e.shadowRoot.querySelectorAll("[data-reading]")
    .find((b) => b.dataset.reading === "temperature");
  box.checked = false;
  box.fire("change", { target: box });
  const config = e.events[e.events.length - 1].detail.config;
  const reopened = document.createElement(
    "seneye-readings-card-editor");
  reopened.hass = hass;
  reopened.setConfig(JSON.parse(JSON.stringify(config)));
  const checked = reopened.shadowRoot
    .querySelectorAll("[data-reading]")
    .filter((b) => b.checked).length;
  const card = cardHtml("seneye-readings-card",
    { readings: [], entities: {
        temperature: "sensor.reef_temperature" } },
    hass).shadowRoot.innerHTML;
  // Model pruning to empty keeps [].
  const reef = document.createElement("seneye-card-editor");
  reef.hass = hass;
  reef.setConfig({ type: "custom:seneye-card", model: "reef",
    readings: ["light"],
    entities: { temperature: "sensor.reef_temperature" } });
  reef._changed({ name: "Reef" });
  const reefConfig =
    reef.events[reef.events.length - 1].detail.config;
  return {
    saved: config.readings,
    reopenedChecked: checked,
    cardTiles: (card.match(/class="tile/g) || []).length,
    reefPruned: reefConfig.readings,
  };
})();

// Feed picker fallback select + domain explanation.
out.feedFallback = (() => {
  registry.delete("ha-entity-picker");
  const e = document.createElement("seneye-card-editor");
  const feedHass = { language: "en",
    states: { ...states, "button.feeder": st("off"),
      "switch.pump": st("off"), "lock.door": st("locked") },
    entities, devices: hass.devices };
  e.hass = feedHass;
  e.setConfig({ type: "custom:seneye-card",
    entities: { temperature: "sensor.reef_temperature" },
    feed_entity: "lock.door" });
  const html = e.shadowRoot.innerHTML;
  const select = e.shadowRoot.querySelector("#feed_entity");
  const options = (select?.options || []).map((o) => o.value);
  select.value = "switch.pump";
  select.fire("change", { target: select });
  const config = e.events[e.events.length - 1].detail.config;
  registry.set("ha-entity-picker", class {});
  return {
    hasSelect: html.includes('data-feed-select'),
    options,
    unsupportedNote: html.includes("unsupported domain"),
    saved: config.feed_entity || null,
  };
})();

// ---- Group 6: user limits, no invented judgement ----
out.group6 = (() => {
  const rangeEntities = {
    temperature: "sensor.t",
    temperature_safe_min: "sensor.tmin",
    temperature_safe_max: "sensor.tmax",
  };
  function tempHtml(value, confirmed, extra) {
    return cardHtml("seneye-readings-card",
      { entities: rangeEntities, readings: ["temperature"],
        ...(extra || {}) },
      { language: "en", states: {
        "sensor.t": st(String(value),
          { unit_of_measurement: "°C" }),
        "sensor.tmin": st("24", { confirmed }),
        "sensor.tmax": st("27", { confirmed }) } })
      .shadowRoot.innerHTML;
  }
  const unconfirmedOut = tempHtml(30, false);
  const unconfirmedIn = tempHtml(25, false);
  const confirmedOut = tempHtml(30, true);
  const nearBound = tempHtml(26.9, true);
  // Dials: zero empty, no invented full-scales.
  function dialFill(html, key) {
    const chunk = html.split(`data-key="${key}"`)[1] || "";
    const m = chunk.match(
      /class="dial-value"[^>]*stroke-dasharray="([\d.]+)/);
    return m ? parseFloat(m[1]) : null;
  }
  const dials = cardHtml("seneye-readings-card",
    { look: "rings", model: "reef",
      readings: ["temperature", "nh4", "par"],
      entities: { ...rangeEntities,
        nh4: "sensor.nh4", par: "sensor.par" } },
    { language: "en", states: {
      "sensor.t": st("25.5"),
      "sensor.tmin": st("24", { confirmed: true }),
      "sensor.tmax": st("27", { confirmed: true }),
      "sensor.nh4": st("0"), "sensor.par": st("300") } })
    .shadowRoot.innerHTML;
  const lightDial = cardHtml("seneye-light-card",
    { look: "rings", model: "home", readings: ["light"],
      entities: { light: "sensor.light" } },
    { language: "en", states: {
      "sensor.light": st("50") } }).shadowRoot.innerHTML;
  const unconfirmedDial = tempHtml(25.5, false, { look: "rings" });
  // Preset: none by default, chosen label honoured.
  const noPreset = cardHtml("seneye-card",
    { entities: { temperature: "sensor.t" },
      readings: ["temperature"] },
    { language: "en", states: { "sensor.t": st("25") } })
    .shadowRoot.innerHTML;
  const pondPreset = cardHtml("seneye-card",
    { preset: "pond", entities: { temperature: "sensor.t" },
      readings: ["temperature"] },
    { language: "en", states: { "sensor.t": st("25") } })
    .shadowRoot.innerHTML;
  // Slide bar classes at the scheme boundaries.
  function slideBar(days) {
    return cardHtml("seneye-status-card",
      { entities: { slide_days_left: "sensor.days" } },
      { language: "en", states: {
        "sensor.days": st(String(days)) } })
      .shadowRoot.innerHTML;
  }
  return {
    unconfirmedOutUnknown:
      unconfirmedOut.includes('class="tile unknown"') &&
      !unconfirmedOut.includes('class="tile bad"') &&
      !unconfirmedOut.includes('role="alert"') &&
      unconfirmedOut.includes("unconfirmed"),
    unconfirmedInNotGood:
      !unconfirmedIn.includes('class="tile good"'),
    confirmedOutBad:
      confirmedOut.includes('class="tile bad"') &&
      confirmedOut.includes('role="alert"'),
    nearBoundGoodNoWarn:
      nearBound.includes('class="tile good"') &&
      !nearBound.includes("tile warn"),
    tempDialFill: dialFill(dials, "temperature"),
    tempDialBands: dials.includes('class="dial-band good"') &&
      dials.includes('class="dial-band bad"') &&
      dials.includes('class="dial-needle"'),
    nh4ZeroEmpty: dialFill(dials, "nh4") === 0,
    parNoInventedFill: dialFill(dials, "par") === 0,
    lightHalfFill: dialFill(lightDial, "light"),
    unconfirmedDialEmpty:
      dialFill(unconfirmedDial, "temperature") === 0 &&
      unconfirmedDial.includes("ring not filled"),
    noPresetLabel: !noPreset.includes('class="preset"') &&
      noPreset.includes("💧"),
    pondPresetLabel: pondPreset.includes('class="preset"'),
    slide0: slideBar(0).includes('class="bar"') &&
      /class="bad" style="width:0%/.test(slideBar(0)),
    slide1Warn: /class="warn" style="width:/.test(slideBar(1)),
    slide7Warn: /class="warn" style="width:/.test(slideBar(7)),
    slide8Good: /class="good" style="width:/.test(slideBar(8)),
    slideAssumedLabel:
      slideBar(8).includes("assumes a 30-day slide life"),
  };
})();

// ---- Group 8A (simulated): footer version, renamed-entity
// re-resolution, generic readings, alert consolidation,
// range-lines judging scope.
out.group8a = (() => {
  const result = {};
  // Editor footer carries the JS version stamp.
  const footerEditor = document.createElement("seneye-card-editor");
  footerEditor.hass = hass;
  footerEditor.setConfig({ type: "custom:seneye-card" });
  result.footer = footerEditor.shadowRoot.innerHTML
    .match(/Seneye cards v[0-9.]+/)?.[0] || null;
  result.rangeLinesEditor = footerEditor.shadowRoot.innerHTML
    .includes('id="show_range_lines"');

  // Renamed entity: saved id is gone, device_id re-resolves
  // from the device at render time; a manual pick that still
  // exists wins; a cleared picker stays cleared; the saved
  // config is not mutated.
  const renamedStates = {
    "sensor.reef_temperature":
      { state: "26.5", attributes: { unit_of_measurement: "°C" } },
    "sensor.manual_ph":
      { state: "7.1", attributes: {} },
    "sensor.reef_ph":
      { state: "8.8", attributes: {} },
  };
  const renamedEntities = {
    "sensor.reef_temperature":
      { platform: "seneye", device_id: "dev-reef" },
    "sensor.reef_ph":
      { platform: "seneye", device_id: "dev-reef" },
    "sensor.manual_ph":
      { platform: "seneye", device_id: "dev-reef" },
  };
  const renamedHass = { language: "en", states: renamedStates,
    entities: renamedEntities,
    devices: { "dev-reef": { name: "Seneye Reef",
      model: "Seneye Reef" } } };
  const renamedConfig = { type: "custom:seneye-card",
    device_id: "dev-reef", model: "reef",
    readings: ["temperature", "ph"],
    entities: { temperature: "sensor.old_temperature",
      ph: "sensor.manual_ph" } };
  const renamedCard = document.createElement("seneye-card");
  renamedCard.setConfig(renamedConfig);
  renamedCard.hass = renamedHass;
  const renamedHtml = renamedCard.shadowRoot.innerHTML;
  result.renamedShows = renamedHtml.includes("26.5");
  result.manualPickWins = renamedHtml.includes("7.1")
    && !renamedHtml.includes("8.8");
  result.configUnmutated =
    renamedConfig.entities.temperature
      === "sensor.old_temperature";
  const clearedCard = document.createElement("seneye-card");
  clearedCard.setConfig({ type: "custom:seneye-card",
    device_id: "dev-reef", model: "reef",
    readings: ["temperature"], entities: {},
    cleared_entities: ["temperature"] });
  clearedCard.hass = renamedHass;
  result.clearedStaysCleared =
    !clearedCard.shadowRoot.innerHTML.includes("26.5");

  // Generic reading: tile on full + compact, graph title,
  // editor picker + readings tick.
  const genericStates = {
    "sensor.reef_temperature":
      { state: "25.0", attributes: { unit_of_measurement: "°C" } },
    "sensor.reef_co2_level":
      { state: "12.5", attributes: {} },
  };
  const genericEntities = { temperature: "sensor.reef_temperature",
    co2_level: "sensor.reef_co2_level" };
  const genericCard = document.createElement("seneye-card");
  genericCard.setConfig({ type: "custom:seneye-card",
    model: "reef", readings: ["temperature", "co2_level"],
    entities: genericEntities });
  genericCard.hass = { language: "en", states: genericStates };
  const genericHtml = genericCard.shadowRoot.innerHTML;
  result.genericTile = genericHtml.includes("Co2 Level")
    && genericHtml.includes("12.5");
  const genericCompact = document.createElement(
    "seneye-compact-card");
  genericCompact.setConfig({ type: "custom:seneye-compact-card",
    model: "reef", readings: ["temperature", "co2_level"],
    entities: genericEntities });
  genericCompact.hass = { language: "en", states: genericStates };
  result.genericCompact =
    genericCompact.shadowRoot.innerHTML.includes("Co2 Level");
  const genericGraph = document.createElement("seneye-graph-card");
  genericGraph.setConfig({ type: "custom:seneye-graph-card",
    model: "reef", reading: "co2_level",
    entities: genericEntities });
  genericGraph.hass = { language: "en", states: genericStates };
  result.genericGraph =
    genericGraph.shadowRoot.innerHTML.includes("Co2 Level");
  const genericEditor = document.createElement(
    "seneye-card-editor");
  genericEditor.hass = { language: "en", states: genericStates,
    entities: {
      "sensor.reef_temperature":
        { platform: "seneye", device_id: "dev-reef" },
      "sensor.reef_co2_level":
        { platform: "seneye", device_id: "dev-reef" },
    },
    devices: { "dev-reef": { name: "Seneye Reef",
      model: "Seneye Reef" } } };
  genericEditor.setConfig({ type: "custom:seneye-card",
    device_id: "dev-reef", model: "reef",
    readings: ["temperature", "co2_level"],
    entities: genericEntities });
  const genericEditorHtml = genericEditor.shadowRoot.innerHTML;
  result.genericEditorPicker =
    genericEditorHtml.includes('data-entity-key="co2_level"');
  result.genericEditorReading =
    genericEditorHtml.includes('data-reading="co2_level"');

  // Alert: temperature tile unticked still warns; unknowns
  // consolidate to one unconfirmed + one not-checked line.
  const alertCard = document.createElement("seneye-card");
  alertCard.setConfig({ type: "custom:seneye-card",
    model: "reef", readings: ["ph"],
    entities: {
      temperature: "sensor.a_temperature",
      temperature_safe_min: "sensor.a_temperature_safe_min",
      temperature_safe_max: "sensor.a_temperature_safe_max",
      ph: "sensor.a_ph",
      ph_safe_min: "sensor.a_ph_safe_min",
      ph_safe_max: "sensor.a_ph_safe_max",
      nh3: "sensor.a_nh3",
      o2: "sensor.a_o2",
    } });
  alertCard.hass = { language: "en", states: {
    "sensor.a_temperature":
      { state: "30", attributes: { unit_of_measurement: "°C" } },
    "sensor.a_temperature_safe_min":
      { state: "24", attributes: {} },
    "sensor.a_temperature_safe_max":
      { state: "27", attributes: {} },
    "sensor.a_ph": { state: "7", attributes: {} },
    "sensor.a_ph_safe_min":
      { state: "6", attributes: { confirmed: false } },
    "sensor.a_ph_safe_max":
      { state: "8", attributes: { confirmed: false } },
    "sensor.a_nh3": { state: "0.001", attributes: {} },
    "sensor.a_o2": { state: "unavailable", attributes: {} },
  } };
  const alertHtml = alertCard.shadowRoot.innerHTML;
  const count = (text) => alertHtml.split(text).length - 1;
  result.alertUntickedWarns = count("Temperature high") === 1;
  result.alertUnconfirmedOnce =
    count("user limits unconfirmed — not judged; confirm") === 1;
  result.alertUncheckedOnce =
    count("not checked, not shown as in range") === 1;
  result.alertUnknownStripOnce =
    count('class="alert unknown"') === 1;

  // Range lines off alone still judges (tile unknown with no
  // limits); lines + alert both off suppresses judgement.
  function judgeHtml(extra) {
    const c = document.createElement("seneye-card");
    c.setConfig({ type: "custom:seneye-card", model: "reef",
      readings: ["temperature"],
      entities: { temperature: "sensor.a_temperature" },
      ...extra });
    c.hass = { language: "en", states: {
      "sensor.a_temperature":
        { state: "25", attributes: { unit_of_measurement: "°C" } },
    } };
    return c.shadowRoot.innerHTML;
  }
  result.linesOffStillJudges =
    judgeHtml({ show_range_lines: false })
      .includes('class="tile unknown"');
  result.linesAndAlertOffNoJudge =
    !judgeHtml({ show_range_lines: false, show_alert: false })
      .includes('class="tile unknown"');
  return result;
})();
// Graph card default: opening the dashboard selects a
// reading by default and loads its graph with no tap
// (reporter 2026-12-23: graph not loaded on open).
out.graphDefault = await (async () => {
  const calls = [];
  const graphHass = { language: "en", states, entities,
    devices: hass.devices,
    callApi: async (method, path) => {
      calls.push(path);
      const now = Date.now();
      return [[
        { state: "27.5",
          last_changed: new Date(now - 3600000).toISOString() },
        { state: "28",
          last_changed: new Date(now).toISOString() },
      ]];
    } };
  const entitiesMap = {};
  for (const key of ["temperature","ph","nh3","nh4","o2",
      "par","lux","kelvin"]) {
    entitiesMap[key] = `sensor.reef_${key}`;
  }
  // Config first, hass after (dashboard open order), and
  // no reading picked in config.
  const card = document.createElement("seneye-graph-card");
  card.setConfig({ type: "custom:seneye-graph-card",
    name: "Reef Tank", model: "reef", entities: entitiesMap });
  card.hass = graphHass;
  await new Promise((r) => setTimeout(r, 0));
  const html = card.shadowRoot.innerHTML;
  return {
    calls: calls.length,
    callIsTemperature: calls.length === 1 &&
      calls[0].includes("filter_entity_id=sensor.reef_temperature"),
    activeChip: html.includes(
      'class="chip active"') &&
      html.includes('data-graph-reading="temperature"'),
    graphNow: html.includes('data-graph-key="temperature"'),
    loaded: !html.includes("Loading 24h graph") &&
      html.includes('aria-label="history graph"'),
  };
})();
console.log(JSON.stringify(out));
})();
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
      currentScript: { src: "file:///standalone/seneye-card.js" },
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
  // Plain standalone page: defines without waiting.
  standalone: scenario({ haMarker: false, readyState: "complete" }),
  // Standalone page still parsing: defines at DOMContentLoaded.
  standaloneLoading: scenario(
    { haMarker: false, readyState: "loading" }),
}));
"""


def _require_node():
    if os.environ.get("SENEYE_REQUIRE_NODE") and not shutil.which(
        "node"
    ):
        raise RuntimeError(
            "SENEYE_REQUIRE_NODE is set but node is missing; "
            "card tests must not silently skip in CI"
        )


_require_node()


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
            # Known Reef: duplicate Lux spectrum pickers are
            # hidden (sensors do not exist since v0.5.19).
            "seneye-light-card": {"par", "lux", "kelvin",
                                  "light_blue"},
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
                # Known Reef: dead duplicate Lux spectrum
                # pickers hidden in every editor (v0.5.20).
                self.assertFalse(
                    {k for k in result["pickerKeys"]
                     if k.startswith("lux_light_")},
                    tag,
                )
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

    def test_legacy_demo_editor_autofills_no_demo_tick(self):
        html = self.out["demo"]["html"]
        self.assertNotIn("Demo data is on", html)
        self.assertNotIn('id="demo"', html)
        self.assertIn("Pick your Seneye device", html)
        # One real tank: auto-fill saved its entities and
        # dropped the legacy demo flag.
        self.assertGreaterEqual(self.out["demo"]["changed"], 1)
        config = self.out["demo"]["config"]
        self.assertNotIn("demo", config)
        self.assertEqual(
            config["entities"]["temperature"],
            "sensor.reef_temperature")

    def test_slide_code_survives_rerender(self):
        self.assertEqual(self.out["slideCode"]["value"], "ABC123")
        self.assertTrue(self.out["slideCode"]["focused"])
        self.assertEqual(self.out["slideCode"]["selection"], [3, 3])

    def test_define_timing_ha_vs_standalone(self):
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
        # Standalone pages define without <home-assistant>.
        self.assertTrue(out["standalone"]["before"])
        self.assertFalse(out["standaloneLoading"]["before"])
        self.assertTrue(out["standaloneLoading"]["after"])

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
            # v0.5.50: slide life is a linear bar in every look.
            self.assertFalse(self.out[key]["slideRing"], key)
            self.assertTrue(self.out[key]["slideBar"], key)
            # In-limit real readings: no red dial.
            self.assertFalse(self.out[key]["badDial"], key)
            self.assertTrue(self.out[key]["trendUp"], key)
            self.assertTrue(self.out[key]["trendDown"], key)
        self.assertEqual(self.out["slide_23"], "good")
        self.assertEqual(self.out["slide_7"], "warn")
        self.assertEqual(self.out["slide_0"], "bad")
        # Group 6: 45 reported days widen the assumed-life
        # scale instead of silently clamping at 30.
        self.assertEqual(self.out["slideAria_45"], "45")
        self.assertEqual(self.out["slideAria_-3"], "0")
        self.assertTrue(self.out["lookEditor"])

    def test_group6_user_limits_no_invented_judgement(self):
        g = self.out["group6"]
        for key, value in g.items():
            if isinstance(value, bool):
                self.assertTrue(value, key)
        # Confirmed temp ring (v0.5.47 rings same as
        # gauges): coloured bands + needle, no fill arc.
        self.assertTrue(g["tempDialBands"])
        # Light dial: real 50% of 100%.
        self.assertAlmostEqual(g["lightHalfFill"], 106.8, delta=1)

    def test_device_picker_fills_entities_drops_legacy_demo(self):
        pick = self.out["devicePick"]
        # Device picker is the first field, before tank name.
        self.assertTrue(pick["deviceFirst"])
        self.assertTrue(pick["hasReef"])
        # dev-other only has other_temperature: filled from
        # that device, legacy demo dropped, device remembered.
        self.assertEqual(pick["temperature"],
                         "sensor.other_temperature")
        self.assertIsNone(pick["demo"])
        self.assertEqual(pick["deviceId"], "dev-other")
        # Picking a single entity drops the legacy flag too.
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
    def test_legacy_demo_flag_does_not_hide_real_entities(self):
        self.assertTrue(self.out["demoReal"])

    def test_compact_all_metrics_show(self):
        compact = self.out["compactAll"]
        self.assertEqual(compact["items"], 9)
        self.assertEqual(len(compact["keys"]), 9)
        self.assertEqual(compact["missingItems"], 2)
        self.assertTrue(compact["missingUnavailable"])

    def test_legacy_demo_cards_show_placeholders_no_fake(self):
        for tag, result in self.out["demoCards"].items():
            with self.subTest(tag=tag):
                self.assertFalse(result["badge"])
                self.assertFalse(result["sampleValues"])
                # v0.5.60: a card with nothing picked
                # auto-picks the live tank for display
                # (card-picker preview), so no empty note
                # or placeholder; still no demo/sample.
                self.assertFalse(result["emptyNote"])
                self.assertFalse(result["spectrumNote"])
        # Feed shortcut with a missing entity: disabled with
        # the real reason on the kinds that render buttons.
        for tag in ("seneye-card", "seneye-status-card"):
            self.assertTrue(
                self.out["demoCards"][tag]["feedReason"], tag)
        # No demo tick in any editor.
        self.assertFalse(self.out["demoEditor"]["demoTick"])
        self.assertNotIn(
            "Do not save it as demo",
            self.out["demoEditor"]["html"])
        self.assertFalse(self.out["realEditorDemoTick"])
        # Picker-preview stubs: no demo; built without
        # hass they carry no entities, and the preview
        # render auto-picks the live tank.
        for tag, result in self.out["stubConfigs"].items():
            with self.subTest(stub=tag):
                self.assertNotIn("demo", result["stub"])
                self.assertNotIn("entities", result["stub"])
                self.assertFalse(result["emptyNote"])
                self.assertFalse(result["badge"])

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

        # Simulated real HA shapes: hidden standard
        # Lux/Kelvin/distinct-Lux entities that never
        # reported are not offered or filled; reported
        # state/attributes (kelvin_note, reported_readings)
        # are. Generic PUR never shows on Home.
        reported = self.out["homeReportedEditor"]
        for key in ("lux", "kelvin", "lux_light_red",
                    "lux_light_green", "lux_light_blue"):
            self.assertNotIn(key, reported["hiddenPickerKeys"])
            self.assertNotIn(key, reported["hiddenEntities"])
        self.assertFalse(reported["hiddenLuxReading"])
        self.assertFalse(reported["hiddenKelvinReading"])
        self.assertIn("lux", reported["reportedPickerKeys"])
        self.assertIn("kelvin", reported["reportedPickerKeys"])
        self.assertEqual(
            reported["reportedEntities"]["lux"],
            "sensor.home_lux")
        self.assertEqual(
            reported["reportedEntities"]["kelvin"],
            "sensor.home_kelvin")
        self.assertFalse(reported["purPicker"])
        self.assertFalse(reported["purReading"])
        self.assertFalse(reported["purSaved"])

        minors = self.out["cardMinors"]
        for key in ("mixedNeutralTitle", "mixedNote",
                    "mixedNoParTitle", "mixedDifferentTimes",
                    "homePrimaryBars", "bothOneGraph",
                    "bothParShown", "bothLuxHidden",
                    "luxDistinctShown"):
            self.assertTrue(minors[key], key)
        self.assertEqual(minors["duplicateTiles"], 1)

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
        self.assertTrue(spec["curve"])
        self.assertTrue(spec["zero"])
        self.assertTrue(spec["unavailable"])
        self.assertTrue(spec["none"])
        self.assertFalse(spec["hidden"])
        self.assertTrue(spec["editorTick"])
        # Group 4: source-titled, partial, exact, aged.
        src = self.out["spectrumSource"]
        self.assertTrue(src["luxOnlyLux"])
        self.assertFalse(src["luxOnlyPar"])
        self.assertTrue(src["age"])
        self.assertTrue(src["partialExact"])
        self.assertTrue(src["partialMissing"])
        self.assertTrue(src["partialCaption"])
        self.assertTrue(src["partialOver"])
        self.assertTrue(src["partialPar"])
        self.assertTrue(src["noWidgetNeutral"])
        # Anchors + shade in the card curve.
        anch = self.out["spectrumAnchors"]
        self.assertEqual(anch["fullAnchors"], 2)
        self.assertTrue(anch["fullLeft"])
        self.assertTrue(anch["fullRight"])
        self.assertEqual(anch["fullShade"], 1)
        self.assertTrue(anch["fullShadeFill"])
        self.assertTrue(anch["fullCaption"])
        self.assertTrue(anch["axisLabels"])
        self.assertTrue(anch["anchorColours"])
        graph = self.out["graphDefault"]
        self.assertEqual(graph["calls"], 1)
        for key in ("callIsTemperature", "activeChip",
                    "graphNow", "loaded"):
            self.assertTrue(graph[key], key)
        self.assertEqual(anch["noBlueAnchors"], 1)
        self.assertFalse(anch["noBlueLeft"])
        self.assertTrue(anch["noBlueCaption"])
        self.assertEqual(anch["noRedAnchors"], 1)
        self.assertFalse(anch["noRedRight"])
        self.assertTrue(anch["noRedCaption"])
        self.assertEqual(anch["noGreenAnchors"], 2)
        self.assertEqual(anch["noGreenShade"], 2)
        self.assertTrue(anch["noGreenCaption"])
        self.assertEqual(anch["zeroAnchors"], 2)
        self.assertEqual(anch["zeroShade"], 1)
        self.assertTrue(anch["zeroFlat"])
        self.assertFalse(anch["greenOnlyAnchor"])
        self.assertFalse(anch["greenOnlyShade"])

    # ---- Group 5: vanishing / all-clear (simulated) ----

    def test_status_pill_exact_connected_only(self):
        pill = self.out["statusPill"]
        self.assertTrue(pill["connected"]["good"])
        self.assertTrue(pill["connectedAttrs"]["good"])
        for name in ("stale", "freshUnknown", "unknown",
                     "unavailable", "offline", "connectedish",
                     "outOfWater", "missingEntity", "notPicked"):
            with self.subTest(name=name):
                self.assertFalse(pill[name]["good"], pill[name])
                self.assertTrue(pill[name]["warn"], pill[name])
        for name in ("disconnected", "attrDisconnected"):
            self.assertTrue(pill[name]["bad"], pill[name])
            self.assertFalse(pill[name]["good"], pill[name])
        self.assertIn("stale", pill["stale"]["text"].lower())
        self.assertIn("180", pill["stale"]["text"])
        self.assertIn("not picked", pill["notPicked"]["text"])
        self.assertIn("entity not found",
                      pill["missingEntity"]["text"])
        # Hidden status section stays hidden, no placeholder.
        self.assertIsNone(pill["hidden"]["text"])

    def test_problem_pills_never_silent_all_clear(self):
        problems = self.out["problems"]
        for key in ("disconnectedWarn", "outUnknown",
                    "wrongMissing", "expiredOffAbsent",
                    "staleFromAttrs", "noneNotSetUp",
                    "lastFooter"):
            self.assertTrue(problems[key], key)

    def test_alert_unknown_not_in_range(self):
        alerts = self.out["alertUnknown"]
        for key, value in alerts.items():
            self.assertTrue(value, key)

    def test_placeholder_tiles_all_kinds(self):
        for key, value in self.out["placeholders"].items():
            self.assertTrue(value, key)

    def test_slide_expiry_derived_and_negative(self):
        for key, value in self.out["slideInfo"].items():
            self.assertTrue(value, key)

    def test_graph_picked_missing_no_substitution(self):
        for key, value in self.out["graphMissing"].items():
            self.assertTrue(value, key)

    def test_buttons_disabled_reasons_and_service_errors(self):
        buttons = self.out["buttons"]
        for key in ("missingDisabled", "missingReason",
                    "lockDisabled", "lockNoCall", "serviceError",
                    "activateError", "activateCodeKept",
                    "activateCodeCleared",
                    # Simulated real HA shapes: unknown
                    # activate/maintenance stay enabled;
                    # unavailable disables both.
                    "activateUnknownEnabled",
                    "maintenanceUnknownPair",
                    "unavailableDisabled"):
            self.assertTrue(buttons[key], key)
        self.assertEqual(
            buttons["maintenanceUnknownCalls"],
            ["switch.turn_on", "switch.turn_off"])
        self.assertEqual(
            buttons["feedServices"],
            ["button.press", "switch.toggle",
             "input_boolean.toggle", "script.turn_on",
             "timer.start"])

    def test_editor_late_hass_retry_and_saved_picker(self):
        late = self.out["editorLate"]
        self.assertTrue(late["beforeNoDevice"])
        self.assertTrue(late["afterDevice"])
        self.assertEqual(late["filled"],
                         "sensor.reef_temperature")
        self.assertTrue(late["pickerEqualsSaved"])
        late_entity = self.out["editorLateEntity"]
        self.assertEqual(late_entity["first"],
                         "sensor.reef_temperature")
        self.assertEqual(late_entity["ph"], "sensor.reef_ph")

    def test_editor_fields_match_rendered_kind(self):
        fields = self.out["editorFields"]
        compact = fields["seneye-compact-card"]
        self.assertNotIn("maintenance_switch", compact["keys"])
        self.assertNotIn("activate_slide", compact["keys"])
        self.assertNotIn("disconnected", compact["keys"])
        self.assertNotIn("slide_days_left", compact["keys"])
        self.assertIn("status", compact["keys"])
        self.assertFalse(compact["feed"])
        self.assertFalse(compact["buttonsToggle"])
        self.assertTrue(compact["alert"])
        self.assertTrue(compact["statusToggle"])
        status = fields["seneye-status-card"]
        self.assertFalse(status["alert"])
        self.assertTrue(status["feed"])
        self.assertTrue(status["buttonsToggle"])
        self.assertIn("maintenance_switch", status["keys"])
        self.assertNotIn("temperature", status["keys"])
        self.assertFalse(status["readings"])
        readings = fields["seneye-readings-card"]
        self.assertTrue(readings["alert"])
        self.assertFalse(readings["feed"])
        self.assertFalse(readings["statusToggle"])
        self.assertNotIn("status", readings["keys"])
        light = fields["seneye-light-card"]
        self.assertFalse(light["alert"])
        self.assertFalse(light["feed"])
        self.assertTrue(light["spectrum"])
        graph = fields["seneye-graph-card"]
        self.assertFalse(graph["alert"])
        self.assertFalse(graph["feed"])
        self.assertFalse(graph["readings"])
        self.assertNotIn("status", graph["keys"])

    def test_readings_empty_honoured(self):
        empty = self.out["readingsEmpty"]
        self.assertEqual(empty["saved"], [])
        self.assertEqual(empty["reopenedChecked"], 0)
        self.assertEqual(empty["cardTiles"], 0)
        self.assertEqual(empty["reefPruned"], [])

    def test_group8a_footer_rename_generic_alert_lines(self):
        # Simulated node render (no live HA).
        group = self.out["group8a"]
        import json as _json
        manifest = _json.loads(
            (CARD_JS.parents[1] / "manifest.json").read_text())
        self.assertEqual(
            group["footer"],
            f"Seneye cards v{manifest['version']}")
        for key in (
            "rangeLinesEditor", "renamedShows", "manualPickWins",
            "configUnmutated", "clearedStaysCleared",
            "genericTile", "genericCompact", "genericGraph",
            "genericEditorPicker", "genericEditorReading",
            "alertUntickedWarns", "alertUnconfirmedOnce",
            "alertUncheckedOnce", "alertUnknownStripOnce",
            "linesOffStillJudges", "linesAndAlertOffNoJudge",
        ):
            self.assertTrue(group[key], key)

    def test_feed_picker_fallback_and_domains(self):
        feed = self.out["feedFallback"]
        self.assertTrue(feed["hasSelect"])
        self.assertIn("button.feeder", feed["options"])
        self.assertIn("switch.pump", feed["options"])
        # Saved unsupported entity stays visible to clear it,
        # labelled; no other lock entities are offered.
        self.assertIn("lock.door", feed["options"])
        self.assertTrue(feed["unsupportedNote"])
        self.assertEqual(feed["saved"], "switch.pump")


if __name__ == "__main__":
    unittest.main()

