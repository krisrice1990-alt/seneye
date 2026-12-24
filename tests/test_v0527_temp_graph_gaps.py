"""v0.5.27 temperature graph gaps (simulated, no HA).

Reporter: fresh card setup works and the HA theme is
honoured, but "Temp graph has gaps in it all of a
sudden?" — flat ~23:50-01:05, gap to ~02:15, short
segment, gap, short segment. Root cause: Home Assistant
history is change-only, so a stable temperature writes
no rows while the entity stays available; v0.5.26's
spacing-relative silent-gap break (median 5-min flicker
spacing -> 15-min floor on a 24h graph) punched holes in
every stable stretch longer than that. Fix: a silent gap
step-holds the held value flat to the next reported
point; unavailable/unknown rows (real outages, e.g. his
auth expiry) and very long silent gaps still break.
The segment rule is shared by every reading graph (and
RAW RGB), not temperature-only; stats read Min/Avg/Max
(reporter: "Min Left, Avg Middle, Max Right").
"""

import json
import os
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
  ph: "sensor.tank_ph", nh3: "sensor.tank_nh3",
  nh4: "sensor.tank_nh4", o2: "sensor.tank_o2",
  par: "sensor.tank_par", lux: "sensor.tank_lux",
  kelvin: "sensor.tank_kelvin", light: "sensor.tank_light",
  pur: "sensor.tank_pur",
  light_red: "sensor.tank_light_red",
  light_green: "sensor.tank_light_green",
  light_blue: "sensor.tank_light_blue",
};
const states = {
  "sensor.tank_temperature": {
    state: "26.3", attributes: { unit_of_measurement: "°C" } },
};
const hass = { states, language: "en", entities: {},
  devices: {}, callService: () => {},
  callApi: async () => [[]] };
const H = 3600000, M = 60000;
const now = Date.now();
const t0 = now - 24 * H;
function graph(config, key, history, hours = 24) {
  const card = document.createElement("seneye-graph-card");
  card.setConfig({ type: "custom:seneye-graph-card",
    model: "reef", entities, ...config });
  card.hass = hass;
  card._historyKey = key;
  card._historyHours = hours;
  card._history = history;
  card._render();
  return card.shadowRoot.innerHTML;
}
function tempGraph(points, config = {}, hours = 24,
    windowStart = t0, windowEnd = now) {
  return graph({ reading: "temperature", ...config },
    "temperature",
    { points, windowStart, windowEnd }, hours);
}
// Flickering cluster: a point every 5 min, value ticking
// between 26.3 and 26.4 (median spacing 5 min, as on the
// reporter's tank when the temperature is moving).
function flicker(startH, count) {
  return Array.from({ length: count }, (_, i) =>
    [t0 + startH * H + i * 5 * M, i % 2 ? 26.4 : 26.3]);
}

const out = {};
// Reporter pattern: flicker, 70-min stable stretch (no
// rows — value unchanged), flicker, 40-min stable, point.
out.reporter = tempGraph([
  ...flicker(20, 12),               // 20:00-20:55, ends 26.4
  ...flicker(22 + 10 / 60, 5),      // 70-min silent gap
  [t0 + 23.5 * H, 26.3],            // 40-min silent gap
], { show_stats: true });
// Auth outage: unavailable rows between clusters break.
out.authOutage = tempGraph([
  ...flicker(18, 13),
  [t0 + 19.1 * H, null],
  ...flicker(20.2, 13),
]);
// Very long silent stretch (8h, no rows at all) breaks.
out.longSilent = tempGraph([
  ...flicker(8, 13),
  ...flicker(17, 13),
]);
// RGB: 1h silent stretch with a value change step-holds
// (flat, then step — no diagonal ramp), dots only on
// reported points.
const rgbChannel = (base) => [
  ...Array.from({ length: 13 }, (_, i) =>
    [t0 + 20 * H + i * 5 * M, base]),
  [t0 + 22 * H + 10 * M, base + 30],
];
out.rgb = graph({ reading: "rgb" }, "rgb", {
  series: { red: rgbChannel(40), green: rgbChannel(60),
    blue: rgbChannel(50) },
  windowStart: t0, windowEnd: now });
// 7d window: 12h silent joins (hard threshold 28h);
// 40h silent breaks.
const w0 = now - 168 * H;
const day = (startH) => Array.from({ length: 13 },
  (_, i) => [w0 + startH * H + i * 5 * M,
    i % 2 ? 26.4 : 26.3]);
out.weekHold = tempGraph([...day(100), ...day(113)],
  {}, 168, w0, now);
out.weekBreak = tempGraph([...day(60), ...day(101)],
  {}, 168, w0, now);
// Every reading, reporter pattern (flicker, 70-min
// silent, flicker, 40-min silent, point), values scaled
// per reading. pH was the one graph still working for
// the reporter; the rest must join the same way — the
// segment rule is shared, not temperature-only.
out.allReadings = {};
const scales = { temperature: [26.3, 0.1], ph: [7.2, 0.1],
  nh3: [0.001, 0.001], nh4: [0.1, 0.01], o2: [7.7, 0.1],
  par: [14, 1], lux: [542, 10], kelvin: [7600, 100],
  light: [50, 1], pur: [30, 1] };
