"""v0.5.23 card options (simulated, no HA).

Reporter, issue #2: "Need parameter selector in the card
ui config. RAW still not showing. Need Hide header option.
Need hide top border option (The green highlight). Need
Hide buttons (For single cards setup on a dashboard".

RAW root cause: a graphs card saved/copied before v0.5.21
carries the reading entities but no spectrum entities and
no device_id, and render-time discovery only ran with a
device_id — so the RAW/RGB chips never appeared until the
card was rebuilt in the editor.
"""

import json
import os
import pathlib
import shutil
import subprocess
import unittest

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
    this._html = ""; this.classList = {
      _set: new Set(),
      add: (c) => this.classList._set.add(c),
      contains: (c) => this.classList._set.has(c),
    };
  }
  set innerHTML(html) { this._html = html; }
  get innerHTML() { return this._html; }
  querySelectorAll() { return []; }
  querySelector() { return null; }
  addEventListener(name, fn) {
    (this.listeners[name] = this.listeners[name] || []).push(fn);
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
  constructor(type, init) { this.type = type; this.detail = init.detail; }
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
  createElement: (tag) => new (registry.get(tag))(),
};
eval(fs.readFileSync(process.argv[1], "utf8"));

const measured = new Date(Date.now() - 600000).toISOString();
function makeStates(withSpectrum = true) {
  const states = {};
  const readings = { temperature: "27.6", ph: "7.1",
    nh3: "0.01", nh4: "50", o2: "7", par: "40",
    lux: "2000", kelvin: "6500", status: "Connected",
    maintenance_switch: "off" };
  for (const [key, value] of Object.entries(readings)) {
    const domain = key === "maintenance_switch"
      ? "switch" : "sensor";
    states[`${domain}.tank_${key}`] =
      { state: value, attributes: {} };
  }
  if (withSpectrum) {
    const rgb = { blue: "83.0", green: "100.0", red: "62.0" };
    for (const [channel, value] of Object.entries(rgb)) {
      states[`sensor.tank_light_${channel}`] = {
        state: value,
        attributes: { widget: "par", measured_at: measured },
      };
    }
  }
  return states;
}
// Pre-v0.5.21 config: readings only, no spectrum keys,
// no device_id.
const oldEntities = {};
for (const key of ["temperature", "ph", "nh3", "nh4", "o2",
    "par", "lux", "kelvin"]) {
  oldEntities[key] = `sensor.tank_${key}`;
}
function registryFor(states) {
  const entities = {};
  for (const id of Object.keys(states)) {
    entities[id] = { platform: "seneye", device_id: "dev1" };
  }
  return { entities,
    devices: { dev1: { name: "Tank", model: "Reef" } } };
}
function hassFor(states, withRegistry = true) {
  return { states, language: "en",
    ...(withRegistry ? registryFor(states)
      : { entities: {}, devices: {} }),
    callApi: async () => [[{
      last_changed: new Date().toISOString(), state: "27.6",
    }]] };
}
async function card(tag, config, hass) {
  const el = document.createElement(tag);
  el.setConfig({ type: `custom:${tag}`, ...config });
  el.hass = hass;
  await new Promise((resolve) => setTimeout(resolve, 10));
  return el.shadowRoot.innerHTML;
}
function chips(html) {
  return [...html.matchAll(/data-graph-reading="([^"]+)"/g)]
    .map((m) => m[1]);
}

