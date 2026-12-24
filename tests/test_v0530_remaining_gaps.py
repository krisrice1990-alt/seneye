"""v0.5.30 remaining graph gaps (simulated, no HA).

Reporter: every 24h graph broke at the same late-
afternoon spot (hairline temperature/pH/NH4, 0.5-1h
O2/Lux/PAR, 2.5h NH3) while Node-RED held through;
Kelvin unknown sparse, RAW RGB sparse dots, detail
dialogs "No statistics found".

Root causes: (1) unavailable/unknown rows broke segments
even for a brief restart/re-auth, widths differing per
reading by next change-only row; (2) history fetch never
sent significant_changes_only=0, and HA's history API
defaults to significant changes only, dropping small
reported changes; (3) statistics: every reading already
carries state_class measurement — the three dialogs
shown (NH3/NH4/O2) are exactly the unit-pick readings,
and HA suppresses statistics after a unit change until
Settings > Tools > Statistics fixes the stored unit.
"""

import json
import pathlib
import re
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
CARD_JS = (
    ROOT / "custom_components" / "seneye" / "frontend"
    / "seneye-card.js"
)
README = (ROOT / "README.md").read_text(encoding="utf-8")
SENSOR_PY = (
    ROOT / "custom_components" / "seneye" / "sensor.py"
).read_text(encoding="utf-8")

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

const entities = {
  temperature: "sensor.tank_temperature",
  temperature_safe_min: "sensor.tank_temperature_safe_min",
  temperature_safe_max: "sensor.tank_temperature_safe_max",
  ph: "sensor.tank_ph", nh3: "sensor.tank_nh3",
  nh4: "sensor.tank_nh4", o2: "sensor.tank_o2",
  par: "sensor.tank_par", lux: "sensor.tank_lux",
  kelvin: "sensor.tank_kelvin",
  light_red: "sensor.tank_light_red",
  light_green: "sensor.tank_light_green",
  light_blue: "sensor.tank_light_blue",
};
function state(value, unit, extra = {}) {
  return { state: String(value),
    attributes: { unit_of_measurement: unit, ...extra } };
}
const limitAttrs = { range_confirmed: true };
function makeHass(temp) {
  return { language: "en", entities: {}, devices: {},
    callService: () => {}, callApi: async () => [[]],
    states: {
      "sensor.tank_temperature": state(temp, "°C"),
      "sensor.tank_temperature_safe_min":
        state(27.4, "°C", limitAttrs),
      "sensor.tank_temperature_safe_max":
        state(28, "°C", limitAttrs),
      "sensor.tank_light_red": state(61, "%"),
      "sensor.tank_light_green": state(100, "%"),
      "sensor.tank_light_blue": state(84, "%"),
    } };
}

const H = 3600000, M = 60000;
const now = Date.now();
const t0 = now - 24 * H;
function graph(config, key, history) {
  const card = document.createElement("seneye-graph-card");
  card.setConfig({ type: "custom:seneye-graph-card",
    model: "reef", entities, ...config });
  card.hass = makeHass(27.74);
  card._historyKey = key;
  card._historyHours = 24;
  card._history = history;
  card._render();
  return card.shadowRoot.innerHTML;
}
function tempGraph(points) {
  return graph({ reading: "temperature" }, "temperature",
    { points, windowStart: t0, windowEnd: now });
}
const out = {};
// Reporter pattern: same-time unavailable, next change
// row 2.5h later on NH3 (hairline on temperature).
out.nh3Bridge = tempGraph([
  [t0, 0.025], [t0 + 10 * H, 0.026],
  [t0 + 10 * H + 5 * M, null],
  [t0 + 12.5 * H, 0.024], [t0 + 13 * H, 0.024],
]);
// Exactly 6h between reported points bridges; over breaks.
out.sixHour = tempGraph([
  [t0, 27.7], [t0 + H, null], [t0 + 6 * H, 27.8],
  [t0 + 7 * H, 27.8]]);
out.overSix = tempGraph([
  [t0, 27.7], [t0 + 0.5 * H, 27.72], [t0 + H, null],
  [t0 + 6.5 * H + M, 27.8], [t0 + 7.5 * H, 27.8]]);
// Still unavailable at window end: no hold to now.
out.trailingNull = tempGraph([
  [t0, 27.7], [t0 + H, 27.74], [t0 + 2 * H, null]]);
