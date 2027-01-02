"""v0.5.40 history shortcut labelled Hx (simulated).

Reporter (issue #2, 2026-12-27): 'Maybe change the "i"
that shorcuts to History "Hx"'. The graph-controls button
opening the entity history/more-info now reads Hx; the
graph-info popup button stays a little i.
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


class HistoryShortcutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = _run()

    def test_history_shortcut_reads_hx(self):
        for panel in (self.out["graphPanel"],
                      self.out["fullPanel"]):
            self.assertIn(
                'class="action history-shortcut" '
                'data-more-info="sensor.tank_temperature" '
                'aria-label="History" title="History">Hx</button>',
                panel)
            self.assertNotIn('data-more-info="sensor.'
                             'tank_temperature" aria-label='
                             '"More info"', panel)

    def test_graph_info_button_stays_i(self):
        panel = self.out["fullPanel"]
        self.assertIn('data-graph-info="temperature"', panel)
        self.assertIn('aria-label="Graph info">i</button>', panel)
        # No other i-labelled button in the graph panel.
        self.assertNotIn(">i</button>",
                         self.out["graphPanel"])

    def test_history_label_translated(self):
        self.assertEqual(JS.count(', history: "'), 10)
        self.assertIn('history: "History"', JS)

    def test_readme_and_version(self):
        self.assertIn("**Hx** history", README)
        manifest = json.loads((
            ROOT / "custom_components" / "seneye"
            / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["version"], "0.5.51")
        self.assertIn('SENEYE_CARD_VERSION = "0.5.51"', JS)


if __name__ == "__main__":
    unittest.main()
