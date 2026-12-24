"""v0.5.26 HA-theme refinement (simulated, no HA).

Reporter ask: in HA-theme accent mode the theme primary
colour should show only on selected buttons (24h/7d,
reading chip, active toggles); the graph border should be
the HA card border colour. Card/top borders and dividers
follow the card border colour, headers and unselected
buttons/chips stay neutral. Preset/custom modes unchanged.
"""

import json
import os
import pathlib
import shutil
import subprocess
import unittest

import test_ha_wiring as wiring

dashboard_mod = wiring.dashboard_mod
const = wiring.const

ROOT = pathlib.Path(__file__).resolve().parent.parent
COMPONENT = ROOT / "custom_components" / "seneye"
CARD_JS = COMPONENT / "frontend" / "seneye-card.js"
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
  ph: "sensor.tank_ph",
};
const states = {
  "sensor.tank_temperature": {
    state: "25.6", attributes: { unit_of_measurement: "°C" } },
  "sensor.tank_ph": { state: "7.2", attributes: {} },
};
const hass = { states, language: "en", entities: {},
  devices: {}, callService: () => {} };
function render(tag, config) {
  const card = document.createElement(tag);
  card.setConfig({ type: `custom:${tag}`, entities, ...config });
  card.hass = hass;
  return card;
}
const out = {};
out.theme = render("seneye-card",
  { accent: "theme", preset: "pond" }).shadowRoot.innerHTML;
out.custom = render("seneye-card",
  { accent: "#ff0080", preset: "pond" }).shadowRoot.innerHTML;
out.preset = render("seneye-card",
  { preset: "pond" }).shadowRoot.innerHTML;
function graph(config) {
  const card = render("seneye-graph-card", config);
  const now = Date.now();
  card._historyKey = "temperature";
  card._historyHours = 24;
  card._history = {
    points: [[now - 3600000, 25.0], [now, 25.6]],
    windowStart: now - 86400000, windowEnd: now,
  };
  card._render();
  return card.shadowRoot.innerHTML;
}
out.themeGraph = graph({ accent: "theme" });
out.customGraph = graph({ accent: "#ff0080" });
const editor = document.createElement("seneye-card-editor");
editor.hass = hass;
editor.setConfig({ type: "custom:seneye-card", entities,
  accent: "theme" });
out.editorHtml = editor.shadowRoot.innerHTML;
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


class HaThemeRefinementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = _run_harness()
        cls.js = CARD_JS.read_text(encoding="utf-8")

    def test_card_top_graph_borders_use_ha_card_border(self):
        html = self.out["theme"]
        self.assertIn("accent-theme", html)
        self.assertIn(
            "--seneye-card-border: var(--ha-card-border-color,",
            html)
        self.assertIn(
            "var(--divider-color, rgba(127,127,127,.25))", html)
        self.assertIn(
            "border-top: 1px solid var(--seneye-card-border)",
            html)
        self.assertIn(
            ".card.accent-theme .history {", html)
        self.assertIn(
            ".card.accent-theme figure.spectrum-curve {", html)
        # Graph panel card carries the same theme class/CSS.
        self.assertIn("accent-theme", self.out["themeGraph"])

    def test_primary_only_on_selected_states(self):
        html = self.out["themeGraph"]
        # Selected 24h + selected reading chip render active;
        # 7d and the other chip do not.
        self.assertIn(
            'class="action range active" data-history-hours="24"',
            html)
        self.assertIn(
            'class="action range " data-history-hours="168"',
            html)
        self.assertIn('class="chip active"', html)
        self.assertIn('class="chip "', html)
        for selector in (
            ".card.accent-theme .action.active,",
            ".card.accent-theme .chip.active,",
            ".card.accent-theme .heater-control.active {",
            ".card.accent-theme .tile.selected,",
            ".card.accent-theme .strip-item.selected {",
        ):
            self.assertIn(selector, html)
        self.assertIn(
            "background: var(--primary-color, #26a69a)", html)
        # Unselected buttons/chips: neutral theme surface.
        self.assertIn(".card.accent-theme .action,", html)
        self.assertIn(".card.accent-theme .chip {", html)
        self.assertIn(
            "background: var(--secondary-background-color,", html)
        self.assertIn(
            "color: var(--primary-text-color, inherit)", html)
        # Header preset label neutral; graph last-point dot
        # neutral in theme mode, accent in custom mode.
        self.assertIn(".card.accent-theme .preset {", html)
        self.assertIn(
            "color: var(--secondary-text-color, inherit)", html)
        self.assertIn(
            "fill:var(--secondary-text-color, #9e9e9e)", html)
        self.assertIn("fill:#ff0080", self.out["customGraph"])

    def test_preset_and_custom_unchanged(self):
        self.assertIn("--accent: #ff0080", self.out["custom"])
        self.assertIn("--accent: #42a5f5", self.out["preset"])
        for html in (self.out["custom"], self.out["preset"]):
            self.assertNotIn('kind-full accent-theme"', html)
            self.assertIn(
                "border-top: 4px solid var(--accent)", html)
            self.assertIn(
                ".action { appearance: none; cursor: pointer; "
                "color: inherit;\n        border: 1px solid "
                "var(--accent);", html)

    def test_editor_and_configure_wording(self):
        html = self.out["editorHtml"]
        self.assertIn(
            "primary on selected buttons, HA card border", html)
        self.assertIn(
            "primary colour only on selected buttons and chips",
            html)
        self.assertIn(
            "card border colour for the card, top and graph "
            "borders", html)
        self.assertNotIn(
            "primary colour for the top border, chips and "
            "buttons", html)
        strings = (COMPONENT / "strings.json").read_bytes()
        translations = (
            COMPONENT / "translations" / "en.json").read_bytes()
        self.assertEqual(strings, translations)
        text = strings.decode("utf-8")
        self.assertIn(
            "primary colour only on selected buttons and chips",
            text)
        self.assertIn("card border colour", text)
        self.assertIn(
            "primary on selected buttons, HA card border",
            const.DASHBOARD_ACCENT_MODE_LABELS["theme"])

    def test_generated_dashboard_cards_get_theme(self):
        devices = wiring.DashboardTests()._full_devices()
        settings = dashboard_mod.DashboardSettings.from_options({
            "dashboard_form": "card",
            "dashboard_accent_mode": "theme",
            "dashboard_graph_style": "panel",
        })
        config = dashboard_mod.build_dashboard_config(
            "card", "entry-1", devices, settings)
        cards = [
            c for c in wiring.DashboardTests._all_cards(config)
            if c["type"].startswith("custom:seneye")
        ]
        self.assertTrue(cards)
        # Panel graph cards included, all theme-accented.
        self.assertTrue(any(
            c["type"] == "custom:seneye-graph-card"
            for c in cards))
        for card in cards:
            self.assertEqual(card["accent"], "theme")

    def test_version_and_readme(self):
        manifest = json.loads(
            (COMPONENT / "manifest.json").read_text())
        self.assertEqual(manifest["version"], "0.5.28")
        self.assertEqual(const.VERSION, "0.5.28")
        self.assertIn(
            'SENEYE_CARD_VERSION = "0.5.28"', self.js)
        self.assertIn("Seneye cards v0.5.28", README)
        self.assertIn("seneye/v0.5.28/blueprints", README)
        self.assertIn(
            "primary colour\n  only on selected buttons and "
            "chips", README)
        self.assertIn("card border\n  colour for the card, "
                      "top and graph borders", README)


if __name__ == "__main__":
    unittest.main()
