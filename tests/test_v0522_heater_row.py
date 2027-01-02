"""v0.5.22 heater controller row (simulated, no HA).

Optional climate entity picked in Configure / card editor,
shown under the temperature: state, probe vs
Seneye temperature, target, and a plain alarm warning when
the climate entity itself exposes one. Hand-mapped setups
with no climate entity can pick the heater as separate
pieces instead (switch / probe / target / alarm); the
climate pick wins when both are set. Controls forwarding
is covered in test_v0523_heater_controls.py; rendering
the row alone calls no service.
"""

import json
import os
import pathlib
import shutil
import subprocess
import unittest

import test_ha_wiring as wiring

view_cards = wiring.view_cards

const = wiring.const
dashboard_mod = wiring.dashboard_mod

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

const entities = { temperature: "sensor.tank_temperature",
  ph: "sensor.tank_ph", nh3: "sensor.tank_nh3",
  nh4: "sensor.tank_nh4", o2: "sensor.tank_o2" };
function statesWith(heater) {
  const states = {
    "sensor.tank_temperature": { state: "25.6",
      attributes: { unit_of_measurement: "°C" } },
    "sensor.tank_ph": { state: "7.1", attributes: {} },
    "sensor.tank_nh3": { state: "0.01", attributes: {} },
    "sensor.tank_nh4": { state: "50", attributes: {} },
    "sensor.tank_o2": { state: "7", attributes: {} },
  };
  if (heater) states["climate.heater"] = heater;
  return states;
}
function render(tag, config, states) {
  const card = document.createElement(tag);
  card.setConfig({ type: `custom:${tag}`, entities, ...config });
  card.hass = { states, language: "en", entities: {},
    devices: {}, callService: () => {
      throw new Error("heater row must not call services");
    } };
  return card.shadowRoot.innerHTML;
}
const picked = { heater_entity: "climate.heater" };
const heating = { state: "heat", attributes: {
  hvac_action: "heating", current_temperature: 26.0,
  target_temp_low: 24.0, target_temp_high: 26.0,
  temperature_unit: "°C" } };

const out = {};
out.unpicked = render("seneye-card", {}, statesWith(heating));
out.heating = render("seneye-card", picked, statesWith(heating));
out.idle = render("seneye-card", picked, statesWith(
  { state: "heat", attributes: { ...heating.attributes,
    hvac_action: "idle" } }));
out.off = render("seneye-card", picked, statesWith(
  { state: "off", attributes: { ...heating.attributes,
    hvac_action: "heating" } }));
out.paused = render("seneye-card", picked, statesWith(
  { state: "fan_only", attributes: heating.attributes }));
out.singleTarget = render("seneye-card", picked, statesWith(
  { state: "heat", attributes: { hvac_action: "heating",
    current_temperature: 77.0, temperature: 78.8,
    temperature_unit: "°F" } }));
out.unavailable = render("seneye-card", picked, statesWith(
  { state: "unavailable", attributes: heating.attributes }));
out.missing = render("seneye-card", picked, statesWith(null));
out.badDomain = render("seneye-card",
  { heater_entity: "switch.heater" }, statesWith(heating));
out.alarm = render("seneye-card", picked, statesWith(
  { state: "heat", attributes: { ...heating.attributes,
    alarm: true } }));
out.alarmSettingOnly = render("seneye-card", picked,
  statesWith({ state: "heat", attributes: {
    ...heating.attributes, high_temp_alarm: 30,
    alarm_enabled: true } }));
out.compact = render("seneye-compact-card", picked,
  statesWith(heating));
out.statusKind = render("seneye-status-card", picked,
  statesWith(heating));
out.spanish = render("seneye-card",
  { ...picked, language: "es" }, statesWith(heating));
// Hand-mapped pieces (no climate entity picked).
const pieces = {
  heater_switch_entity: "switch.heater",
  heater_probe_entity: "sensor.heater_probe",
  heater_target_entity: "number.heater_target",
  heater_alarm_entity: "binary_sensor.heater_alarm",
};
function pieceStates(switchState, alarmState) {
  const states = statesWith(null);
  states["switch.heater"] = { state: switchState,
    attributes: {} };
  states["sensor.heater_probe"] = { state: "26.0",
    attributes: { unit_of_measurement: "°C" } };
  states["number.heater_target"] = { state: "25.5",
    attributes: { unit_of_measurement: "°C" } };
  states["binary_sensor.heater_alarm"] = {
    state: alarmState, attributes: {} };
  return states;
}
out.piecesOn = render("seneye-card", pieces,
  pieceStates("on", "off"));
