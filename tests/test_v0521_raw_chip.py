"""v0.5.21 RAW chip in the graphs card (simulated, no HA).

MankiniChykan, issue #2: "Looks great, Now you need to add
this as a chart type in the graphs card. Add RAW" — the RAW
Spectrum curve as a selectable chip beside RGB, current
point only (no 24h/7d picker on that view).
"""

import json
import os
import pathlib
import shutil
import subprocess
import unittest

import test_ha_wiring as wiring

view_cards = wiring.view_cards

const = wiring.const
dashboard_mod = wiring.dashboard_mod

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

const measured = new Date(Date.now() - 23 * 60000).toISOString();
function statesFor(widget, prefix) {
  const states = {};
  const readings = { temperature: "27.615", ph: "7.1", nh3: "0.01",
    nh4: "50", o2: "7", par: "40", lux: "2000", kelvin: "6500",
    light: "50" };
  for (const [key, value] of Object.entries(readings)) {
    states[`sensor.tank_${key}`] = { state: value, attributes: {} };
  }
  const rgb = { blue: "83.0", green: "100.0", red: "62.0" };
  for (const [channel, value] of Object.entries(rgb)) {
    states[`sensor.tank_${prefix}${channel}`] = {
      state: value,
      attributes: { widget, measured_at: measured },
    };
  }
  return states;
}
function entitiesFor(prefix) {
  const entities = {};
  for (const key of ["temperature", "ph", "nh3", "nh4", "o2",
      "par", "lux", "kelvin", "light"]) {
    entities[key] = `sensor.tank_${key}`;
  }
  for (const channel of ["red", "green", "blue"]) {
    entities[`${prefix}${channel}`] =
      `sensor.tank_${prefix}${channel}`;
  }
  return entities;
}
function hassFor(states) {
  return { states, language: "en", entities: {}, devices: {},
    callApi: async () => [[{
      last_changed: new Date().toISOString(), state: "27.6",
    }]] };
}
async function graphCard(config, states) {
  const card = document.createElement("seneye-graph-card");
  card.setConfig({ type: "custom:seneye-graph-card", ...config });
  card.hass = hassFor(states);
  await new Promise((resolve) => setTimeout(resolve, 10));
  return card.shadowRoot.innerHTML;
}
function chips(html) {
  return [...html.matchAll(/data-graph-reading="([^"]+)"/g)]
    .map((m) => m[1]);
}

