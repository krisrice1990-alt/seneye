"""v0.5.26 graph fixes (simulated, no HA).

Reporter issues on the card graphs: RAW RGB history drew a
diagonal ramp across a long empty gap with vertical
bars/gaps; grey R/G/B chip dots; RAW RGB missing the
spectrum disclaimer; spectrum note clipped at the right
edge; °C superscript-like beside the big number. Plus the
opt-in Min/Avg/Max stats line (show_stats, default off).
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
  ph: "sensor.tank_ph",
  light_red: "sensor.tank_light_red",
  light_green: "sensor.tank_light_green",
  light_blue: "sensor.tank_light_blue",
};
const measured = new Date(Date.now() - 600000).toISOString();
const states = {
  "sensor.tank_temperature": {
    state: "25.6", attributes: { unit_of_measurement: "°C" } },
  "sensor.tank_ph": { state: "7.2", attributes: {} },
  "sensor.tank_light_red": { state: "62.0",
    attributes: { widget: "par", measured_at: measured } },
  "sensor.tank_light_green": { state: "100.0",
    attributes: { widget: "par", measured_at: measured } },
  "sensor.tank_light_blue": { state: "83.0",
    attributes: { widget: "par", measured_at: measured } },
};
const hass = { states, language: "en", entities: {},
  devices: {}, callService: () => {},
  callApi: async () => [[]] };
const H = 3600000;
const now = Date.now();
const t0 = now - 24 * H;
// Points every 30 min from an offset, values cycling.
function cluster(startH, count, base) {
  return Array.from({ length: count }, (_, i) =>
    [t0 + (startH + i * 0.5) * H, base + i]);
}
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
function pointsGraph(points, config = {}, hours = 24) {
  return graph({ reading: "temperature", ...config },
    "temperature",
    { points, windowStart: t0, windowEnd: now }, hours);
}

(async () => {
  const out = {};
  // 1. Silent gap (no rows at all for 8h) between dense
  // 30-min clusters: two lines, no diagonal across.
  out.silentGap = pointsGraph(
    [...cluster(0, 5, 24), ...cluster(10, 5, 26)]);
  // Unavailable row between dense points breaks too.
  out.nullBreak = pointsGraph(
    [...cluster(0, 5, 24), [t0 + 2.5 * H, null],
     ...cluster(3, 5, 26)]);
  // Isolated point between gaps draws as a dot.
  out.isolated = pointsGraph(
    [...cluster(0, 5, 24), [t0 + 10 * H, 30],
     ...cluster(20, 5, 26)]);
  // Real zeros (lights off) join like any other point.
  out.zeros = pointsGraph(
    [[t0, 0], [t0 + 0.5 * H, 0], [t0 + H, 0],
     [t0 + 1.5 * H, 10], [t0 + 2 * H, 20]]);
  // One missed 30-min sample joins; two missed (1.5h
  // silent) step-hold since v0.5.28 — change-only history
  // means silent is usually just an unchanged value.
  out.oneMissed = pointsGraph(
    [...cluster(0, 5, 24), ...cluster(3, 5, 26)]);
  out.twoMissed = pointsGraph(
    [...cluster(0, 5, 24), ...cluster(3.5, 5, 26)]);
  // Sparse-but-regular 4h spacing still joins.
  out.sparse = pointsGraph(
    Array.from({ length: 6 }, (_, i) => [t0 + i * 4 * H, 24 + i]));
  // Near-vertical sliver segment: line but no shade bar.
  out.sliver = pointsGraph(
    [...cluster(0, 5, 24),
     [t0 + 20 * H, 10], [t0 + 20 * H + 60000, 90]]);
  // Duplicate timestamps collapse (no vertical line).
  out.duplicate = pointsGraph(
    [...cluster(0, 5, 24), [t0 + 2 * H, 99],
     ...cluster(2.5, 3, 26)]);
  // RAW RGB: same break rule per channel + narrow sliver.
  const rgbSeries = {
    red: [...cluster(0, 5, 10), ...cluster(12, 5, 40),
      [t0 + 22 * H, 5], [t0 + 22 * H + 60000, 95]],
    green: [...cluster(0, 5, 20), ...cluster(12, 5, 50)],
    blue: [...cluster(0, 5, 30), ...cluster(12, 5, 60)],
  };
  out.rgb = graph({ reading: "rgb" }, "rgb",
    { series: rgbSeries, windowStart: t0, windowEnd: now });
  out.raw = graph({ reading: "raw" }, "raw", { raw: true });
  // Light card carries the spectrum curve + note.
  const light = document.createElement("seneye-light-card");
  light.setConfig({ type: "custom:seneye-light-card",
    model: "reef", entities });
  light.hass = hass;
  out.light = light.shadowRoot.innerHTML;

  // Loader parsing: 0 stays 0, unavailable/unknown/empty
  // become null breaks.
  const loadCard = document.createElement("seneye-graph-card");
  loadCard.setConfig({ type: "custom:seneye-graph-card",
    model: "reef", reading: "temperature", entities });
  const rows = [
    { state: "0", last_changed: new Date(t0).toISOString() },
    { state: "unavailable",
      last_changed: new Date(t0 + H).toISOString() },
    { state: "", last_changed: new Date(t0 + 2 * H).toISOString() },
    { state: "unknown",
      last_changed: new Date(t0 + 3 * H).toISOString() },
    { state: "12.5",
      last_changed: new Date(t0 + 4 * H).toISOString() },
  ];
  loadCard.hass = { ...hass, callApi: async () => [rows] };
  await new Promise((resolve) => setTimeout(resolve, 20));
  out.loadedPoints = loadCard._history.points.map(
    ([t, v]) => [(t - t0) / H, v]);

  // 6. Stats: default off, on, RGB per channel, no data,
  // RAW (current-only) has none, string "true" honoured.
  const statPoints = [[t0 + H, 24], [t0 + 2 * H, 26],
    [t0 + 3 * H, 25]];
  out.statsDefault = pointsGraph(statPoints);
  out.statsOn = pointsGraph(statPoints, { show_stats: true });
  out.statsString = pointsGraph(statPoints,
    { show_stats: "true" });
  out.statsRgb = graph({ reading: "rgb", show_stats: true },
    "rgb", { series: {
      red: [[t0 + H, 10], [t0 + 2 * H, 40], [t0 + 3 * H, 25]],
      green: [[t0 + H, null]],
      blue: [[t0 + H, 80], [t0 + 2 * H, 100]],
    }, windowStart: t0, windowEnd: now });
  out.statsError = graph(
    { reading: "temperature", show_stats: true },
    "temperature", { error: "No history in this range yet." });
  out.statsOutsideWindow = pointsGraph(
    [[t0 - 5 * H, 20]], { show_stats: true });
  out.statsRaw = graph({ reading: "raw", show_stats: true },
    "raw", { raw: true });

  // Period switch recomputes: 24h stats exclude the 3-day
  // old point, 7d stats include it.
  const periodCard = document.createElement("seneye-graph-card");
  periodCard.setConfig({ type: "custom:seneye-graph-card",
    model: "reef", reading: "temperature",
    show_stats: true, entities });
  const periodRows = [
    { state: "20",
      last_changed: new Date(now - 72 * H).toISOString() },
    { state: "24",
      last_changed: new Date(now - 2 * H).toISOString() },
    { state: "26",
      last_changed: new Date(now - H).toISOString() },
  ];
  periodCard.hass = { ...hass,
    callApi: async (method, path) => {
      const start = Date.parse(
        decodeURIComponent(path.split("history/period/")[1]
          .split("?")[0]));
      return [periodRows.filter((row) =>
        Date.parse(row.last_changed) >= start)];
    } };
  await new Promise((resolve) => setTimeout(resolve, 20));
  out.stats24h = periodCard.shadowRoot.innerHTML;
  periodCard._historyHours = 168;
  await periodCard._loadHistory("temperature");
  out.stats7d = periodCard.shadowRoot.innerHTML;

  // Editor toggle + persistence (graph + full, not status).
  function editor(tag, config = {}) {
    const el = document.createElement(tag);
    el.hass = hass;
    el.setConfig({ type: `custom:${tag.replace("-editor", "")}`,
      model: "reef", entities, ...config });
    return el;
  }
  const graphEditor = editor("seneye-graph-card-editor");
  out.graphEditorHtml = graphEditor.shadowRoot.innerHTML;
  graphEditor._changed({ show_stats: true });
  out.editorStatsOn = graphEditor._config;
  graphEditor._changed({ show_stats: false });
  out.editorStatsOff = graphEditor._config;
  out.fullEditorHtml =
    editor("seneye-card-editor").shadowRoot.innerHTML;
  out.statusEditorHtml =
    editor("seneye-status-card-editor").shadowRoot.innerHTML;
  const statusEditor = editor("seneye-status-card-editor",
    { show_stats: true });
  statusEditor._changed({ name: "Tank" });
  out.statusEditorConfig = statusEditor._config;

  // Accent behaviour preserved alongside the fixes.
  out.themeGraph = pointsGraph(statPoints,
    { accent: "theme", show_stats: true });
  out.customGraph = pointsGraph(statPoints,
    { accent: "#ff0080", show_stats: true });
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


def _lines(html, cls="history-line"):
    return re.findall(rf'class="{cls}" d="([^"]+)"', html)


def _x_span(path):
    xs = [float(x) for x in re.findall(r"[ML]([\d.]+) ", path)]
    return max(xs) - min(xs), xs


class GraphFixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = _run_harness()
        cls.js = CARD_JS.read_text(encoding="utf-8")

    # 1. History gaps.
    def test_silent_gap_breaks_no_diagonal(self):
        # v0.5.29: silent gaps step-hold however long (a
        # stable overnight reading writes no rows); only
        # unavailable stretches over 6h break. One line,
        # diagonal across the silent stretch.
        lines = _lines(self.out["silentGap"])
        self.assertEqual(len(lines), 1)

    def test_unavailable_row_breaks(self):
        # v0.5.30: a brief unavailable stretch (restart /
        # re-auth) bridges step-hold; only >6h breaks.
        self.assertEqual(len(_lines(self.out["nullBreak"])), 1)

    def test_isolated_point_is_a_dot(self):
        # Silent stretches around the point step-hold, so
        # it joins the line instead of sitting as a dot.
        html = self.out["isolated"]
        self.assertEqual(html.count('class="history-isolated"'), 0)
        self.assertEqual(len(_lines(html)), 1)

    def test_real_zeros_do_not_break(self):
        html = self.out["zeros"]
        self.assertEqual(len(_lines(html)), 1)
        self.assertNotIn('class="history-isolated"', html)

    def test_gap_threshold_follows_spacing(self):
        self.assertEqual(len(_lines(self.out["oneMissed"])), 1)
        # v0.5.28: a 1.5h silent gap step-holds, one line.
        self.assertEqual(len(_lines(self.out["twoMissed"])), 1)
        # Sparse-but-regular series still joins.
        self.assertEqual(len(_lines(self.out["sparse"])), 1)

    def test_no_vertical_shade_bars(self):
        html = self.out["sliver"]
        self.assertEqual(len(_lines(html)), 1)
        self.assertEqual(html.count('class="history-shade"'), 1)
        rgb = self.out["rgb"]
        self.assertEqual(len(_lines(rgb, "rgb-line")), 3)
        self.assertEqual(rgb.count('class="rgb-shade"'), 3)

    def test_duplicate_timestamps_collapse(self):
        # v0.5.38 square steps repeat an x at each jump, so
        # collapse now means x never goes backwards and
        # every segment is horizontal or vertical.
        for line in _lines(self.out["duplicate"]):
            _, xs = _x_span(line)
            self.assertEqual(xs, sorted(xs))
            points = [
                (float(x), float(y)) for x, y in
                re.findall(r"[ML]([\d.]+) ([\d.]+)", line)
            ]
            for (x1, y1), (x2, y2) in zip(points, points[1:]):
                self.assertTrue(x1 == x2 or y1 == y2)

    def test_rgb_gap_breaks_per_channel(self):
        # Silent stretches step-hold per channel: one line
        # per channel, holding flat to the window end.
        self.assertEqual(
            len(_lines(self.out["rgb"], "rgb-line")), 3)

    def test_loader_zero_vs_missing(self):
        self.assertEqual(
            self.out["loadedPoints"],
            [[0, 0], [1, None], [2, None], [3, None],
             [4, 12.5]])

    # 2. Coloured dots.
    def test_coloured_dots_chips_and_headers(self):
        html = self.out["rgb"]
        for channel, colour in (("red", "#ef5350"),
                                ("green", "#66bb6a"),
                                ("blue", "#42a5f5")):
            self.assertIn(
                f'data-rgb-dot="{channel}" '
                f'style="background:{colour}"', html)
        # RGB chip dots in R/G/B order before the label.
        chip = re.search(
            r'data-graph-reading="rgb".*?</button>', html,
            re.S).group(0)
        self.assertLess(chip.index('data-rgb-dot="red"'),
                        chip.index('data-rgb-dot="green"'))
        self.assertLess(chip.index('data-rgb-dot="green"'),
                        chip.index('data-rgb-dot="blue"'))
        self.assertIn(">RGB</button>", chip)
        # RAW chip + header dots in curve order B/G/R.
        raw_chip = re.search(
            r'data-graph-reading="raw".*?</button>', html,
            re.S).group(0)
        self.assertLess(raw_chip.index('data-rgb-dot="blue"'),
                        raw_chip.index('data-rgb-dot="red"'))
        self.assertIn(">RAW</button>", raw_chip)
        self.assertIn('class="rgb-dots"', self.out["raw"])
        # Spectrum figcaption dots + RGB legend dots.
        self.assertIn('class="rgb-dots"', self.out["light"])
        self.assertEqual(
            html.count('class="rgb-legend-dot"'), 3)

    # 3. RAW RGB disclaimer parity.
    def test_rgb_disclaimer_matches_raw(self):
        # v0.5.38: no mouseover title; both graphs carry a
        # tap info button opening the modal. v0.5.41: the
        # RGB blurb lives in that modal only, not written
        # under the graph, and exactly one info i each.
        self.assertIn('data-graph-info="rgb"', self.out["rgb"])
        self.assertIn('data-graph-info="raw"', self.out["raw"])
        self.assertNotIn('class="spectrum-info"', self.out["rgb"])
        self.assertNotIn("Seneye reports only B/G/R %",
                         self.out["raw"])
        self.assertNotIn(
            "not a measured wavelength spectrum",
            self.out["raw"])
        self.assertEqual(
            self.out["rgb"].count('data-graph-info="rgb"'), 1)
        self.assertEqual(
            self.out["raw"].count('data-graph-info="raw"'), 1)

    # 4. Spectrum note wraps inside the card.
    def test_spectrum_note_wraps(self):
        html = self.out["light"]
        self.assertIn(".spectrum-empty, .spectrum-note {", html)
        self.assertIn("overflow-wrap: anywhere", html)
        self.assertIn("max-width: 100%", html)
        self.assertIn("minmax(min(250px, 100%), 1fr)", html)
        self.assertIn("figure.spectrum-curve {", html)
        self.assertIn("box-sizing: border-box", html)

    # 5. Unit baseline.
    def test_unit_baseline_alignment(self):
        html = self.out["statsOn"]
        self.assertIn("25.6<small>°C</small>", html)
        self.assertIn(
            ".graph-now small { font-size: 1rem;", html)
        self.assertIn(
            ".tile-value small { font-size: .95rem;", html)
        self.assertIn(
            ".strip-value small { font-size: .82rem;", html)
        self.assertGreaterEqual(
            html.count("vertical-align: baseline"), 3)

    # 6. Stats.
    def test_stats_default_off_and_on(self):
        self.assertNotIn(
            "data-history-stats", self.out["statsDefault"])
        html = self.out["statsOn"]
        self.assertIn('data-history-stats="temperature"', html)
        self.assertIn(
            "history-stat-min\">Min 24.0 °C</span>", html)
        self.assertIn(
            "history-stat-avg\">Avg 25.0 °C</span>", html)
        self.assertIn(
            "history-stat-max\">Max 26.0 °C</span>", html)
        self.assertNotIn("(24h)", html)
        # Hand-written YAML string boolean honoured.
        self.assertIn("data-history-stats", self.out["statsString"])

    def test_stats_rgb_per_channel(self):
        html = self.out["statsRgb"]
        self.assertIn('data-history-stats="rgb"', html)
        self.assertIn("R Min 10.0%</span>", html)
        self.assertIn("Avg 25.0%</span>", html)
        self.assertIn("Max 40.0%</span>", html)
        self.assertIn("G —", html)
        self.assertIn("B Min 80.0%</span>", html)
        self.assertIn("Max 100%</span>", html)

    def test_stats_no_data_no_line(self):
        self.assertNotIn("data-history-stats", self.out["statsError"])
        self.assertNotIn(
            "data-history-stats", self.out["statsOutsideWindow"])
        # RAW Spectrum is current-only: no period stats.
        self.assertNotIn("data-history-stats", self.out["statsRaw"])

    def test_stats_period_switch_recomputes(self):
        self.assertIn(
            "Min 24.0 °C</span>", self.out["stats24h"])
        self.assertNotIn("(24h)", self.out["stats24h"])
        self.assertIn(
            "Min 20.0 °C</span>", self.out["stats7d"])
        self.assertIn("Avg 23.3 °C</span>", self.out["stats7d"])
        self.assertNotIn("(7d)", self.out["stats7d"])

    def test_stats_editor_toggle_and_persistence(self):
        for html in (self.out["graphEditorHtml"],
                     self.out["fullEditorHtml"]):
            self.assertIn('id="show_stats"', html)
            self.assertIn("Show min, average and max", html)
        self.assertNotIn(
            'id="show_stats"', self.out["statusEditorHtml"])
        self.assertTrue(self.out["editorStatsOn"]["show_stats"])
        # Back to the default: the key drops out.
        self.assertNotIn("show_stats", self.out["editorStatsOff"])
        # A status card never keeps the dead option.
        self.assertNotIn(
            "show_stats", self.out["statusEditorConfig"])
        # Label in every card language.
        self.assertEqual(
            len(re.findall(r'show_stats: "', self.js)), 10)
        self.assertIn("show_stats: false", self.js)

    def test_accent_behaviour_preserved(self):
        self.assertIn("accent-theme", self.out["themeGraph"])
        self.assertIn("--accent: #ff0080",
                      self.out["customGraph"])
        self.assertIn("data-history-stats", self.out["themeGraph"])
        self.assertIn("data-history-stats", self.out["customGraph"])


if __name__ == "__main__":
    unittest.main()
