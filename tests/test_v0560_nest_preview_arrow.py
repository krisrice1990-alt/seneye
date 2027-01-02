"""v0.5.60 (issue #2, 2027-01-02 03:03/04:48/04:50):
arrow not white (auto theme has no .dark class, so it
inherited the blue zone colour); Nest Hub 4-column graphs
do not scale (halve narrow-card padding, hide-stats-unit,
per-button hide ticks, custom graph span); entity not
auto-picked for the card-picker preview (stub + render
auto-pick the live tank, unused tank never wins).
"""

import json
import pathlib
import shutil
import subprocess
import unittest

R = pathlib.Path(__file__).resolve().parents[1]
JS = (R / "custom_components/seneye/frontend"
      / "seneye-card.js").read_text()

HARNESS = r"""
const fs = require("fs");
class FakeEl {
  constructor(tag) {
    this.tagName = tag; this.dataset = {};
    this.listeners = {}; this._html = "";
    this.classList = { _set: new Set(),
      add: (c) => this.classList._set.add(c),
      contains: (c) => this.classList._set.has(c) };
  }
  set innerHTML(html) { this._html = html; }
  get innerHTML() { return this._html; }
  querySelectorAll() { return []; }
  querySelector() { return null; }
  addEventListener() {}
}
class HTMLElement extends FakeEl {
  constructor() { super("element"); this.events = []; }
  attachShadow() {
    this.shadowRoot = new FakeEl("shadow");
    return this.shadowRoot;
  }
  dispatchEvent(e) { this.events.push(e); return true; }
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
  createElement: (tag) => new (registry.get(tag))(),
};
eval(fs.readFileSync(process.argv[1], "utf8"));

function tank(prefix, live) {
  const states = {}, entities = {};
  for (const key of ["temperature", "ph", "nh3", "nh4",
      "o2", "par", "lux", "kelvin", "status",
      "slide_days_left"]) {
    const id = `sensor.${prefix}_${key}`;
    states[id] = {
      state: live ? "27.5" : "unavailable",
      attributes: key === "status" ? {
        disconnected: !live, stale_readings: !live,
        reported_readings: live
          ? ["temperature", "ph"] : [],
      } : {},
    };
    entities[id] = { platform: "seneye",
      device_id: `dev-${prefix}` };
  }
  return { states, entities };
}
const reef = tank("reef", true);
const home = tank("home", false);
const hass = {
  language: "en",
  states: { ...reef.states, ...home.states },
  entities: { ...reef.entities, ...home.entities },
  devices: {
    "dev-reef": { name: "Reef", model: "Seneye Reef" },
    "dev-home": { name: "Home", model: "Seneye Home" },
  },
};
const out = {};
const cls = registry.get("seneye-card");
out.stub = cls.getStubConfig(hass, [], []);
out.stubNoHass = cls.getStubConfig();
// Preview render with a bare stub: auto-picks live tank.
const card = document.createElement("seneye-card");
card.setConfig({ type: "custom:seneye-card",
  ...out.stubNoHass });
card.hass = hass;
out.previewEmpty = card.shadowRoot.innerHTML
  .includes("No Seneye entities picked yet");
out.previewTemp = card.shadowRoot.innerHTML
  .includes("27.5");
// Graph options: custom span, hidden buttons, stats unit.
const graph = document.createElement("seneye-graph-card");
graph.setConfig({ type: "custom:seneye-graph-card",
  reading: "temperature", show_stats: true,
  hide_stats_unit: true, graph_span_hours: 72,
  hidden_graph_buttons: ["hx", "fit_limits", "range_24"],
  entities: { temperature: "sensor.reef_temperature",
    temperature_safe_min: "sensor.reef_temperature",
    temperature_safe_max: "sensor.reef_temperature" } });
graph.hass = { ...hass, callApi: async () => [[
  { last_changed: new Date(Date.now() - 3600000)
      .toISOString(), state: "27.4" },
  { last_changed: new Date().toISOString(),
    state: "27.6" }]] };
out.graphHours = graph._graphHours();
graph._historyKey = "temperature";
graph._history = { points: [[Date.now() - 3600000, 27.4],
  [Date.now(), 27.6]],
  windowStart: Date.now() - 72 * 3600000,
  windowEnd: Date.now() };
graph._render();
const g = graph.shadowRoot.innerHTML;
out.graph = {
  hx: g.includes(">Hx</button>"),
  fit: g.includes("Fit limits</button>"),
  h24: g.includes('data-history-hours="24"'),
  d3: g.includes('data-history-hours="72"') &&
    g.includes(">3d</button>"),
  d7: g.includes('data-history-hours="168"'),
  statsUnit: /Min [\d.]+ °C/.test(g),
  stats: g.includes("Min "),
};
// Editor offers the new ticks/select.
const editor = document.createElement(
  "seneye-graph-card-editor");
editor.hass = hass;
editor.setConfig({ type: "custom:seneye-graph-card",
  entities: { temperature: "sensor.reef_temperature" } });
const e = editor.shadowRoot.innerHTML;
out.editor = {
  hideUnit: e.includes('id="hide_stats_unit"'),
  span: e.includes('id="graph_span_hours"'),
  buttons: e.includes('data-graph-button="hx"') &&
    e.includes('data-graph-button="fit_limits"') &&
    e.includes('data-graph-button="range_24"'),
};
console.log(JSON.stringify(out));
"""


class NestPreviewArrowTests(unittest.TestCase):
    def test_version(self):
        self.assertIn(
            '"version": "0.5.60"',
            (R / "custom_components/seneye/manifest.json")
            .read_text())
        self.assertIn('SENEYE_CARD_VERSION = "0.5.60"', JS)
        self.assertIn(
            'VERSION = "0.5.60"',
            (R / "custom_components/seneye/const.py")
            .read_text())

    def test_arrow_white_auto_theme(self):
        self.assertIn(
            ".heater-current-arrow { font-weight: 800;\n"
            "        color: var(--primary-text-color, #fff); }",
            JS)

    def test_narrow_padding_halved(self):
        self.assertIn("container-type: inline-size", JS)
        self.assertIn("@container (max-width: 480px)", JS)
        self.assertIn(".card { padding: 9px; }", JS)
        self.assertIn(".history { padding: 7px;", JS)

    @unittest.skipUnless(shutil.which("node"),
                         "node not available")
    def test_stub_and_graph_options(self):
        card = str(R / "custom_components/seneye/frontend"
                   / "seneye-card.js")
        result = subprocess.run(
            ["node", "-e", HARNESS, card],
            capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        out = json.loads(result.stdout)
        # Live Reef auto-picked over unused Home.
        self.assertEqual(out["stub"]["device_id"], "dev-reef")
        self.assertEqual(
            out["stub"]["entities"]["temperature"],
            "sensor.reef_temperature")
        self.assertEqual(out["stub"]["name"], "Reef")
        self.assertNotIn("entities", out["stubNoHass"])
        self.assertFalse(out["previewEmpty"])
        self.assertTrue(out["previewTemp"])
        self.assertEqual(out["graphHours"], 72)
        self.assertEqual(out["graph"], {
            "hx": False, "fit": False, "h24": False,
            "d3": True, "d7": True, "statsUnit": False,
            "stats": True})
        self.assertEqual(out["editor"], {
            "hideUnit": True, "span": True, "buttons": True})


if __name__ == "__main__":
    unittest.main()
