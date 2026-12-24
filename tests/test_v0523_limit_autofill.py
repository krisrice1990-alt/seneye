"""Limit-entity auto-fill + preset defaults (simulated).

Reporter, issue #2: "These did not auto fill" — card editor
limit pickers empty for NH4 max, PAR/Lux/Kelvin min/max,
only O2 min filled. Root cause: limit entities are named
e.g. "PAR min limit", so their ids end _par_min_limit (or
_par_min_limit_unconfirmed), but editor discovery only knew
the *_safe_* config-key suffixes. Older limits were already
in his saved config, so they looked filled; the v0.5.20
additions were not and never matched.

"Integration defaults": PAR/Lux/Kelvin showed Freshwater
values. Code check: Reef-confirmed and unconfirmed entries
both default new settings to Reef values; Freshwater values
only appear when the stored preset is freshwater. Pinned
below so that stays true.
"""

import os
import pathlib
import shutil
import subprocess
import unittest

from _load import load

const = load("const")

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

// Real entity ids: device "Tank" + name "PAR min limit".
const LIMITS = {
  temperature_safe_min: ["temp_min_limit", "27.4"],
  temperature_safe_max: ["temp_max_limit", "28.5"],
  ph_safe_min: ["ph_min_limit", "6.8"],
  ph_safe_max: ["ph_max_limit", "7.8"],
  nh3_warning: ["nh3_warning", "0.02"],
  nh3_safe_max: ["nh3_max_limit", "0.04"],
  nh4_warning: ["nh4_warning", "100"],
  nh4_safe_max: ["nh4_max_limit", "250"],
  o2_safe_min: ["o2_min_limit", "6"],
  par_safe_min: ["par_min_limit", "30"],
  par_safe_max: ["par_max_limit", "50"],
  lux_safe_min: ["lux_min_limit", "1200"],
  lux_safe_max: ["lux_max_limit", "3000"],
  kelvin_safe_min: ["kelvin_min_limit", "5000"],
  // Created while unconfirmed: id keeps the suffix.
  kelvin_safe_max: ["kelvin_max_limit_unconfirmed", "7500"],
};
function makeStates() {
  const states = {};
  const readings = { temperature: "27.6", ph: "7.1",
    nh3: "0.01", nh4: "50", o2: "7", par: "40",
    lux: "2000", kelvin: "6500" };
  for (const [key, value] of Object.entries(readings)) {
    states[`sensor.tank_${key}`] = { state: value,
      attributes: { friendly_name: `Tank ${key}` } };
  }
  for (const [suffix, value] of Object.values(LIMITS)) {
    for (const domain of ["sensor", "number"]) {
      states[`${domain}.tank_${suffix}`] = { state: value,
        attributes: { friendly_name:
          `Tank ${suffix.replaceAll("_", " ")}` } };
    }
  }
  return states;
}
function hassFor(states, withRegistry = true) {
  const entities = {};
  if (withRegistry) {
    for (const id of Object.keys(states)) {
      entities[id] = { platform: "seneye", device_id: "dev1" };
    }
  }
  return { states, language: "en", entities,
    devices: withRegistry
      ? { dev1: { name: "Tank", model: "Reef" } } : {},
    callApi: async () => [[{
      last_changed: new Date().toISOString(), state: "40",
    }]] };
}
// Card saved before the new limits existed: readings plus
// the older O2 limit pick, nothing else.
const oldEntities = {};
for (const key of ["temperature", "ph", "nh3", "nh4", "o2",
    "par", "lux", "kelvin"]) {
  oldEntities[key] = `sensor.tank_${key}`;
}
oldEntities.o2_safe_min = "sensor.tank_o2_min_limit";