for (const [key, [base, step]] of Object.entries(scales)) {
  const flick = (startH, count) => Array.from(
    { length: count }, (_, i) =>
      [t0 + startH * H + i * 5 * M,
       base + (i % 2 ? step : 0)]);
  out.allReadings[key] = graph(
    { reading: key, show_stats: true }, key,
    { points: [...flick(20, 12),
        ...flick(22 + 10 / 60, 5),
        [t0 + 23.5 * H, base]],
      windowStart: t0, windowEnd: now });
}
console.log(JSON.stringify(out));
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


def _lines(html, cls="history-line"):
    return re.findall(rf'class="{cls}" d="([^"]+)"', html)


def _coords(path):
    return [(float(x), float(y)) for x, y in
            re.findall(r"[ML]([\d.]+) ([\d.]+)", path)]


class TempGraphGapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = _run_harness()

    def test_stable_stretches_join_as_one_line(self):
        self.assertEqual(len(_lines(self.out["reporter"])), 1)

    def test_silent_gap_holds_flat_then_steps(self):
        coords = _coords(_lines(self.out["reporter"])[0])
        # A flat run (same y, x advancing a long way) ending
        # in a vertical step (same x, y changing): the held
        # value, not a diagonal ramp.
        holds = [
            (a, b) for a, b in zip(coords, coords[1:])
            if a[1] == b[1] and b[0] - a[0] > 20
        ]
        self.assertTrue(holds, coords)
        steps = [
            (a, b) for a, b in zip(coords, coords[1:])
            if a[0] == b[0] and a[1] != b[1]
        ]
        self.assertTrue(steps, coords)
        # No long diagonal: every wide x-move is flat.
        for a, b in zip(coords, coords[1:]):
            if b[0] - a[0] > 20:
                self.assertEqual(a[1], b[1])

    def test_stats_count_reported_points_only(self):
        html = self.out["reporter"]
        self.assertIn("Min 26.3", html)
        self.assertIn("Max 26.4", html)
        # 19 reported points: 26.3 x11, 26.4 x8 -> avg 26.3
        # at one decimal; hold points must not skew it.
        self.assertRegex(html, r"Avg 26\.3")
        # Reporter order: Min left, Avg middle, Max right.
        self.assertLess(html.index("Min 26.3"),
                        html.index("Avg 26.3"))
        self.assertLess(html.index("Avg 26.3"),
                        html.index("Max 26.4"))

    def test_gap_fix_covers_all_readings(self):
        # "Most of the graphs have gaps, pH only working":
        # every reading joins its stable stretches as one
        # line, pH included, and stats read Min/Avg/Max.
        self.assertEqual(
            set(self.out["allReadings"]),
            {"temperature", "ph", "nh3", "nh4", "o2", "par",
             "lux", "kelvin", "light", "pur"})
        for key, html in self.out["allReadings"].items():
            self.assertEqual(
                len(_lines(html)), 1, key)
            stats = re.search(
                r'history-stat-min">Min .*?</span>'
                r'<span class="history-stat history-stat-avg">'
                r'Avg .*?</span>'
                r'<span class="history-stat history-stat-max">'
                r'Max ', html)
            self.assertIsNotNone(stats, key)

    def test_auth_outage_still_breaks(self):
        # v0.5.30: the ~1h auth outage bridges step-hold
        # (every graph broke at the same restart/auth
        # spot); only unavailable over 6h breaks.
        self.assertEqual(
            len(_lines(self.out["authOutage"])), 1)

    def test_very_long_silent_gap_breaks(self):
        # v0.5.29: silent holds however long; v0.5.30:
        # unavailable over 6h breaks.
        self.assertEqual(
            len(_lines(self.out["longSilent"])), 1)

    def test_rgb_silent_gap_holds_without_hold_dots(self):
        html = self.out["rgb"]
        self.assertEqual(len(_lines(html, "rgb-line")), 3)
        # 14 reported points per channel, no dot on the
        # inserted hold point.
        self.assertEqual(html.count('class="rgb-point"'), 42)
        for line in _lines(html, "rgb-line"):
            coords = _coords(line)
            for a, b in zip(coords, coords[1:]):
                if b[0] - a[0] > 20:
                    self.assertEqual(a[1], b[1])

    def test_week_window_thresholds(self):
        self.assertEqual(len(_lines(self.out["weekHold"])), 1)
        self.assertEqual(len(_lines(self.out["weekBreak"])), 1)

    def test_version_bumped(self):
        import json as _json
        manifest = _json.loads(
            (ROOT / "custom_components" / "seneye"
             / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["version"], "0.5.32")
        const = (ROOT / "custom_components" / "seneye"
                 / "const.py").read_text(encoding="utf-8")
        self.assertIn('VERSION = "0.5.32"', const)
        self.assertIn(
            'SENEYE_CARD_VERSION = "0.5.32"',
            CARD_JS.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