out.piecesOffAlarm = render("seneye-card", pieces,
  pieceStates("off", "on"));
out.piecesProbeOnly = render("seneye-card",
  { heater_probe_entity: "sensor.heater_probe" },
  pieceStates("on", "off"));
out.piecesUnavailable = render("seneye-card", pieces,
  pieceStates("unavailable", "unavailable"));
out.piecesMissing = render("seneye-card",
  { heater_switch_entity: "switch.gone" },
  statesWith(null));
out.piecesBadDomain = render("seneye-card",
  { heater_switch_entity: "climate.heater" },
  statesWith(heating));
// Climate pick wins over pieces when both are set.
out.climateWins = render("seneye-card",
  { ...picked, ...pieces },
  { ...pieceStates("off", "on"),
    "climate.heater": heating });
out.piecesSpanish = render("seneye-card",
  { ...pieces, language: "es" }, pieceStates("on", "off"));
// Editor picker on the full card editor.
const editor = document.createElement("seneye-card-editor");
editor.hass = { states: statesWith(heating), language: "en",
  entities: {}, devices: {} };
editor.setConfig({ type: "custom:seneye-card", entities,
  ...picked, ...pieces });
out.editorHtml = editor.shadowRoot.innerHTML;
editor._changed({ name: "Tank" });
out.editorHeaterAfterChange = editor._config.heater_entity;
out.editorPiecesAfterChange = {
  switch: editor._config.heater_switch_entity,
  probe: editor._config.heater_probe_entity,
  target: editor._config.heater_target_entity,
  alarm: editor._config.heater_alarm_entity,
};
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


class HeaterValidatorTests(unittest.TestCase):
    def test_validator(self):
        good = const.validate_dashboard_heater_entity
        self.assertEqual(good("climate.heater"), "climate.heater")
        self.assertEqual(good(" Climate.Heater "), "climate.heater")
        for bad in ("switch.heater", "sensor.temp", "climate.",
                    "climate.a-b", "climate.a.b", "", None, 5):
            self.assertEqual(good(bad), "")

    def test_settings_from_options(self):
        settings = dashboard_mod.DashboardSettings.from_options(
            {"dashboard_heater_entity": "climate.heater"})
        self.assertEqual(settings.heater_entity, "climate.heater")
        settings = dashboard_mod.DashboardSettings.from_options(
            {"dashboard_heater_entity": "switch.heater"})
        self.assertEqual(settings.heater_entity, "")
        settings = dashboard_mod.DashboardSettings.from_options({})
        self.assertEqual(settings.heater_entity, "")

    def test_piece_validators(self):
        cases = [
            (const.validate_dashboard_heater_switch_entity,
             ("switch.heater", "input_boolean.heater"),
             ("climate.heater", "sensor.heater", "", None)),
            (const.validate_dashboard_heater_probe_entity,
             ("sensor.heater_probe",),
             ("switch.heater", "number.heater", "", None)),
            (const.validate_dashboard_heater_target_entity,
             ("sensor.target", "number.target",
              "input_number.target"),
             ("switch.target", "climate.target", "", None)),
            (const.validate_dashboard_heater_alarm_entity,
             ("binary_sensor.heater_alarm",),
             ("sensor.alarm", "switch.alarm", "", None)),
        ]
        for check, good_ids, bad_ids in cases:
            for entity_id in good_ids:
                self.assertEqual(check(entity_id), entity_id)
                self.assertEqual(
                    check(f" {entity_id.title()} "), entity_id)
            for bad in bad_ids:
                self.assertEqual(check(bad), "")

    def test_piece_settings_from_options(self):
        settings = dashboard_mod.DashboardSettings.from_options({
            "dashboard_heater_switch_entity": "switch.heater",
            "dashboard_heater_probe_entity": "sensor.probe",
            "dashboard_heater_target_entity": "number.target",
            "dashboard_heater_alarm_entity":
                "binary_sensor.alarm",
        })
        self.assertEqual(settings.heater_switch_entity,
                         "switch.heater")
        self.assertEqual(settings.heater_probe_entity,
                         "sensor.probe")
        self.assertEqual(settings.heater_target_entity,
                         "number.target")
        self.assertEqual(settings.heater_alarm_entity,
                         "binary_sensor.alarm")
        settings = dashboard_mod.DashboardSettings.from_options({
            "dashboard_heater_switch_entity": "climate.heater",
            "dashboard_heater_alarm_entity": "sensor.alarm",
        })
        self.assertEqual(settings.heater_switch_entity, "")
        self.assertEqual(settings.heater_alarm_entity, "")
        settings = dashboard_mod.DashboardSettings.from_options({})
        self.assertEqual(settings.heater_switch_entity, "")
        self.assertEqual(settings.heater_probe_entity, "")
        self.assertEqual(settings.heater_target_entity, "")
        self.assertEqual(settings.heater_alarm_entity, "")