(async () => {
  const out = {};
  const reefStates = statesFor("par", "light_");
  const reefEntities = entitiesFor("light_");
  out.defaultHtml = await graphCard(
    { model: "reef", entities: reefEntities }, reefStates);
  out.defaultChips = chips(out.defaultHtml);
  out.rawHtml = await graphCard(
    { model: "reef", reading: "raw", entities: reefEntities },
    reefStates);
  out.rawChips = chips(out.rawHtml);
  out.tickOffHtml = await graphCard(
    { model: "reef", show_spectrum: false,
      entities: reefEntities }, reefStates);
  out.tickOffRawPickHtml = await graphCard(
    { model: "reef", reading: "raw", show_spectrum: false,
      entities: reefEntities }, reefStates);
  const noSpectrum = { ...reefEntities };
  for (const channel of ["red", "green", "blue"]) {
    delete noSpectrum[`light_${channel}`];
  }
  // No spectrum entities picked AND none exist in HA:
  // discovery finds nothing, no dead chip. (Picked-less
  // but existing spectrum sensors are discovered instead
  // — see test_v0523_card_options.)
  const noSpectrumStates = { ...reefStates };
  for (const channel of ["red", "green", "blue"]) {
    delete noSpectrumStates[`sensor.tank_light_${channel}`];
  }
  out.noSpectrumHtml = await graphCard(
    { model: "reef", entities: noSpectrum },
    noSpectrumStates);
  // Lux-only set (distinct lux_light_* entities, Lux widget).
  out.luxHtml = await graphCard(
    { model: "home", reading: "raw",
      entities: entitiesFor("lux_light_") },
    statesFor("lux", "lux_light_"));
  out.luxChips = chips(out.luxHtml);
  // Missing green channel stays honest.
  const missingStates = statesFor("par", "light_");
  missingStates["sensor.tank_light_green"] = {
    state: "unavailable", attributes: {},
  };
  out.missingHtml = await graphCard(
    { model: "reef", reading: "raw", entities: reefEntities },
    missingStates);
  // RAW label/title pattern in another card language.
  out.esHtml = await graphCard(
    { model: "reef", reading: "raw", language: "es",
      entities: reefEntities }, reefStates);
  // Editor: RAW option + spectrum tick on the graph editor,
  // and a saved raw pick survives an editor change.
  const editor = document.createElement("seneye-graph-card-editor");
  editor.hass = hassFor(reefStates);
  editor.setConfig({ type: "custom:seneye-graph-card",
    model: "reef", reading: "raw", entities: reefEntities });
  out.editorHtml = editor.shadowRoot.innerHTML;
  editor._changed({ name: "Reef" });
  out.editorReadingAfterChange = editor._config.reading;
  out.editorShowSpectrumAfterChange =
    editor._config.show_spectrum;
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


class RawChipCardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = _run_harness()

    def test_chip_order_raw_after_rgb(self):
        chips = self.out["defaultChips"]
        self.assertIn("rgb", chips)
        self.assertIn("raw", chips)
        self.assertEqual(chips.index("raw"), chips.index("rgb") + 1)

    def test_default_reading_unchanged(self):
        html = self.out["defaultHtml"]
        self.assertIn('data-graph-key="temperature"', html)
        self.assertIn("data-history-hours", html)

    def test_raw_view_renders_spectrum_curve(self):
        html = self.out["rawHtml"]
        self.assertIn('data-graph-key="raw"', html)
        self.assertIn("RAW Spectrum (PAR):", html)
        # v0.5.32: each value coloured per channel.
        self.assertIn(
            '<span class="rgb-value" data-rgb-value="blue">B 83.0%</span> · '
            '<span class="rgb-value" data-rgb-value="green">G 100.0%</span> · '
            '<span class="rgb-value" data-rgb-value="red">R 62.0%</span>', html)
        self.assertIn('class="history raw-history"', html)
        self.assertIn("spectrum-curve", html)
        for marker in ("Blue", "450 nm", "Green", "530 nm",
                       "Red", "660 nm", "#7e57c2", "#b71c1c",
                       "spectrum-info", "measured 23 min ago"):
            self.assertIn(marker, html)
        # Title lives in the graph header, not repeated in
        # the figure caption (the disclaimer i stays).
        self.assertNotIn(
            "<figcaption>RAW Spectrum (PAR)", html)

    def test_raw_view_has_no_range_picker(self):
        self.assertNotIn("data-history-hours", self.out["rawHtml"])
        self.assertNotIn("range-picker", self.out["rawHtml"])

    def test_spectrum_tick_off_hides_chip_and_pick(self):
        self.assertNotIn(
            'data-graph-reading="raw"', self.out["tickOffHtml"])
        # A saved raw pick with the tick off falls back to
        # the default reading, never a hidden spectrum.
        self.assertIn(
            'data-graph-key="temperature"',
            self.out["tickOffRawPickHtml"])

    def test_no_spectrum_entities_no_dead_chip(self):
        html = self.out["noSpectrumHtml"]
        self.assertNotIn('data-graph-reading="raw"', html)
        self.assertNotIn('data-graph-reading="rgb"', html)

    def test_lux_only_set_gets_raw_chip_and_lux_title(self):
        self.assertIn("raw", self.out["luxChips"])
        self.assertIn("RAW Spectrum (Lux):", self.out["luxHtml"])

    def test_missing_channel_honest(self):
        html = self.out["missingHtml"]
        self.assertIn("G not reported", html)
        self.assertIn("B 83.0%", html)
        self.assertIn("R 62.0%", html)

    def test_raw_label_untranslated_like_rgb(self):
        html = self.out["esHtml"]
        self.assertIn('data-graph-reading="raw"', html)
        self.assertIn(">RAW</button>", html)
        self.assertIn("RAW Spectrum (PAR):", html)

    def test_editor_offers_raw_and_spectrum_tick(self):
        html = self.out["editorHtml"]
        self.assertIn('<option value="raw"', html)
        self.assertIn("RAW Spectrum (curve)", html)
        self.assertIn('id="show_spectrum"', html)
        self.assertEqual(
            self.out["editorReadingAfterChange"], "raw")


class RawChipDashboardTests(unittest.TestCase):
    def _graph_card(self, options):
        keys = (
            list(dashboard_mod.READING_TITLES)
            + list(dashboard_mod.STATUS_KEYS)
            + list(dashboard_mod.PROBLEM_KEYS)
            + list(dashboard_mod.SPECTRUM_KEYS)
            + ["spectrum_curve"]
            + list(const.RANGE_LINE_KEYS)
        )
        devices = [{
            "name": "Reef 6 Foot",
            "entities": {
                key: f"sensor.reef_{key}" for key in keys
            },
            "range_confirmed": True,
            "range_values": dict(
                const.RANGE_PRESET_VALUES["reef"]),
            "slide_days_left": 23,
        }]
        config = dashboard_mod.build_dashboard_config(
            "card_set", "entry-1", devices,
            dashboard_mod.DashboardSettings.from_options(options),
        )
        cards = view_cards(config["views"][0])
        return next(
            c for c in cards
            if c["type"] == "custom:seneye-graph-card")

    def test_generated_graph_card_carries_spectrum_entities(self):
        graph = self._graph_card({})
        for key in dashboard_mod.SPECTRUM_KEYS:
            self.assertIn(key, graph["entities"])
        self.assertNotEqual(graph.get("show_spectrum"), False)
        self.assertEqual(graph["reading"], "temperature")

    def test_spectrum_unticked_hides_raw_chip_inputs(self):
        graph = self._graph_card({
            "dashboard_cards": [
                "status", "temperature", "ph", "nh3", "nh4",
                "o2", "par", "lux", "kelvin",
            ],
        })
        self.assertEqual(graph.get("show_spectrum"), False)
        for key in dashboard_mod.SPECTRUM_KEYS:
            self.assertNotIn(key, graph["entities"])


if __name__ == "__main__":
    unittest.main()
