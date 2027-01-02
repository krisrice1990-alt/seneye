"""v0.5.46 owner fixes (issue #2, simulated).

Rings same as gauges; graph trend next to reading, no
refresh button, historic point coloured by its own time,
24h/7d right and Hx left; graph fit-to-limits option;
gauge trend larger in the bottom of the horseshoe;
Lux/PAR zero needle at the true scale start.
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
JS = CARD_JS.read_text(encoding="utf-8")
README = (ROOT / "README.md").read_text(encoding="utf-8")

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
eval(fs.readFileSync(process.argv[1], "utf8") +
  ";globalThis.__seneye = { historySvg };");
const out = {};
function makeCard(tag, config) {
  const card = document.createElement(tag);
  card.setConfig(config || { entities: {
    temperature: "sensor.tank_temperature",
    temperature_safe_min: "sensor.tank_temperature_safe_min",
    temperature_safe_max: "sensor.tank_temperature_safe_max",
    lux: "sensor.tank_lux",
    lux_safe_min: "sensor.tank_lux_safe_min",
    lux_safe_max: "sensor.tank_lux_safe_max",
    par: "sensor.tank_par",
    par_safe_min: "sensor.tank_par_safe_min",
    par_safe_max: "sensor.tank_par_safe_max",
  } });
  card._hass = { language: "en", states: {
    "sensor.tank_temperature": { state: "27.7",
      attributes: { unit_of_measurement: "°C", trend: 1 } },
    "sensor.tank_temperature_safe_min": { state: "25",
      attributes: {} },
    "sensor.tank_temperature_safe_max": { state: "28",
      attributes: {} },
    "sensor.tank_lux": { state: "0",
      attributes: { unit_of_measurement: "lx", trend: -1 } },
    "sensor.tank_lux_safe_min": { state: "100",
      attributes: {} },
    "sensor.tank_lux_safe_max": { state: "1000",
      attributes: {} },
    "sensor.tank_par": { state: "0",
      attributes: { unit_of_measurement: "µmol/s·m²" } },
    "sensor.tank_par_safe_min": { state: "50",
      attributes: {} },
    "sensor.tank_par_safe_max": { state: "300",
      attributes: {} },
  } };
  return card;
}
const card = makeCard("seneye-card");
out.ring = card._dial(["lux", "Lux", "💡"], "rings");
out.gauge = card._dial(["lux", "Lux", "💡"], "gauges");
out.parGauge = card._dial(["par", "PAR", "☀"], "gauges");
out.historicBelow = card._graphValueClass("temperature", 24);
out.historicGood = card._graphValueClass("temperature", 27);
out.historicBad = card._graphValueClass("temperature", 29);
const now = Date.now();
const graph = makeCard("seneye-graph-card");
graph._historyKey = "temperature";
graph._history = { points: [[now - 3600000, 27.5], [now, 27.7]],
  windowStart: now - 86400000, windowEnd: now };
graph._historyHours = 24;
out.panel = graph._historyPanel();
graph._graphFit = true;
out.panelFit = graph._historyPanel();
const pts = [[now - 3600000, 27.5], [now, 27.7]];
out.svgReadings = globalThis.__seneye.historySvg(
  pts, 25, 40, "#fff", true, now - 86400000, now, null, false);
out.svgLimits = globalThis.__seneye.historySvg(
  pts, 25, 40, "#fff", true, now - 86400000, now, null, true);
console.log(JSON.stringify(out));
"""


def _run():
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


def _needle(html):
    match = re.search(
        r'class="dial-needle" r="4"\s+cx="([\d.]+)"\s+cy="([\d.]+)"',
        html)
    assert match, html
    return float(match.group(1)), float(match.group(2))


class RingsGraphTrendTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = _run()

    def test_rings_same_as_gauges(self):
        for html in (self.out["ring"], self.out["gauge"]):
            self.assertNotIn("💡", html)
            self.assertIn('class="dial-band bad"', html)
            self.assertIn('class="dial-band good"', html)
            self.assertIn('class="dial-needle"', html)
            # Unit and name under the reading.
            self.assertLess(html.index('class="tile-value"'),
                            html.index('class="dial-unit"'))
            self.assertLess(html.index('class="dial-unit"'),
                            html.index('class="tile-title"'))
        self.assertIn('class="dial-trend ring"', self.out["ring"])
        self.assertIn('class="dial-trend gauge"',
                      self.out["gauge"])
        self.assertIn(".dial-trend.gauge { left: 50%; bottom: 0;",
                      JS)
        self.assertIn("font-size: 1.7rem", JS)

    def test_zero_needle_at_true_start(self):
        # Gauge sweep starts bottom-left (135°): cx 18, cy 66.
        self.assertEqual(_needle(self.out["gauge"]), (18.0, 66.0))
        self.assertEqual(_needle(self.out["parGauge"]),
                         (18.0, 66.0))
        # Ring starts at the top: cx 42, cy 8.
        self.assertEqual(_needle(self.out["ring"]), (42.0, 8.0))

    def test_graph_controls(self):
        panel = self.out["panel"]
        self.assertNotIn("data-refresh-history", panel)
        self.assertNotIn("↻", panel)
        # Hx left, Fit + 24h/7d right.
        self.assertLess(panel.index("history-controls-left"),
                        panel.index("history-controls-right"))
        self.assertLess(panel.index(">Hx<"),
                        panel.index("data-graph-fit"))
        self.assertLess(panel.index("data-graph-fit"),
                        panel.index('data-history-hours="24"'))
        self.assertIn('aria-pressed="false"', panel)
        self.assertIn("Fit limits", self.out["panelFit"])
        self.assertIn('data-graph-fit aria-pressed="true"',
                      self.out["panelFit"])

    def test_fit_to_limits_axis(self):
        def y1(svg):
            return float(re.search(r'data-y1="([\d.]+)"', svg)
                         .group(1))
        # Far max 40 stays off the fit-to-readings axis,
        # joins the fit-to-limits axis.
        self.assertLess(y1(self.out["svgReadings"]), 40)
        self.assertGreaterEqual(y1(self.out["svgLimits"]), 40)
        self.assertIn("graph_fit_limits", JS)
        self.assertIn("Fit limits", README)

    def test_graph_trend_and_historic_colour(self):
        self.assertIn('class="graph-trend"', JS)
        self.assertEqual(self.out["historicBelow"], "below")
        self.assertEqual(self.out["historicGood"], "good")
        self.assertEqual(self.out["historicBad"], "bad")
        hover = JS[JS.index("_bindHistoryHover()"):]
        hover = hover[:hover.index("_graphInfoRangeText")]
        self.assertIn("_graphValueClass(key, point[1])", hover)
        self.assertIn("savedHeaderClass", hover)

    def test_version(self):
        manifest = json.loads(
            (ROOT / "custom_components" / "seneye"
             / "manifest.json").read_text())
        self.assertEqual(manifest["version"], "0.5.53")
        self.assertIn('SENEYE_CARD_VERSION = "0.5.53"', JS)
        self.assertIn("Seneye cards v0.5.53", README)


if __name__ == "__main__":
    unittest.main()
