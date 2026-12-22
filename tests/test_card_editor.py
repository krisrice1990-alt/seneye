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
const registry = new Map([["home-assistant", class {}]]);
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
// A second tank must not steal picks when reef is already set.
states["sensor.other_temperature"] = { state: "2", attributes: {} };
const hass = { states, language: "en" };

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
editor.hass = hass;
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
            "seneye-compact-card": {"temperature", "ph", "status"},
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
        self.assertIn("not auto-filled", self.out["demo"]["html"])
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
            # Demo temp 28.4 over safe max 27 = red dial.
            self.assertTrue(self.out[key]["badDial"], key)
            self.assertTrue(self.out[key]["trendUp"], key)
            self.assertTrue(self.out[key]["trendDown"], key)
        self.assertEqual(self.out["slide_23"], "good")
        self.assertEqual(self.out["slide_7"], "warn")
        self.assertEqual(self.out["slide_0"], "bad")
        # aria-valuenow clamps to its 0-30 range.
        self.assertEqual(self.out["slideAria_45"], "30")
        self.assertEqual(self.out["slideAria_-3"], "0")
        self.assertTrue(self.out["lookEditor"])

    def test_existing_entities_win_and_steer_autofill(self):
        self.assertEqual(
            self.out["existing"]["temperature"],
            "sensor.reef_temperature",
        )
        self.assertEqual(
            self.out["existing"]["ph"], "sensor.reef_ph")


if __name__ == "__main__":
    unittest.main()