// Kelvin unknown overnight then lit again next morning:
// >6h unknown breaks, both lit stretches draw.
out.kelvin = graph({ reading: "kelvin" }, "kelvin",
  { points: [[t0 + 2 * H, 7600], [t0 + 3 * H, 7500],
      [t0 + 4 * H, null], [t0 + 14 * H, 7700],
      [t0 + 15 * H, 7800]],
    windowStart: t0, windowEnd: now });
// RAW RGB brief unavailable bridges per channel.
const chan = (v) => [[t0, v], [t0 + 10 * H, v],
  [t0 + 10 * H + 5 * M, null], [t0 + 12 * H, v + 5],
  [t0 + 13 * H, v + 5]];
out.rgb = graph({ reading: "rgb" }, "rgb",
  { series: { red: chan(60), green: chan(95),
      blue: chan(85) },
    windowStart: t0, windowEnd: now });
// History fetch URLs: capture both loaders.
(async () => {
  const urls = [];
  const loadCard = document.createElement(
    "seneye-graph-card");
  loadCard.setConfig({ type: "custom:seneye-graph-card",
    model: "reef", reading: "temperature", entities });
  const hass = makeHass(27.74);
  hass.states["sensor.tank_par"] = state(20, "µmol/s·m²");
  hass.states["sensor.tank_lux"] = state(600, "lx");
  hass.states["sensor.tank_kelvin"] = state(7600, "K");
  const sharedHass = { ...hass,
    callApi: async (method, path) => {
      urls.push(path);
      return [[{ state: "27.7",
        last_changed: new Date(t0).toISOString() }]];
    } };
  loadCard.hass = sharedHass;
  await new Promise((r) => setTimeout(r, 30));
  const rgbCard = document.createElement(
    "seneye-graph-card");
  rgbCard.setConfig({ type: "custom:seneye-graph-card",
    model: "reef", reading: "rgb", entities });
  rgbCard.hass = sharedHass;
  await rgbCard._loadRgbHistory();
  await new Promise((r) => setTimeout(r, 30));
  out.urls = urls;
  console.log(JSON.stringify(out));
})();
"""


def _run_harness():
    node = shutil.which("node")
    if not node:
        raise unittest.SkipTest("node not available")
    result = subprocess.run(
        [node, "-e", HARNESS, str(CARD_JS)],
        capture_output=True, text=True, timeout=60,
    )
    if result.returncode != 0:
        raise AssertionError(result.stderr)
    return json.loads(result.stdout)


def _lines(html, cls="history-line"):
    return re.findall(rf'class="{cls}" d="([^"]+)"', html)


class RemainingGapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = _run_harness()
        cls.js = CARD_JS.read_text(encoding="utf-8")

    def test_brief_unavailable_bridges(self):
        self.assertEqual(len(_lines(self.out["nh3Bridge"])), 1)
        self.assertEqual(len(_lines(self.out["sixHour"])), 1)

    def test_long_outage_still_breaks(self):
        self.assertEqual(len(_lines(self.out["overSix"])), 2)
        # Kelvin dark overnight: both lit stretches draw.
        self.assertEqual(len(_lines(self.out["kelvin"])), 2)

    def test_trailing_unavailable_no_hold_to_now(self):
        lines = _lines(self.out["trailingNull"])
        self.assertEqual(len(lines), 1)
        self.assertNotIn("626.0", lines[0])

    def test_rgb_brief_unavailable_bridges(self):
        self.assertEqual(
            len(_lines(self.out["rgb"], "rgb-line")), 3)

    def test_history_fetch_every_change(self):
        self.assertGreaterEqual(len(self.out["urls"]), 4)
        for url in self.out["urls"]:
            self.assertIn("significant_changes_only=0", url)
            self.assertIn("minimal_response", url)

    def test_statistics_state_class_and_guidance(self):
        # Every reading/spectrum description is measurement.
        self.assertGreaterEqual(
            SENSOR_PY.count(
                "state_class=SensorStateClass.MEASUREMENT"),
            15)
        self.assertIn("Settings → Tools →", README)
        self.assertIn("Fix issue", README)
        self.assertIn("not backfilled", README)

    def test_version_bumped(self):
        manifest = json.loads(
            (ROOT / "custom_components" / "seneye"
             / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["version"], "0.5.31")
        self.assertIn('SENEYE_CARD_VERSION = "0.5.31"', self.js)
        self.assertIn("Seneye cards v0.5.31", README)


if __name__ == "__main__":
    unittest.main()
