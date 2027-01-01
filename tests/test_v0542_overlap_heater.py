"""v0.5.42 owner fixes (simulated, no HA).

Reporter (issue #2, 2026-12-27): "Graphs overlapping on
seneye dashboard" and heater controller "says
unavailable". Root cause overlap: generated graph cards
carried a fixed grid_options rows=5, shorter than the
card's real height, so the next row overlapped. Heater:
the row only says unavailable when the picked climate
entity's own HA state is unavailable/unknown; it now
names that entity so the real state is checkable.
"""

import json
import pathlib
import shutil
import subprocess
import unittest

import test_v0526_dashboard_layout as layout

_build = layout._build
_device = layout._device
_cards = layout._cards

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
const out = {};
function heater(state, attrs) {
  const card = document.createElement("seneye-card");
  card.setConfig({ entities: {},
    heater_entity: "climate.itc_306a" });
  card._hass = { language: "en", states: {
    "climate.itc_306a": { state, attributes: attrs || {} },
  } };
  return card._heaterRow();
}
out.unavailable = heater("unavailable",
  { current_temperature: 25, temperature: 26 });
out.heat = heater("heat", { hvac_action: "heating",
  hvac_modes: ["heat", "off"], current_temperature: 25,
  temperature: 26, temperature_unit: "°C" });
const graph = document.createElement("seneye-graph-card");
out.grid = graph.getGridOptions();
out.cardSize = graph.getCardSize();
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


class OverlapTests(unittest.TestCase):
    def test_no_fixed_rows_any_form_or_pick(self):
        for form in ("card", "card_set", "seneye",
                     "compact", "grouped"):
            for pick in ("auto", "2", "3", "4"):
                config = _build(
                    [_device()], form=form,
                    dashboard_columns=pick,
                )
                for view in config["views"]:
                    for card in _cards(view):
                        self.assertNotIn(
                            "rows", card["grid_options"],
                            (form, pick, card["type"]),
                        )

    def test_single_graph_no_fixed_rows(self):
        config = _build(
            [_device()], dashboard_graph_style="single",
        )
        for card in _cards(config["views"][0]):
            self.assertNotIn("rows", card["grid_options"])

    def test_card_css_box_sizing(self):
        self.assertIn(
            ".card {\n        box-sizing: border-box; "
            "max-width: 100%;", JS)
        self.assertIn(
            "svg { width: 100%; max-width: 100%;", JS)


class HeaterStateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = _run()

    def test_unavailable_names_entity_no_stale_values(self):
        html = self.out["unavailable"]
        self.assertIn("unavailable", html)
        self.assertIn("climate.itc_306a", html)
        self.assertNotIn("25", html)

    def test_live_heat_not_unavailable(self):
        html = self.out["heat"]
        self.assertIn("Heating", html)
        self.assertNotIn("heater-unavailable", html)

    def test_hand_added_graph_auto_height(self):
        self.assertNotIn("rows", self.out["grid"])
        self.assertGreaterEqual(self.out["cardSize"], 7)

    def test_readme_heater_unavailable_plain(self):
        self.assertIn(
            "Seneye does not mark a heater", README)
        self.assertIn("Tuya or Local Tuya", README)

    def test_version_pins(self):
        manifest = json.loads(
            (COMPONENT / "manifest.json").read_text())
        self.assertEqual(manifest["version"], "0.5.50")
        self.assertIn(
            'VERSION = "0.5.50"',
            (COMPONENT / "const.py").read_text())
        self.assertIn(
            'SENEYE_CARD_VERSION = "0.5.50"', JS)
        self.assertIn("Seneye cards v0.5.50", README)


if __name__ == "__main__":
    unittest.main()
