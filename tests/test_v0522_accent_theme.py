"""v0.5.22 HA-theme accent choice (simulated, no HA).

Accent source pick in Configure: preset colour (default,
neutral teal with no preset), HA theme (card follows the
Home Assistant theme accent live), or a custom colour.
The stored custom colour survives theme/preset picks, so
switching back restores it; existing custom entries stay
custom until the user picks something else.
"""

import asyncio
import json
import os
import pathlib
import shutil
import subprocess
import unittest

import test_ha_wiring as wiring

config_flow = wiring.config_flow
const = wiring.const
dashboard_mod = wiring.dashboard_mod
FakeEntry = wiring.FakeEntry

ROOT = pathlib.Path(__file__).resolve().parent.parent
COMPONENT = ROOT / "custom_components" / "seneye"
CARD_JS = COMPONENT / "frontend" / "seneye-card.js"


def _flow(options=None):
    entry = FakeEntry(options=options or {})
    return config_flow.SeneyeConfigFlow.async_get_options_flow(entry)


def _save(options, user_input):
    created = asyncio.run(
        _flow(options).async_step_card_look(user_input)
    )
    assert created["type"] == "create_entry", created
    return created["data"]


class AccentThemeModeTests(unittest.TestCase):
    def test_mode_validation_and_defaults(self):
        validate = const.validate_dashboard_accent_mode
        self.assertEqual(validate("theme", "#ff0080"), "theme")
        self.assertEqual(validate("theme", ""), "theme")
        self.assertEqual(validate("custom", "#ff0080"), "custom")
        self.assertEqual(validate("auto", ""), "auto")
        # New / never-saved entries keep the preset default.
        self.assertEqual(validate(None, None), "auto")
        self.assertEqual(
            dashboard_mod.DashboardSettings.from_options(
                {}
            ).accent,
            "",
        )
        # Legacy colour-only entries stay custom.
        self.assertEqual(validate(None, "#ff0080"), "custom")
        # Corrupt mode falls back safely.
        self.assertEqual(validate("neon", ""), "auto")

    def test_effective_accent_picker_start(self):
        eff = const.effective_dashboard_accent
        # Theme: picker starts on the stored custom colour.
        self.assertEqual(eff("theme", "#ff0080", "pond"), "#ff0080")
        self.assertEqual(eff("theme", "", "pond"), "#42a5f5")
        self.assertEqual(eff("theme", "", "none"), "#26a69a")

    def test_dashboard_settings_pass_theme_through(self):
        settings = dashboard_mod.DashboardSettings.from_options({
            "dashboard_accent_mode": "theme",
            "dashboard_accent": "#ff0080",
            "dashboard_preset": "pond",
        })
        self.assertEqual(settings.accent_mode, "theme")
        self.assertEqual(settings.accent, "theme")
        # Custom still wins as its colour; auto still omits.
        settings = dashboard_mod.DashboardSettings.from_options({
            "dashboard_accent_mode": "custom",
            "dashboard_accent": "#ff0080",
        })
        self.assertEqual(settings.accent, "#ff0080")
        settings = dashboard_mod.DashboardSettings.from_options({
            "dashboard_accent_mode": "auto",
            "dashboard_accent": "#ff0080",
            "dashboard_preset": "pond",
        })
        self.assertEqual(settings.accent, "")

    def test_generated_card_gets_theme_accent(self):
        devices = wiring.DashboardTests()._full_devices()
        settings = dashboard_mod.DashboardSettings.from_options({
            "dashboard_form": "card",
            "dashboard_accent_mode": "theme",
            "dashboard_accent": "#ff0080",
            "dashboard_preset": "pond",
        })
        config = dashboard_mod.build_dashboard_config(
            "card", "entry-1", devices, settings
        )
        cards = [
            c for c in wiring.DashboardTests._all_cards(config)
            if c["type"].startswith("custom:seneye")
        ]
        self.assertTrue(cards)
        for card in cards:
            self.assertEqual(card["accent"], "theme")