(async () => {
  const out = {};
  const states = makeStates();
  // Old config + registry anchor -> RAW/RGB discovered.
  out.oldHtml = await card("seneye-graph-card",
    { model: "reef", entities: oldEntities },
    hassFor(states));
  out.oldChips = chips(out.oldHtml);
  // Old config, no registry -> sibling-prefix discovery.
  out.siblingHtml = await card("seneye-graph-card",
    { model: "reef", entities: oldEntities },
    hassFor(states, false));
  out.siblingChips = chips(out.siblingHtml);
  // Explicit spectrum off stays off.
  out.offHtml = await card("seneye-graph-card",
    { model: "reef", show_spectrum: false,
      entities: oldEntities }, hassFor(states));
  // Spectrum picker cleared on purpose stays cleared.
  out.clearedHtml = await card("seneye-graph-card",
    { model: "reef", entities: oldEntities,
      cleared_entities: ["light_red", "light_green",
        "light_blue"] }, hassFor(states, false));
  // No spectrum entities anywhere -> no dead chip.
  out.noneHtml = await card("seneye-graph-card",
    { model: "reef", entities: oldEntities },
    hassFor(makeStates(false)));
  // RAW view from a discovered set renders the curve.
  out.rawHtml = await card("seneye-graph-card",
    { model: "reef", reading: "raw", entities: oldEntities },
    hassFor(states));

  // Hide options on the full card.
  const fullEntities = { ...oldEntities,
    status: "sensor.tank_status",
    maintenance_switch: "switch.tank_maintenance_switch" };
  out.fullHtml = await card("seneye-card",
    { name: "Reef Tank", model: "reef",
      entities: fullEntities }, hassFor(states));
  out.hideHeaderHtml = await card("seneye-card",
    { name: "Reef Tank", model: "reef", hide_header: true,
      entities: fullEntities }, hassFor(states));
  out.hideBorderHtml = await card("seneye-card",
    { name: "Reef Tank", model: "reef",
      hide_top_border: true, entities: fullEntities },
    hassFor(states));
  out.hideButtonsHtml = await card("seneye-card",
    { name: "Reef Tank", model: "reef", hide_buttons: true,
      entities: fullEntities }, hassFor(states));
  out.hideButtonsGraphHtml = await card("seneye-graph-card",
    { model: "reef", hide_header: true,
      hide_top_border: true, entities: oldEntities },
    hassFor(states));

  // Editor: Parameter selector + hide ticks, persistence.
  const editor = document.createElement(
    "seneye-graph-card-editor");
  editor.hass = hassFor(states);
  editor.setConfig({ type: "custom:seneye-graph-card",
    model: "reef", reading: "raw", entities: oldEntities });
  out.editorHtml = editor.shadowRoot.innerHTML;
  editor._changed({ hide_header: true,
    hide_top_border: true, reading: "rgb" });
  out.editorConfig = editor._config;
  const fullEditor = document.createElement(
    "seneye-card-editor");
  fullEditor.hass = hassFor(states);
  fullEditor.setConfig({ type: "custom:seneye-card",
    model: "reef", entities: fullEntities });
  out.fullEditorHtml = fullEditor.shadowRoot.innerHTML;
  fullEditor._changed({ hide_buttons: true,
    show_buttons: false });
  out.fullEditorConfig = fullEditor._config;
  fullEditor._changed({ hide_buttons: false,
    show_buttons: true });
  out.fullEditorConfigShown = fullEditor._config;
  console.log(JSON.stringify(out));
})();
"""


def _run_harness():
    node = shutil.which("node")
    if not node:
        if os.environ.get("SENEYE_REQUIRE_NODE"):
            raise AssertionError("node required but not found")
        raise unittest.SkipTest("node not available")
    result = subprocess.run(
        [node, "-e", HARNESS, str(CARD_JS)],
        capture_output=True, text=True, timeout=60,
    )
    if result.returncode != 0:
        raise AssertionError(
            f"node harness failed:\n{result.stderr}")
    return json.loads(result.stdout)


class RawDiscoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = _run_harness()

    def test_old_config_discovers_raw_and_rgb(self):
        chips = self.out["oldChips"]
        self.assertIn("rgb", chips)
        self.assertIn("raw", chips)
        self.assertEqual(
            chips.index("raw"), chips.index("rgb") + 1)

    def test_sibling_prefix_discovery_without_registry(self):
        self.assertIn("raw", self.out["siblingChips"])
        self.assertIn("rgb", self.out["siblingChips"])

    def test_explicit_spectrum_off_stays_off(self):
        self.assertNotIn(
            'data-graph-reading="raw"', self.out["offHtml"])
        self.assertNotIn(
            'data-graph-reading="rgb"', self.out["offHtml"])

    def test_cleared_spectrum_pickers_stay_cleared(self):
        self.assertNotIn(
            'data-graph-reading="raw"',
            self.out["clearedHtml"])

    def test_no_spectrum_anywhere_no_dead_chip(self):
        self.assertNotIn(
            'data-graph-reading="raw"', self.out["noneHtml"])
        self.assertNotIn(
            'data-graph-reading="rgb"', self.out["noneHtml"])

    def test_discovered_raw_view_renders_curve(self):
        html = self.out["rawHtml"]
        self.assertIn('data-graph-key="raw"', html)
        self.assertIn("RAW Spectrum (PAR):", html)
        self.assertIn(
            '<span class="rgb-value" data-rgb-value="blue">B 83.0%</span> · '
            '<span class="rgb-value" data-rgb-value="green">G 100.0%</span> · '
            '<span class="rgb-value" data-rgb-value="red">R 62.0%</span>', html)


class HideOptionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = _run_harness()

    def test_defaults_unchanged(self):
        html = self.out["fullHtml"]
        self.assertIn("<header>", html)
        self.assertIn("Reef Tank", html)
        self.assertNotIn("kind-full no-top-border", html)
        self.assertIn("data-maintenance", html)

    def test_hide_header(self):
        html = self.out["hideHeaderHtml"]
        self.assertNotIn("<header>", html)
        self.assertNotIn("Reef Tank", html)

    def test_hide_top_border(self):
        self.assertIn(
            "kind-full no-top-border", self.out["hideBorderHtml"])

    def test_hide_buttons(self):
        html = self.out["hideButtonsHtml"]
        self.assertNotIn("data-maintenance", html)
        self.assertIn("<header>", html)

    def test_hide_options_on_graph_card(self):
        html = self.out["hideButtonsGraphHtml"]
        self.assertNotIn("<header>", html)
        self.assertIn("kind-graph no-top-border", html)
        self.assertIn('data-graph-reading="raw"', html)


class EditorOptionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = _run_harness()

    def test_parameter_selector_labelled_with_raw_rgb(self):
        html = self.out["editorHtml"]
        self.assertIn("Parameter (reading to graph)", html)
        self.assertIn('<option value="raw"', html)
        self.assertIn('<option value="rgb"', html)
        # Spectrum pickers + tick on the graph editor.
        self.assertIn('id="show_spectrum"', html)
        self.assertIn("RAW Spectrum red entity", html)

    def test_editor_hide_ticks_and_persistence(self):
        html = self.out["editorHtml"]
        self.assertIn('id="hide_header"', html)
        self.assertIn("Hide header", html)
        self.assertIn('id="hide_top_border"', html)
        self.assertIn("Hide top border", html)
        config = self.out["editorConfig"]
        self.assertTrue(config["hide_header"])
        self.assertTrue(config["hide_top_border"])
        self.assertEqual(config["reading"], "rgb")

    def test_full_editor_hide_buttons_persistence(self):
        html = self.out["fullEditorHtml"]
        self.assertIn('id="hide_buttons"', html)
        self.assertIn("Hide buttons", html)
        config = self.out["fullEditorConfig"]
        self.assertTrue(config["hide_buttons"])
        self.assertFalse(config["show_buttons"])
        # Back to shown: both keys drop to their defaults.
        shown = self.out["fullEditorConfigShown"]
        self.assertNotIn("hide_buttons", shown)
        self.assertNotIn("show_buttons", shown)

    def test_hide_labels_in_all_card_languages(self):
        source = CARD_JS.read_text(encoding="utf-8")
        for key in ("hide_header", "hide_top_border",
                    "hide_buttons", "parameter"):
            self.assertEqual(len(__import__("re").findall(rf'{key}: "', source)), 10, key)


if __name__ == "__main__":
    unittest.main()
