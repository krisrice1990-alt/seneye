"""v0.5.24 final batch (simulated, no HA).

Graphs-card show/hide (hidden_readings / hide_chip_row),
reconfigure wording truth, README overclaim fixes, dead
string removal, editor i18n completeness, version pins.
"""

import json
import os
import pathlib
import re
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
COMPONENT = ROOT / "custom_components" / "seneye"
CARD_JS = COMPONENT / "frontend" / "seneye-card.js"
README = (ROOT / "README.md").read_text()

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
function makeStates() {
  const states = {};
  const readings = { temperature: "27.6", ph: "7.1",
    nh3: "0.01", nh4: "50", o2: "7", par: "40",
    lux: "2000", kelvin: "6500", light: "55",
    status: "Connected" };
  for (const [key, value] of Object.entries(readings)) {
    states[`sensor.tank_${key}`] =
      { state: value, attributes: {} };
  }
  for (const [channel, value] of Object.entries(
      { blue: "83.0", green: "100.0", red: "62.0" })) {
    states[`sensor.tank_light_${channel}`] = {
      state: value,
      attributes: { widget: "par", measured_at: measured },
    };
  }
  return states;
}
const entities = {};
for (const key of ["temperature", "ph", "nh3", "nh4", "o2",
    "par", "lux", "kelvin", "light",
    "light_red", "light_green", "light_blue"]) {
  entities[key] = `sensor.tank_${key}`;
}
function hassFor(states) {
  const reg = {};
  for (const id of Object.keys(states)) {
    reg[id] = { platform: "seneye", device_id: "dev1" };
  }
  return { states, language: "en", entities: reg,
    devices: { dev1: { name: "Tank", model: "Reef" } },
    callApi: async () => [[{
      last_changed: new Date().toISOString(), state: "27.6",
    }]] };
}
async function card(config, hass) {
  const el = document.createElement("seneye-graph-card");
  el.setConfig({ type: "custom:seneye-graph-card", ...config });
  el.hass = hass || hassFor(makeStates());
  await new Promise((resolve) => setTimeout(resolve, 10));
  return el.shadowRoot.innerHTML;
}
function chips(html) {
  return [...html.matchAll(/data-graph-reading="([^"]+)"/g)]
    .map((m) => m[1]);
}
function graphKey(html) {
  const m = html.match(/data-graph-key="([^"]*)"/);
  return m ? m[1] : null;
}

