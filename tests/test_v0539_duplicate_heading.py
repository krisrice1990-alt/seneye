"""v0.5.39 duplicate graph heading removal (simulated).

Reporter (issue #2, 2026-12-26): "History working well.
Don't need duplicate heading within graph." Graph cards
already show name/value/info above the graph, so the graph
panel carries controls only; hover still updates the outer
heading. Panels without an outer heading keep one heading.
"""

import json
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
CARD_JS = (
    ROOT / "custom_components" / "seneye" / "frontend"
    / "seneye-card.js"
)
JS = CARD_JS.read_text(encoding="utf-8")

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
  ";globalThis.__seneye = { spectrumCurveSvg };");
const out = {};
function makeCard(tag) {
  const card = document.createElement(tag);
  card.setConfig({ entities: {
    temperature: "sensor.tank_temperature",
  } });
  card._hass = { language: "en", states: {
    "sensor.tank_temperature": { state: "27.7",
      attributes: { unit_of_measurement: "°C" } },
  } };
  const now = Date.now();
  card._historyKey = "temperature";
  card._history = { points: [[now - 3600000, 27.5], [now, 27.7]],
    windowStart: now - 86400000, windowEnd: now };
  card._historyHours = 24;
  return card;
}
out.graphPanel = makeCard("seneye-graph-card")._historyPanel();
out.fullPanel = makeCard("seneye-card")._historyPanel();
const rgb = { blue: 80, green: 100, red: 61 };
out.spectrumHidden = globalThis.__seneye.spectrumCurveSvg(
  rgb, "RAW Spectrum (PAR)", "", {}, "disclaimer", true);
out.spectrumShown = globalThis.__seneye.spectrumCurveSvg(
  rgb, "RAW Spectrum (PAR)", "", {}, "disclaimer", false);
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


class DuplicateHeadingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = _run()

    def test_graph_panel_controls_only(self):
        panel = self.out["graphPanel"]
        self.assertIn("history-head-controls", panel)
        self.assertNotIn("history-head-title", panel)
        self.assertNotIn("data-history-value", panel)
        self.assertNotIn("data-graph-info=", panel)
        # Controls stay: range picker, more-info. Refresh removed v0.5.50.
        self.assertIn('data-history-hours="24"', panel)
        self.assertIn('data-history-hours="168"', panel)
        self.assertNotIn("data-refresh-history", panel)
        self.assertIn("data-more-info=", panel)
        self.assertIn('data-history-svg="reading"', panel)
        self.assertIn('class="history-hover"', panel)

    def test_panel_without_outer_heading_keeps_one(self):
        panel = self.out["fullPanel"]
        self.assertIn("history-head-title", panel)
        self.assertIn("data-history-value", panel)
        self.assertIn('data-graph-info="temperature"', panel)
        self.assertIn('data-history-hours="24"', panel)

    def test_spectrum_heading_not_duplicated(self):
        self.assertNotIn(
            "<figcaption>", self.out["spectrumHidden"])
        shown = self.out["spectrumShown"]
        self.assertIn("<figcaption>", shown)
        self.assertIn("RAW Spectrum (PAR)", shown)

    def test_hover_updates_outer_heading(self):
        # Hover writes the historic point into the outer
        # graph-now value and restores it on leave/cancel.
        self.assertIn('querySelector(".graph-now-value")', JS)
        self.assertIn("header.innerHTML = shown", JS)
        self.assertIn("header.innerHTML = savedHeader", JS)
        for event in ('"pointermove"', '"pointerdown"',
                      '"pointerleave"', '"pointercancel"'):
            self.assertIn(event, JS)

    def test_version(self):
        manifest = json.loads((
            ROOT / "custom_components" / "seneye"
            / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["version"], "0.5.60")
        self.assertIn('SENEYE_CARD_VERSION = "0.5.60"', JS)


if __name__ == "__main__":
    unittest.main()
