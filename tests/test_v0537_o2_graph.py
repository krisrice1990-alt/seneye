"""v0.5.37 oxygen graph drawing (simulated, no HA).

Reporter: dissolved oxygen only ever reports 7.8/7.7 ppm;
Home Assistant zooms in and draws square steps, while the
Seneye graph forced the min limit (6) into the axis
(5.8-8.0) and sloped between points, so the dips drew as
shallow notches. Fix: step-after drawing for every
history series (sampled readings hold until the next
report) and a data-first axis — a far limit draws as a
dashed edge line labelled below/above the graph instead
of squashing the readings. Oxygen precision in code is a
display hint only; the raw reported number passes
through, so the 0.1 steps are Seneye's own reporting.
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

const H = 3600000;
const now = Date.now();
const t0 = now - 24 * H;
const out = {};
// Reporter oxygen: 7.8 flat, dip to 7.7, back to 7.8,
// min limit 6 far below.
out.o2 = historySvg(
  [[t0, 7.8], [t0 + 6 * H, 7.8], [t0 + 7 * H, 7.7],
   [t0 + 12 * H, 7.7], [t0 + 13 * H, 7.8], [now, 7.8]],
  6, null, "#000", true, t0, now);
// Near limits still join the axis.
out.temp = historySvg(
  [[t0, 27.6], [t0 + 12 * H, 28.0], [now, 27.8]],
  27.4, 28.5, "#000", true, t0, now);
// Whole series below both limits.
out.ph = historySvg(
  [[t0, 7.2], [t0 + 12 * H, 7.25], [now, 7.21]],
  7.8, 8.4, "#000", true, t0, now);
// Flat oxygen: minimum span, no cliff axis.
out.flat = historySvg(
  [[t0, 7.8], [now, 7.8]], 6, null, "#000", true, t0, now);
// RAW RGB steps too.
out.rgb = rgbHistorySvg({
  red: [[t0, 61], [t0 + 12 * H, 100], [now, 61]],
  green: [[t0, 100], [now, 100]],
  blue: [[t0, 80], [t0 + 12 * H, 0], [now, 80]],
}, t0, now);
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


def _path_points(html, cls="history-line"):
    match = re.search(rf'class="{cls}" d="([^"]+)"', html)
    assert match, html
    return [
        (float(x), float(y))
        for x, y in re.findall(
            r"[ML]([\d.]+) ([\d.]+)", match.group(1))
    ]


def _ticks(html):
    return [
        float(v) for v in re.findall(
            r'class="tick" text-anchor="end">([\d.]+)<', html)
    ]


class O2GraphTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = _run_harness()
        cls.js = CARD_JS.read_text(encoding="utf-8")

    def test_o2_steps_are_square_never_diagonal(self):
        points = _path_points(self.out["o2"])
        for (x1, y1), (x2, y2) in zip(points, points[1:]):
            self.assertTrue(
                x1 == x2 or y1 == y2,
                f"diagonal segment {(x1, y1)} -> {(x2, y2)}")
        # A real vertical jump exists (the 7.8 -> 7.7 step).
        self.assertTrue(any(
            x1 == x2 and y1 != y2
            for (x1, y1), (x2, y2) in zip(points, points[1:])))

    def test_o2_axis_fits_data_limit_on_edge(self):
        ticks = _ticks(self.out["o2"])
        self.assertEqual(len(ticks), 3)
        # Was 5.784-8.016; now a tight axis around 7.7-7.8.
        self.assertLess(max(ticks) - min(ticks), 0.5)
        self.assertGreater(min(ticks), 7.5)
        self.assertIn("Your limit min 6 (below graph)",
                      self.out["o2"])

    def test_near_limits_still_on_axis(self):
        self.assertIn("Your limit min 27.4", self.out["temp"])
        self.assertIn("Your limit max 28.5", self.out["temp"])
        self.assertNotIn("below graph", self.out["temp"])
        self.assertNotIn("above graph", self.out["temp"])
        ticks = _ticks(self.out["temp"])
        self.assertLess(min(ticks), 27.4)
        self.assertGreater(max(ticks), 28.5)

    def test_below_limit_series_solid_blue_edge_labels(self):
        self.assertIn("Your limit min 7.8 (above graph)",
                      self.out["ph"])
        self.assertIn("Your limit max 8.4 (above graph)",
                      self.out["ph"])
        stops = re.findall(
            r'stop-color="(#[0-9a-f]+)"', self.out["ph"])
        self.assertEqual(stops, ["#1e90ff", "#1e90ff"])

    def test_flat_series_minimum_span(self):
        ticks = _ticks(self.out["flat"])
        span = max(ticks) - min(ticks)
        self.assertGreater(span, 0.05)
        self.assertLess(span, 0.2)

    def test_rgb_steps_are_square(self):
        for cls in ("rgb-line",):
            for d in re.findall(rf'class="{cls}" d="([^"]+)"',
                                self.out["rgb"]):
                points = [
                    (float(x), float(y)) for x, y in
                    re.findall(r"[ML]([\d.]+) ([\d.]+)", d)
                ]
                for (x1, y1), (x2, y2) in zip(
                        points, points[1:]):
                    self.assertTrue(x1 == x2 or y1 == y2)

    def test_o2_precision_display_hint_only(self):
        # Raw state passes through; precision=1 only sets
        # the suggested display precision, so the 0.1
        # oxygen steps are Seneye's reported values.
        self.assertIn("only a display hint", SENSOR_PY)
        self.assertIn(
            "_attr_suggested_display_precision", SENSOR_PY)
        o2 = SENSOR_PY.split('key="o2"', 1)[1][:300]
        self.assertIn("precision=1", o2)

    def test_version_bumped(self):
        manifest = json.loads(
            (ROOT / "custom_components" / "seneye"
             / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["version"], "0.5.37")
        self.assertIn('SENEYE_CARD_VERSION = "0.5.37"', self.js)
        self.assertIn("Seneye cards v0.5.37", README)
        self.assertIn("square steps", README)


if __name__ == "__main__":
    unittest.main()
