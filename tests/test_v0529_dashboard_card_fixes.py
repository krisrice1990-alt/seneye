"""v0.5.29 dashboard card fixes (simulated, no HA).

Reporter overnight feedback:
1. "Still gaps in card on dashboard" — silent stretches
   longer than the old window/6 hard threshold (a stable
   overnight temperature writes no change-only history
   rows for hours) still broke, and the line stopped at
   the last reported point. Silent gaps now step-hold
   however long and hold to the window end, on every
   Seneye history path (graph card, full/compact in-card
   graph, RAW RGB — all share seneyeHistorySegments);
   unavailable rows (real outages) still break. The HA
   built-in history-graph cards on the built-in forms are
   drawn by HA itself and keep HA's rendering.
2. Top card straight across the top, RAW graph not in
   it: generated top card shows horizontal B/G/R bars
   when the panel/single below carries RAW; hand cards
   keep the curve unless spectrum_style: bars is picked.
3. Stats Min left / Avg centre / Max right, no period
   text in the footer.
4. Two-line graph header, value coloured by warning
   level, consistent height incl. RGB/RAW.
"""

import json
import pathlib
import re
import shutil
import subprocess
import unittest

import test_ha_wiring as wiring

view_cards = wiring.view_cards
dashboard_mod = wiring.dashboard_mod

ROOT = pathlib.Path(__file__).resolve().parent.parent
CARD_JS = (
    ROOT / "custom_components" / "seneye" / "frontend"
    / "seneye-card.js"
)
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
function graph(config, key, history, temp = 27.74) {
  const card = document.createElement("seneye-graph-card");
  card.setConfig({ type: "custom:seneye-graph-card",
    model: "reef", entities, ...config });
  card.hass = makeHass(temp);
  card._historyKey = key;
  card._historyHours = 24;
  card._history = history;
  card._render();
  return card.shadowRoot.innerHTML;
}
function tempGraph(points, config = {}, temp = 27.74) {
  return graph({ reading: "temperature", ...config },
    "temperature",
    { points, windowStart: t0, windowEnd: now }, temp);
}
const out = {};
// Stable overnight: points, 10h silent, point, then
// silent to now. One line, held flat, reaching the end.
out.overnight = tempGraph([
  [t0, 27.7], [t0 + H, 27.74],
  [t0 + 11 * H, 27.74], [t0 + 12 * H, 27.8],
], { show_stats: true });
// Real outage still breaks.
out.outage = tempGraph([
  [t0, 27.7], [t0 + H, 27.74], [t0 + 2 * H, null],
  [t0 + 12 * H, 27.8], [t0 + 13 * H, 27.8],
]);
// Two-line headers + warning colours.
const pts = [[t0, 27.7], [now, 27.74]];
out.headerGood = tempGraph(pts, {}, 27.74);
out.headerBelow = tempGraph(pts, {}, 26.0);
out.headerBad = tempGraph(pts, {}, 29.0);
out.headerRgb = graph({ reading: "rgb" }, "rgb",
  { series: { red: pts, green: pts, blue: pts },
    windowStart: t0, windowEnd: now });
out.headerRaw = graph({ reading: "raw" }, "raw",
  { raw: true });
// Full card: bars vs curve; hand default stays curve.
function fullCard(config) {
  const card = document.createElement("seneye-card");
  card.setConfig({ type: "custom:seneye-card",
    model: "reef", entities, ...config });
  card.hass = makeHass(27.74);
  return card.shadowRoot.innerHTML;
}
out.fullCurve = fullCard({});
out.fullBars = fullCard({ spectrum_style: "bars" });
console.log(JSON.stringify(out));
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
    return re.findall(
        rf'class="{cls}" d="([^"]+)"', html
    )


class CardFixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = _run_harness()
        cls.js = CARD_JS.read_text(encoding="utf-8")

    def test_overnight_silent_holds_to_now(self):
        lines = _lines(self.out["overnight"])
        self.assertEqual(len(lines), 1)
        # Holds flat to the right edge (window end).
        self.assertIn("626.0", lines[0])

    def test_outage_still_breaks(self):
        self.assertEqual(len(_lines(self.out["outage"])), 2)

    def test_stats_aligned_no_period(self):
        html = self.out["overnight"]
        self.assertIn("history-stat-min", html)
        self.assertIn("history-stat-avg", html)
        self.assertIn("history-stat-max", html)
        self.assertLess(
            html.index("history-stat-min"),
            html.index("history-stat-avg"),
        )
        self.assertLess(
            html.index("history-stat-avg"),
            html.index("history-stat-max"),
        )
        self.assertNotIn("(24h)", html)
        self.assertNotIn("history-stats-period", html)
        self.assertIn("text-align: left", html)
        self.assertIn("text-align: center", html)
        self.assertIn("text-align: right", html)

    def test_two_line_header_warning_colours(self):
        good = self.out["headerGood"]
        self.assertIn(
            '<span class="graph-now-title">Temperature: <button',
            good,
        )
        self.assertIn(
            '<span class="graph-now-value good">27.74', good
        )
        self.assertIn(
            '<span class="graph-now-value below">26', 
            self.out["headerBelow"],
        )
        self.assertIn(
            '<span class="graph-now-value bad">29',
            self.out["headerBad"],
        )
        # Consistent fixed two-line height.
        self.assertIn("min-height: 4.4rem", good)
        for key, title in (("headerRgb", "RAW RGB:"),
                           ("headerRaw", "RAW Spectrum")):
            html = self.out[key]
            self.assertIn("graph-now-title", html)
            self.assertIn(title, html)
            self.assertIn("graph-now-value unknown", html)

    def test_full_card_bars_vs_curve(self):
        curve = self.out["fullCurve"]
        self.assertIn("spectrum-curve", curve)
        self.assertNotIn("data-spectrum-bar", curve)
        bars = self.out["fullBars"]
        for channel in ("blue", "green", "red"):
            self.assertIn(
                f'data-spectrum-bar="{channel}"', bars
            )
        self.assertIn("width:84%", bars)
        self.assertIn("width:100%", bars)
        self.assertIn("width:61%", bars)
        self.assertIn("84%", bars)
        # Disclaimer parity kept on bars.
        self.assertIn("graph-info-btn", bars)


def _device():
    keys = [
        "temperature", "ph", "nh3", "nh4", "o2", "lux",
        "par", "kelvin", "status", "light_red",
        "light_green", "light_blue",
    ]
    return {
        "name": "Reef 6 Foot",
        "model": "Seneye Reef",
        "type_code": "3",
        "device_id": "reef",
        "range_confirmed": True,
        "entities": {
            key: f"sensor.reef_{key}" for key in keys
        },
    }


def _build(**options):
    settings = dashboard_mod.DashboardSettings.from_options(
        options
    )
    return dashboard_mod.build_dashboard_config(
        "card", "entry-1", [_device()], settings
    )


class DashboardBarsTests(unittest.TestCase):
    def test_panel_top_card_bars_full_width(self):
        # v0.5.32: top-card spectrum area off by default;
        # bars return when the curve pick is on.
        config = _build(dashboard_spectrum_curve="on")
        cards = view_cards(config["views"][0])
        top = cards[0]
        self.assertEqual(top["type"], "custom:seneye-card")
        self.assertEqual(top.get("spectrum_style"), "bars")
        self.assertEqual(
            top["grid_options"]["columns"], "full"
        )
        panel = [
            c for c in cards
            if c["type"] == "custom:seneye-graph-card"
        ]
        self.assertIn("raw", [c["reading"] for c in panel])

    def test_graphs_off_top_card_keeps_curve(self):
        config = _build(
            dashboard_graph_style="off",
            dashboard_spectrum_curve="on",
        )
        cards = view_cards(config["views"][0])
        top = [
            c for c in cards
            if c["type"] == "custom:seneye-card"
        ][0]
        self.assertNotIn("spectrum_style", top)

    def test_version_bumped(self):
        manifest = json.loads(
            (ROOT / "custom_components" / "seneye"
             / "manifest.json").read_text(encoding="utf-8")
        )
        self.assertEqual(manifest["version"], "0.5.38")
        const = (
            ROOT / "custom_components" / "seneye" / "const.py"
        ).read_text(encoding="utf-8")
        self.assertIn('VERSION = "0.5.38"', const)
        self.assertIn(
            'SENEYE_CARD_VERSION = "0.5.38"',
            CARD_JS.read_text(encoding="utf-8"),
        )
        self.assertIn("Seneye cards v0.5.38", README)
        self.assertIn("spectrum_style: bars", README)


if __name__ == "__main__":
    unittest.main()