(async () => {
  const out = {};
  const base = { model: "reef", entities };
  out.defaultHtml = await card(base);
  out.defaultChips = chips(out.defaultHtml);
  out.defaultKey = graphKey(out.defaultHtml);
  // Hide some chips incl. RGB/RAW; Parameter ph hidden too.
  out.hiddenHtml = await card({ ...base, reading: "ph",
    hidden_readings: ["ph", "rgb", "raw", "kelvin"] });
  out.hiddenChips = chips(out.hiddenHtml);
  out.hiddenKey = graphKey(out.hiddenHtml);
  // Comma-string YAML + alias.
  out.aliasHtml = await card({ ...base,
    hidden_readings: "temp, NH3" });
  out.aliasChips = chips(out.aliasHtml);
  out.aliasKey = graphKey(out.aliasHtml);
  // Hide everything applicable.
  out.allHiddenHtml = await card({ ...base,
    hidden_readings: ["temperature", "ph", "nh3", "nh4",
      "o2", "par", "lux", "kelvin", "rgb", "raw"] });
  out.allHiddenChips = chips(out.allHiddenHtml);
  out.allHiddenKey = graphKey(out.allHiddenHtml);
  // One-reading panel: no chip row, Parameter wins even
  // when also listed hidden.
  out.panelHtml = await card({ ...base, reading: "ph",
    hide_chip_row: true, hidden_readings: ["ph"] });
  out.panelChips = chips(out.panelHtml);
  out.panelKey = graphKey(out.panelHtml);
  out.panelHasChipsDiv = out.panelHtml.includes('class="chips"');
  // Home model: Light chip applicable, PAR not; hide Light.
  const homeEntities = { ...entities };
  delete homeEntities.par;
  out.homeHtml = await card({ model: "home",
    entities: homeEntities });
  out.homeChips = chips(out.homeHtml);
  out.homeHiddenHtml = await card({ model: "home",
    entities: homeEntities, hidden_readings: ["light"] });
  out.homeHiddenChips = chips(out.homeHiddenHtml);
  // Editor: checkboxes per applicable chip + hide row tick,
  // persistence and default cleanup.
  const editor = document.createElement(
    "seneye-graph-card-editor");
  editor.hass = hassFor(makeStates());
  editor.setConfig({ type: "custom:seneye-graph-card",
    model: "reef", reading: "ph", entities,
    hidden_readings: ["ph", "rgb"] });
  out.editorHtml = editor.shadowRoot.innerHTML;
  editor._changed({ hidden_readings: ["kelvin", "ph"],
    hide_chip_row: true });
  out.editorConfig = editor._config;
  editor._changed({ hidden_readings: [],
    hide_chip_row: false });
  out.editorConfigClean = editor._config;
  // Non-graph editor: no graph ticks, keys pruned on save.
  const fullEditor = document.createElement(
    "seneye-card-editor");
  fullEditor.hass = hassFor(makeStates());
  fullEditor.setConfig({ type: "custom:seneye-card",
    model: "reef", entities,
    hidden_readings: ["ph"], hide_chip_row: true });
  out.fullEditorHtml = fullEditor.shadowRoot.innerHTML;
  fullEditor._changed({ name: "Tank" });
  out.fullEditorConfig = fullEditor._config;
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


class GraphShowHideTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = _run_harness()

    def test_defaults_all_applicable_chips(self):
        self.assertEqual(
            self.out["defaultChips"],
            ["temperature", "ph", "nh3", "nh4", "o2",
             "par", "lux", "kelvin", "rgb", "raw"])
        self.assertEqual(self.out["defaultKey"], "temperature")

    def test_hidden_chips_not_rendered_and_fallback(self):
        chips = self.out["hiddenChips"]
        for key in ("ph", "rgb", "raw", "kelvin"):
            self.assertNotIn(key, chips)
        # Parameter ph hidden: first shown chip graphs.
        self.assertEqual(self.out["hiddenKey"], "temperature")

    def test_hidden_readings_yaml_shapes(self):
        self.assertNotIn("temperature", self.out["aliasChips"])
        self.assertNotIn("nh3", self.out["aliasChips"])
        self.assertEqual(self.out["aliasKey"], "ph")

    def test_all_hidden_shows_note_no_graph(self):
        self.assertEqual(self.out["allHiddenChips"], [])
        self.assertEqual(self.out["allHiddenKey"], "")
        self.assertIn(
            "All graph readings are hidden",
            self.out["allHiddenHtml"])

    def test_hide_chip_row_one_reading_panel(self):
        self.assertEqual(self.out["panelChips"], [])
        self.assertFalse(self.out["panelHasChipsDiv"])
        self.assertEqual(self.out["panelKey"], "ph")
        self.assertIn("pH:", self.out["panelHtml"])

    def test_light_chip_applicable_home_only(self):
        self.assertIn("light", self.out["homeChips"])
        self.assertNotIn("par", self.out["homeChips"])
        self.assertNotIn("light", self.out["homeHiddenChips"])


class GraphShowHideEditorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = _run_harness()

    def test_editor_checkboxes(self):
        html = self.out["editorHtml"]
        self.assertIn("Graph buttons shown", html)
        for key in ("temperature", "ph", "nh3", "nh4", "o2",
                    "par", "lux", "kelvin", "rgb", "raw"):
            self.assertIn(f'data-graph-chip="{key}"', html, key)
        self.assertNotIn('data-graph-chip="light"', html)
        self.assertIn('id="hide_chip_row"', html)
        self.assertIn("Hide graph buttons", html)
        # Hidden ph/rgb boxes render unchecked, shown checked.
        self.assertRegex(
            html, r'data-graph-chip="ph"\s*>')
        self.assertRegex(
            html, r'data-graph-chip="temperature"\s*checked>')

    def test_editor_persistence_and_cleanup(self):
        config = self.out["editorConfig"]
        self.assertEqual(
            config["hidden_readings"], ["kelvin", "ph"])
        self.assertTrue(config["hide_chip_row"])
        clean = self.out["editorConfigClean"]
        self.assertNotIn("hidden_readings", clean)
        self.assertNotIn("hide_chip_row", clean)

    def test_non_graph_editor_prunes_keys(self):
        self.assertNotIn(
            "data-graph-chip", self.out["fullEditorHtml"])
        self.assertNotIn(
            'id="hide_chip_row"', self.out["fullEditorHtml"])
        config = self.out["fullEditorConfig"]
        self.assertNotIn("hidden_readings", config)
        self.assertNotIn("hide_chip_row", config)

    def test_new_labels_in_all_card_languages(self):
        source = CARD_JS.read_text(encoding="utf-8")
        for key in ("graph_buttons_shown", "hide_chip_row",
                    "all_graph_hidden"):
            self.assertEqual(
                len(re.findall(rf'{key}: "', source)), 10, key)
        # ph/par/lux/kelvin now explicit in every language
        # too (the chip-label map adds one more match).
        for key in ("ph", "par", "lux", "kelvin"):
            self.assertGreaterEqual(
                len(re.findall(rf'{key}: "', source)), 10, key)


class WordingAndReadmeTests(unittest.TestCase):
    def test_reconfigure_wording_true_behaviour(self):
        for name in ("strings.json", "translations/en.json"):
            data = json.loads((COMPONENT / name).read_text())
            desc = data["config"]["step"]["reconfigure"][
                "description"]
            self.assertIn("never deleted automatically", desc)
            self.assertIn("unavailable", desc)
            self.assertNotIn("removed after two", desc)
            # Dead zero-tank error string removed: a
            # login-proven zero-tank account is accepted.
            self.assertNotIn(
                "no_devices", data["config"]["error"])
        self.assertEqual(
            (COMPONENT / "strings.json").read_bytes(),
            (COMPONENT / "translations" / "en.json")
            .read_bytes())

    def test_readme_overclaims_fixed(self):
        self.assertNotIn("every card option is also in", README)
        self.assertIn("live only in the card editor", README)
        self.assertNotIn("with at least one monitor", README)
        self.assertIn("A monitor is not required", README)
        # Dashboard table: heater + tank belongs-to picks.
        self.assertIn("heater controller entity", README)
        self.assertIn("which tank the heater belongs to", README)
        self.assertIn("which tank it belongs to", README)
        # Status section names heater untested.
        status = README.split("## What it does not support")[0]
        self.assertIn(
            "not been tested on a real heater controller",
            status)
        # Per-tank scope, stale/maintenance, canonical units.
        self.assertIn("not per tank", README)
        self.assertIn("unknown maintenance never", README)
        self.assertIn("Stored limits are canonical", README)
        # Maintenance ends: unknown, not unavailable, when
        # off/unreported (v0.5.26); switch/active tell apart.
        self.assertIn(
            "unknown (not unavailable) while it is off",
            README)
        self.assertNotIn(
            "unavailable while Seneye reports no "
            "maintenance state", README)
        # New show/hide documented with YAML keys.
        self.assertIn("hidden_readings: [ph, rgb]", README)
        self.assertIn("hide_chip_row: true", README)
        self.assertIn("Graph buttons shown", README)

    def test_accent_label_not_default(self):
        const = (COMPONENT / "const.py").read_text()
        self.assertNotIn("default HA theme", const)
        self.assertNotIn(
            "default HA theme",
            CARD_JS.read_text(encoding="utf-8"))

    def test_version_everywhere(self):
        manifest = json.loads(
            (COMPONENT / "manifest.json").read_text())
        self.assertEqual(manifest["version"], "0.5.37")
        self.assertIn(
            'VERSION = "0.5.37"',
            (COMPONENT / "const.py").read_text())
        self.assertIn(
            'SENEYE_CARD_VERSION = "0.5.37"',
            CARD_JS.read_text(encoding="utf-8"))
        self.assertIn("Seneye cards v0.5.37", README)
        self.assertIn("seneye/v0.5.37/blueprints", README)
        self.assertIn("seneye%2Fv0.5.37%2Fblueprints", README)
        self.assertNotIn("0.5.23", README)


if __name__ == "__main__":
    unittest.main()