(async () => {
  const out = {};
  const states = makeStates();
  // Editor auto-fill on the old config.
  const editor = document.createElement(
    "seneye-graph-card-editor");
  editor.hass = hassFor(states);
  editor.setConfig({ type: "custom:seneye-graph-card",
    model: "reef", entities: { ...oldEntities } });
  out.editorEntities = editor._config.entities;
  // Cleared picker stays cleared.
  const cleared = document.createElement(
    "seneye-graph-card-editor");
  cleared.hass = hassFor(states);
  cleared.setConfig({ type: "custom:seneye-graph-card",
    model: "reef", entities: { ...oldEntities },
    cleared_entities: ["par_safe_min"] });
  out.clearedEntities = cleared._config.entities;
  // Render-time discovery, registry anchor.
  const card = document.createElement("seneye-graph-card");
  card.setConfig({ type: "custom:seneye-graph-card",
    model: "reef", entities: { ...oldEntities } });
  card.hass = hassFor(states);
  out.renderEntities = card._entities();
  // Render-time discovery, no registry (sibling prefix).
  const bare = document.createElement("seneye-graph-card");
  bare.setConfig({ type: "custom:seneye-graph-card",
    model: "reef", entities: { ...oldEntities } });
  bare.hass = hassFor(states, false);
  out.bareEntities = bare._entities();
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
        raise AssertionError(result.stderr[-3000:])
    import json

    return json.loads(result.stdout.strip().splitlines()[-1])


NEW_LIMITS = [
    "nh4_safe_max", "par_safe_min", "par_safe_max",
    "lux_safe_min", "lux_safe_max", "kelvin_safe_min",
    "kelvin_safe_max",
]


class LimitAutofillTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = _run_harness()

    def test_editor_autofills_new_limits_sensor_preferred(self):
        entities = self.out["editorEntities"]
        for key in NEW_LIMITS:
            self.assertIn(key, entities, key)
            self.assertTrue(
                entities[key].startswith("sensor.tank_"),
                (key, entities[key]),
            )
        self.assertEqual(
            entities["par_safe_min"], "sensor.tank_par_min_limit")
        self.assertEqual(
            entities["kelvin_safe_max"],
            "sensor.tank_kelvin_max_limit_unconfirmed",
        )
        self.assertEqual(
            entities["o2_safe_min"], "sensor.tank_o2_min_limit")

    def test_cleared_picker_stays_cleared(self):
        entities = self.out["clearedEntities"]
        self.assertNotIn("par_safe_min", entities)
        self.assertIn("par_safe_max", entities)

    def test_render_discovers_limits_registry_anchor(self):
        entities = self.out["renderEntities"]
        for key in NEW_LIMITS:
            self.assertIn(key, entities, key)

    def test_render_discovers_limits_sibling_prefix(self):
        entities = self.out["bareEntities"]
        for key in NEW_LIMITS:
            self.assertIn(key, entities, key)
        self.assertEqual(
            entities["lux_safe_max"], "sensor.tank_lux_max_limit")


class PresetDefaultTests(unittest.TestCase):
    def test_unconfirmed_and_reef_default_to_reef_values(self):
        for stored in (None, "unconfirmed", "reef", "bogus"):
            preset = const.graph_range_values_preset(stored)
            self.assertEqual(preset, "reef", stored)
            values = const.RANGE_PRESET_VALUES[preset]
            self.assertEqual(values["par_safe_min"], 30.0)
            self.assertEqual(values["par_safe_max"], 50.0)
            self.assertEqual(values["lux_safe_min"], 1200.0)
            self.assertEqual(values["lux_safe_max"], 3000.0)
            self.assertEqual(values["kelvin_safe_min"], 5000.0)
            self.assertEqual(values["kelvin_safe_max"], 7500.0)

    def test_freshwater_values_only_when_freshwater_stored(self):
        # The reporter's light limits match these exactly, so
        # his stored preset is freshwater (confirmed or a
        # legacy stored pick); nothing in code defaults a
        # Reef/unconfirmed entry to them.
        preset = const.graph_range_values_preset("freshwater")
        values = const.RANGE_PRESET_VALUES[preset]
        self.assertEqual(values["par_safe_min"], 20.0)
        self.assertEqual(values["lux_safe_max"], 4000.0)
        self.assertEqual(values["kelvin_safe_max"], 6500.0)
        self.assertFalse(const.graph_ranges_confirmed(
            {"graph_ranges": "freshwater"}))
        self.assertTrue(const.graph_ranges_confirmed(
            {"graph_ranges": "freshwater",
             "graph_ranges_confirmed": True}))


if __name__ == "__main__":
    unittest.main()