class AccentThemeFlowTests(unittest.TestCase):
    def test_pick_theme_keeps_custom_colour(self):
        data = _save(
            {
                "dashboard_accent_mode": "custom",
                "dashboard_accent": "#ff0080",
                "dashboard_preset": "pond",
            },
            {
                "dashboard_accent_mode": "theme",
                "dashboard_accent": [255, 0, 128],
                "dashboard_preset": "pond",
            },
        )
        self.assertEqual(data["dashboard_accent_mode"], "theme")
        self.assertEqual(data["dashboard_accent"], "#ff0080")

    def test_switch_back_to_custom_restores_colour(self):
        data = _save(
            {
                "dashboard_accent_mode": "theme",
                "dashboard_accent": "#ff0080",
            },
            {
                "dashboard_accent_mode": "custom",
                "dashboard_accent": [255, 0, 128],
            },
        )
        self.assertEqual(data["dashboard_accent_mode"], "custom")
        self.assertEqual(data["dashboard_accent"], "#ff0080")
        settings = dashboard_mod.DashboardSettings.from_options(data)
        self.assertEqual(settings.accent, "#ff0080")

    def test_theme_survives_preset_change_and_partial_save(self):
        # Preset change with theme picked: stays theme.
        data = _save(
            {
                "dashboard_accent_mode": "theme",
                "dashboard_accent": "#ff0080",
                "dashboard_preset": "pond",
            },
            {
                "dashboard_accent_mode": "theme",
                "dashboard_accent": [255, 0, 128],
                "dashboard_preset": "freshwater",
            },
        )
        self.assertEqual(data["dashboard_accent_mode"], "theme")
        self.assertEqual(data["dashboard_accent"], "#ff0080")
        # Partial submit with only the colour (older shape)
        # does not knock a theme entry back to custom.
        data = _save(
            {
                "dashboard_accent_mode": "theme",
                "dashboard_accent": "#ff0080",
            },
            {"dashboard_accent": [255, 0, 128]},
        )
        self.assertEqual(data["dashboard_accent_mode"], "theme")
        self.assertEqual(data["dashboard_accent"], "#ff0080")
        # Partial submit with nothing keeps the pair exactly.
        data = _save(
            {
                "dashboard_accent_mode": "theme",
                "dashboard_accent": "#ff0080",
            },
            {},
        )
        self.assertEqual(data["dashboard_accent_mode"], "theme")
        self.assertEqual(data["dashboard_accent"], "#ff0080")

    def test_custom_stays_custom_until_picked_otherwise(self):
        # Existing explicit custom, saved untouched through
        # the new form (source pick included): unchanged.
        data = _save(
            {
                "dashboard_accent_mode": "custom",
                "dashboard_accent": "#ff0080",
                "dashboard_preset": "pond",
            },
            {
                "dashboard_accent_mode": "custom",
                "dashboard_accent": [255, 0, 128],
                "dashboard_preset": "freshwater",
            },
        )
        self.assertEqual(data["dashboard_accent_mode"], "custom")
        self.assertEqual(data["dashboard_accent"], "#ff0080")

    def test_new_entry_untouched_keeps_preset_default(self):
        data = _save({}, {
            "dashboard_accent_mode": "auto",
            "dashboard_accent": [38, 166, 154],
        })
        self.assertEqual(data["dashboard_accent_mode"], "auto")
        self.assertEqual(data["dashboard_accent"], "")

    def test_invalid_mode_is_field_error(self):
        created = asyncio.run(_flow().async_step_card_look({
            "dashboard_accent_mode": "neon",
            "dashboard_accent": [255, 0, 128],
        }))
        self.assertEqual(created["type"], "form")
        self.assertIn("dashboard_accent_mode", created["errors"])

    def test_form_offers_source_pick(self):
        result = asyncio.run(_flow({
            "dashboard_accent_mode": "theme",
            "dashboard_accent": "#ff0080",
        }).async_step_card_look())
        raw = result["data_schema"]
        raw = getattr(raw, "schema", raw)
        schema = {key.key: value for key, value in raw.items()}
        self.assertEqual(
            schema["dashboard_accent_mode"].selector_name,
            "SelectSelector",
        )
        defaults = {
            key.key: key.default for key in raw
            if key.key.startswith("dashboard_accent")
        }
        self.assertEqual(
            defaults["dashboard_accent_mode"], "theme"
        )
        self.assertEqual(
            defaults["dashboard_accent"], [255, 0, 128]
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

const entities = { temperature: "sensor.tank_temperature" };
const states = { "sensor.tank_temperature": {
  state: "25.6", attributes: { unit_of_measurement: "°C" } } };
function render(config) {
  const card = document.createElement("seneye-card");
  card.setConfig({ type: "custom:seneye-card", entities,
    ...config });
  card.hass = { states, language: "en", entities: {},
    devices: {}, callService: () => {} };
  return card.shadowRoot.innerHTML;
}
const out = {};
out.theme = render({ accent: "theme", preset: "pond" });
out.custom = render({ accent: "#ff0080", preset: "pond" });
out.preset = render({ preset: "pond" });
out.none = render({});
const editor = document.createElement("seneye-card-editor");
editor.hass = { states, language: "en", entities: {},
  devices: {} };
editor.setConfig({ type: "custom:seneye-card", entities,
  accent: "theme" });
out.editorHtml = editor.shadowRoot.innerHTML;
editor._changed({ name: "Tank" });
out.editorAccentAfterChange = editor._config.accent;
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


class AccentThemeCardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = _run_harness()

    def test_theme_accent_renders_theme_var(self):
        html = self.out["theme"]
        self.assertIn(
            "--accent: var(--primary-color, #26a69a)", html
        )
        # No hardcoded preset/custom colour as the accent.
        self.assertNotIn("--accent: #42a5f5", html)
        self.assertNotIn("--accent: #ff0080", html)

    def test_custom_and_preset_unchanged(self):
        self.assertIn("--accent: #ff0080", self.out["custom"])
        self.assertIn("--accent: #42a5f5", self.out["preset"])
        self.assertIn("--accent: #26a69a", self.out["none"])

    def test_editor_offers_theme_and_keeps_it(self):
        html = self.out["editorHtml"]
        self.assertIn('id="accent_source"', html)
        self.assertIn("Use HA theme", html)
        self.assertIn("Preset colour", html)
        self.assertIn("Custom colour below", html)
        self.assertIn("Accent follows your Home Assistant", html)
        self.assertEqual(self.out["editorAccentAfterChange"], "theme")

    def test_i18n_label_all_languages(self):
        js = CARD_JS.read_text()
        self.assertEqual(js.count("accent_theme:"), 10)


if __name__ == "__main__":
    unittest.main()
