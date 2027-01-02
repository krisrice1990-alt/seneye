"""v0.5.50 owner option (issue #2, simulated): card
settings choose RAW graph (square points, default) or
Smooth graph (curved points). Smooth curves through the
reported points only, gaps stay gaps, hover/fit limits
unchanged."""

import json
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
COMPONENT = ROOT / "custom_components" / "seneye"
CARD_JS = COMPONENT / "frontend" / "seneye-card.js"
JS = CARD_JS.read_text(encoding="utf-8")
README = (ROOT / "README.md").read_text(encoding="utf-8")

HARNESS = r"""
const fs = require("fs");
class FakeEl {
  constructor(tag) {
    this.tagName = tag; this.dataset = {}; this.listeners = {};
    this._html = "";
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
const out = {};
const t0 = 1700000000000, t1 = t0 + 86400000;
// Reported points with a long unavailable outage between
// the 3rd and 4th: two segments either way.
const points = [
  [t0 + 3600000, 27.0], [t0 + 7200000, 27.4],
  [t0 + 10800000, 27.2], [t0 + 14400000, null],
  [t0 + 50000000, 28.0], [t0 + 54000000, 27.6],
  [t0 + 58000000, 27.9],
];
out.raw = historySvg(points, 25, 29, "#26a69a", true,
  t0, t1, null, false);
out.smooth = historySvg(points, 25, 29, "#26a69a", true,
  t0, t1, null, false, "smooth");
out.smoothFit = historySvg(points, 25, 29, "#26a69a",
  true, t0, t1, null, true, "smooth");
out.rgbRaw = rgbHistorySvg(
  { red: points, green: points, blue: points }, t0, t1);
out.rgbSmooth = rgbHistorySvg(
  { red: points, green: points, blue: points }, t0, t1,
  "smooth");
// Monotone: curve through a peak never overshoots it.
// Sample the cubic at the peak segment ends via control
// points staying within the reported y range.
out.peak = seneyeSmoothPath(
  [[0, 0], [10, 10], [20, 0], [30, 0]],
  (t) => t, (v) => 100 - v);
out.normSmooth = seneyeNormalizeConfig(
  { graph_style: " Smooth " }).graph_style;
out.normRaw = seneyeNormalizeConfig(
  { graph_style: "RAW" }).graph_style;
out.normBad = seneyeNormalizeConfig(
  { graph_style: "wavy" }).graph_style ?? null;
out.normAbsent = seneyeNormalizeConfig({})
  .graph_style ?? null;
console.log(JSON.stringify(out));
"""


def _lines(svg):
    import re
    return re.findall(r'class="history-line" d="([^"]+)"', svg)


class GraphStyleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        node = shutil.which("node")
        if not node:
            raise unittest.SkipTest("node not available")
        result = subprocess.run(
            [node, "-e", HARNESS, str(CARD_JS)],
            capture_output=True, text=True, timeout=60)
        assert result.returncode == 0, result.stderr
        cls.out = json.loads(result.stdout)

    def test_raw_is_default_square_steps(self):
        self.assertIn('data-graph-style="raw"',
                      self.out["raw"])
        lines = _lines(self.out["raw"])
        # Outage breaks the line: two segments.
        self.assertEqual(len(lines), 2)
        for line in lines:
            self.assertNotIn("C", line)  # no curves
            self.assertIn("L", line)  # square steps

    def test_smooth_curved_through_points_gaps_stay(self):
        self.assertIn('data-graph-style="smooth"',
                      self.out["smooth"])
        lines = _lines(self.out["smooth"])
        self.assertEqual(len(lines), 2)  # gap still breaks
        for line in lines:
            self.assertIn("C", line)  # curved
        # Hover layer preserved.
        self.assertIn("history-hover", self.out["smooth"])

    def test_smooth_with_fit_limits(self):
        self.assertIn('data-graph-style="smooth"',
                      self.out["smoothFit"])
        self.assertIn("Your limit max 29",
                      self.out["smoothFit"])

    def test_rgb_graph_follows_style(self):
        self.assertIn('data-graph-style="raw"',
                      self.out["rgbRaw"])
        self.assertIn('data-graph-style="smooth"',
                      self.out["rgbSmooth"])
        self.assertIn("C", self.out["rgbSmooth"])

    def test_smooth_never_overshoots_peak(self):
        # Peak reported y-pixel is 90 (value 10); every
        # control/end y in the path stays >= 90, so the
        # curve never rises past the reported peak.
        import re
        nums = [float(n) for n in re.findall(
            r"[\d.]+", self.out["peak"])]
        ys = nums[1::2]
        self.assertTrue(ys)
        self.assertGreaterEqual(min(ys), 90)

    def test_config_seneyeNormalizeConfig(self):
        self.assertEqual(self.out["normSmooth"], "smooth")
        self.assertEqual(self.out["normRaw"], "raw")
        self.assertIsNone(self.out["normBad"])
        self.assertIsNone(self.out["normAbsent"])

    def test_editor_option_and_defaults(self):
        self.assertIn('<select id="graph_style">', JS)
        self.assertIn("RAW graph (square points)", JS)
        self.assertIn("Smooth graph (curved points)", JS)
        self.assertIn('graph_style: "raw"', JS)
        self.assertIn(
            'on("graph_style", "change"', JS)
        self.assertIn("_graphStyle()", JS)

    def test_version_and_readme(self):
        manifest = json.loads(
            (COMPONENT / "manifest.json").read_text())
        self.assertEqual(manifest["version"], "0.5.53")
        self.assertIn('VERSION = "0.5.53"',
                      (COMPONENT / "const.py").read_text())
        self.assertIn('SENEYE_CARD_VERSION = "0.5.53"', JS)
        self.assertIn("Seneye cards v0.5.53", README)
        self.assertIn("graph_style: smooth", README)
        self.assertIn("Graph style", README)


if __name__ == "__main__":
    unittest.main()