class HeaterDashboardTests(unittest.TestCase):
    def _devices(self):
        keys = ("temperature", "ph", "nh3", "nh4", "o2")
        return [{
            "device_id": "1", "name": "Tank", "model": "reef",
            "entities": {k: f"sensor.tank_{k}" for k in keys},
            "range_confirmed": True,
            "range_values": dict(
                const.RANGE_PRESET_VALUES["reef"]),
            "slide_days_left": 23,
        }]

    def _config(self, form, options):
        return dashboard_mod.build_dashboard_config(
            form, "entry-1", self._devices(),
            dashboard_mod.DashboardSettings.from_options(options))

    def test_custom_card_pass_through_on_off(self):
        config = self._config("card", {
            "dashboard_heater_entity": "climate.heater",
            "dashboard_gauges": "off",
            "dashboard_slide_countdown": "off",
            "dashboard_big_spectrum": "off",
        })
        card = view_cards(config["views"][0])[0]
        self.assertEqual(card["heater_entity"], "climate.heater")
        config = self._config("card", {
            "dashboard_gauges": "off",
            "dashboard_slide_countdown": "off",
            "dashboard_big_spectrum": "off",
        })
        card = view_cards(config["views"][0])[0]
        self.assertNotIn("heater_entity", card)

    def test_builtin_form_heater_tile_under_temperature(self):
        for form in ("seneye", "grouped", "compact"):
            config = self._config(form, {
                "dashboard_heater_entity": "climate.heater",
            })
            cards = view_cards(config["views"][0])
            tiles = [c for c in cards
                     if c.get("type") == "tile"
                     and c.get("entity") == "climate.heater"]
            self.assertEqual(len(tiles), 1, form)
            self.assertEqual(tiles[0]["name"], "Heater")
            index = cards.index(tiles[0])
            before = json.dumps(cards[index - 1])
            self.assertIn("sensor.tank_temperature", before, form)
            config = self._config(form, {})
            self.assertNotIn(
                "climate.heater", json.dumps(config), form)

    def test_pieces_pass_through_and_no_builtin_tile(self):
        options = {
            "dashboard_heater_switch_entity": "switch.heater",
            "dashboard_heater_probe_entity": "sensor.probe",
            "dashboard_heater_target_entity": "number.target",
            "dashboard_heater_alarm_entity":
                "binary_sensor.alarm",
            "dashboard_gauges": "off",
            "dashboard_slide_countdown": "off",
            "dashboard_big_spectrum": "off",
        }
        config = self._config("card", options)
        card = view_cards(config["views"][0])[0]
        self.assertEqual(card["heater_switch_entity"],
                         "switch.heater")
        self.assertEqual(card["heater_probe_entity"],
                         "sensor.probe")
        self.assertEqual(card["heater_target_entity"],
                         "number.target")
        self.assertEqual(card["heater_alarm_entity"],
                         "binary_sensor.alarm")
        self.assertNotIn("heater_entity", card)
        # Built-in forms tile only the climate pick; pieces
        # have no single entity to tile.
        for form in ("seneye", "grouped", "compact"):
            config = self._config(form, options)
            tiles = [c for c in view_cards(config["views"][0])
                     if c.get("type") == "tile"
                     and c.get("entity") == "switch.heater"]
            self.assertEqual(tiles, [], form)


class HeaterCardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = _run_harness()

    def test_hidden_until_picked(self):
        self.assertNotIn("data-heater", self.out["unpicked"])
        self.assertNotIn("data-heater", self.out["statusKind"])

    def test_heating_probe_diff_target(self):
        html = self.out["heating"]
        self.assertIn("heater-row", html)
        self.assertIn("Heater", html)
        self.assertIn("Heating", html)
        self.assertIn("heater-temp-label\">Probe</span> 26.0 °C <span class=\"heater-temp-vs\">(+0.4 °C vs Seneye)</span>", html)
        self.assertIn("heater-temp-label\">Target</span> 24.0–26.0 °C", html)
        self.assertIn('data-more-info="climate.heater"', html)

    def test_states(self):
        self.assertIn("Idle", self.out["idle"])
        self.assertIn("Off", self.out["off"])
        self.assertIn("Paused", self.out["paused"])
        self.assertNotIn("Fan", self.out["paused"])

    def test_single_target_fahrenheit_converted(self):
        # 77 °F probe = 25.0 °C, 78.8 °F target = 26.0 °C.
        html = self.out["singleTarget"]
        self.assertIn("heater-temp-label\">Probe</span> 25.0 °C <span class=\"heater-temp-vs\">(-0.6 °C vs Seneye)</span>", html)
        self.assertIn("heater-temp-label\">Target</span> 26.0 °C", html)

    def test_unavailable_and_missing_degrade(self):
        self.assertIn("unavailable", self.out["unavailable"])
        self.assertNotIn("probe", self.out["unavailable"])
        self.assertIn("entity not found (climate.heater)",
                      self.out["missing"])
        self.assertIn("unsupported heater entity domain",
                      self.out["badDomain"])

    def test_alarm_warning_and_setting_not_alarm(self):
        self.assertIn("Heater alarm", self.out["alarm"])
        self.assertNotIn("Heater alarm",
                         self.out["alarmSettingOnly"])

    def test_compact_and_spanish(self):
        self.assertIn("Heating", self.out["compact"])
        self.assertIn("Calentador", self.out["spanish"])
        self.assertIn("Calentando", self.out["spanish"])

    def test_editor_picker_and_survival(self):
        self.assertIn('id="heater_entity"', self.out["editorHtml"])
        self.assertEqual(self.out["editorHeaterAfterChange"],
                         "climate.heater")

    def test_pieces_row_on_off_probe_target_alarm(self):
        html = self.out["piecesOn"]
        self.assertIn("heater-row", html)
        # A plain switch is On/Off, never Heating/Idle.
        self.assertIn(">On<", html)
        self.assertNotIn("Heating", html)
        self.assertNotIn("Idle", html)
        self.assertIn("heater-temp-label\">Probe</span> 26.0 °C <span class=\"heater-temp-vs\">(+0.4 °C vs Seneye)</span>", html)
        self.assertIn("heater-temp-label\">Target</span> 25.5 °C", html)
        self.assertNotIn("Heater alarm", html)
        self.assertIn('data-more-info="switch.heater"', html)
        html = self.out["piecesOffAlarm"]
        self.assertIn(">Off<", html)
        self.assertIn("⚠️", html)
        self.assertIn("Heater alarm", html)

    def test_pieces_partial_and_degrade(self):
        html = self.out["piecesProbeOnly"]
        self.assertIn("heater-temp-label\">Probe</span> 26.0 °C", html)
        self.assertIn('data-more-info="sensor.heater_probe"',
                      html)
        html = self.out["piecesUnavailable"]
        self.assertIn("unavailable", html)
        self.assertIn("switch.heater", html)
        self.assertIn("heater-temp-label\">Probe</span> 26.0 °C", html)
        self.assertIn("entity not found (switch.gone)",
                      self.out["piecesMissing"])
        self.assertIn("unsupported heater_switch_entity domain",
                      self.out["piecesBadDomain"])

    def test_climate_pick_wins_over_pieces(self):
        html = self.out["climateWins"]
        self.assertIn("Heating", html)
        self.assertIn('data-more-info="climate.heater"', html)
        self.assertNotIn("switch.heater", html)

    def test_pieces_spanish_and_editor(self):
        self.assertIn("Calentador", self.out["piecesSpanish"])
        self.assertIn("Encendido", self.out["piecesSpanish"])
        for key in ("heater_switch_entity",
                    "heater_probe_entity",
                    "heater_target_entity",
                    "heater_alarm_entity"):
            self.assertIn(f'id="{key}"', self.out["editorHtml"])
        self.assertEqual(
            self.out["editorPiecesAfterChange"], {
                "switch": "switch.heater",
                "probe": "sensor.heater_probe",
                "target": "number.heater_target",
                "alarm": "binary_sensor.heater_alarm",
            })

    def test_rendering_row_calls_no_service(self):
        # The harness throws on ANY service call while the
        # heater row renders, which proves rendering alone
        # never calls; controls call only on tap (v0.5.23
        # tests record those calls exactly).
        source = CARD_JS.read_text(encoding="utf-8")
        self.assertIn("data-heater-mode", source)


if __name__ == "__main__":
    unittest.main()
