"""v0.5.23 heater controls (simulated, no HA).

Controls forward to the picked entities only: climate
Heat/Pause/Off + target steppers, or hand-mapped switch
On/Off + number target steppers. Off asks first (inline
confirm, no call until confirmed). The harness clicks the
real rendered buttons and records exact service calls.
"""

import json
import os
import pathlib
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
    this._html = ""; this._cacheHtml = null; this._cache = [];
    this.value = ""; this.disabled = false;
    const set = new Set();
    this.classList = {
      _set: set,
      add: (c) => set.add(c),
      remove: (c) => set.delete(c),
      contains: (c) => set.has(c),
      toggle: (c) => set.has(c) ? set.delete(c) : set.add(c),
    };
  }
  set innerHTML(html) { this._html = html; }
  get innerHTML() { return this._html; }
  _parsed() {
    if (this._cacheHtml === this._html) return this._cache;
    const els = [];
    const re = /<(button|input|select)\b([^>]*)>/g;
    let m;
    while ((m = re.exec(this._html)) !== null) {
      const el = new FakeEl(m[1]);
      const attrs = m[2];
      el._attrs = attrs;
      const classMatch = attrs.match(/class="([^"]*)"/);
      el._classes = classMatch
        ? classMatch[1].split(/\s+/).filter(Boolean) : [];
      for (const c of el._classes) el.classList.add(c);
      const idMatch = attrs.match(/id="([^"]*)"/);
      el.id = idMatch ? idMatch[1] : "";
      el.disabled = /(^|\s)disabled(\s|$)/.test(attrs);
      const dataRe = /data-([a-z0-9-]+)(?:="([^"]*)")?/g;
      let d;
      while ((d = dataRe.exec(attrs)) !== null) {
        const key = d[1].replace(/-([a-z0-9])/g,
          (_, c) => c.toUpperCase());
        el.dataset[key] = d[2] === undefined ? "" : d[2];
        el["data-" + d[1]] = el.dataset[key];
      }
      els.push(el);
    }
    this._cacheHtml = this._html;
    this._cache = els;
    return els;
  }
  _matches(el, selector) {
    selector = selector.trim();
    if (selector.startsWith(".")) {
      return el._classes.includes(selector.slice(1));
    }
    if (selector.startsWith("#")) {
      return el.id === selector.slice(1);
    }
    const attr = selector.match(
      /^\[([a-z0-9-]+)(?:="([^"]*)")?\]$/);
    if (attr) {
      if (!(attr[1] in el)) return false;
      return attr[2] === undefined ||
        el[attr[1]] === attr[2];
    }
    return el.tagName === selector;
  }
  querySelectorAll(selector) {
    const parts = selector.split(",");
    return this._parsed().filter((el) =>
      parts.some((part) => this._matches(el, part)));
  }
  querySelector(selector) {
    return this.querySelectorAll(selector)[0] || null;
  }
  addEventListener(name, fn) {
    (this.listeners[name] = this.listeners[name] || []).push(fn);
  }
  focus() {}
  setSelectionRange() {}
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
function baseStates() {
  return {
    "sensor.tank_temperature": { state: "25.6",
      attributes: { unit_of_measurement: "°C" } },
    "sensor.tank_ph": { state: "7.1", attributes: {} },
    "sensor.tank_nh3": { state: "0.01", attributes: {} },
    "sensor.tank_nh4": { state: "50", attributes: {} },
    "sensor.tank_o2": { state: "7", attributes: {} },
  };
}
function makeCard(config, states) {
  const calls = [];
  const card = document.createElement("seneye-card");
  card.setConfig({ type: "custom:seneye-card", entities,
    ...config });
  card.hass = { states, language: "en", entities: {},
    devices: {}, callService: (domain, service, data) => {
      calls.push({ domain, service, data });
      return Promise.resolve();
    } };
  return { card, calls };
}
function click(card, selector, datasetKey, datasetValue) {
  const els = card.shadowRoot.querySelectorAll(selector)
    .filter((el) => datasetKey === undefined ||
      el.dataset[datasetKey] === datasetValue);
  if (!els.length) return false;
  for (const fn of els[0].listeners.click || []) fn();
  return true;
}
const picked = { heater_entity: "climate.heater" };
function climate(state, attrs) {
  const states = baseStates();
  states["climate.heater"] = { state, attributes: attrs };
  return states;
}
const rangeAttrs = { hvac_action: "heating",
  hvac_modes: ["heat", "fan_only", "off"],
  current_temperature: 26.0, target_temp_low: 24.0,
  target_temp_high: 26.0, min_temp: 10, max_temp: 35,
  temperature_unit: "°C" };

const out = {};
// Mode controls + highlight + pause.
{
  const { card, calls } = makeCard(picked,
    climate("heat", rangeAttrs));
  out.modeHtml = card.shadowRoot.innerHTML;
  out.clickedPause = click(card, "[data-heater-mode]",
    "heaterMode", "fan_only");
  out.pauseCalls = calls;
}
{
  const { card, calls } = makeCard(picked,
    climate("fan_only", rangeAttrs));
  click(card, "[data-heater-mode]", "heaterMode", "heat");
  out.heatCalls = calls;
}
// Pause unsupported: not offered.
{
  const { card } = makeCard(picked, climate("heat",
    { ...rangeAttrs, hvac_modes: ["heat", "off"] }));
  out.noPauseHtml = card.shadowRoot.innerHTML;
}
// Off confirm flow: no call until confirm; cancel = no call.
{
  const { card, calls } = makeCard(picked,
    climate("heat", rangeAttrs));
  click(card, "[data-heater-mode]", "heaterMode", "off");
  out.offBeforeConfirmCalls = [...calls];
  out.confirmHtml = card.shadowRoot.innerHTML;
  click(card, "[data-heater-cancel-off]");
  out.offAfterCancelCalls = [...calls];
  out.afterCancelHtml = card.shadowRoot.innerHTML;
  click(card, "[data-heater-mode]", "heaterMode", "off");
  click(card, "[data-heater-confirm-off]");
  out.offAfterConfirmCalls = calls;
}
// Range steppers: width preserved, clamp at max/min.
{
  const { card, calls } = makeCard(picked,
    climate("heat", rangeAttrs));
  click(card, "[data-heater-target-step]",
    "heaterTargetStep", "1");
  out.rangeStepUpCalls = calls;
}
{
  const { card, calls } = makeCard(picked, climate("heat",
    { ...rangeAttrs, target_temp_low: 33.0,
      target_temp_high: 35.0 }));
  click(card, "[data-heater-target-step]",
    "heaterTargetStep", "1");
  out.rangeAtMaxCalls = calls;
}
{
  const { card, calls } = makeCard(picked, climate("heat",
    { ...rangeAttrs, target_temp_low: 10.2,
      target_temp_high: 12.2 }));
  click(card, "[data-heater-target-step]",
    "heaterTargetStep", "-1");
  out.rangeClampMinCalls = calls;
}
// Single target + 0.1 step + clamp.
{
  const attrs = { hvac_modes: ["heat", "off"],
    current_temperature: 25.0, temperature: 25.0,
    target_temp_step: 0.1, min_temp: 10, max_temp: 25.05,
    temperature_unit: "°C" };
  const { card, calls } = makeCard(picked,
    climate("heat", attrs));
  click(card, "[data-heater-target-step]",
    "heaterTargetStep", "1");
  out.singleStepCalls = calls;
}
// Unavailable: no controls, no calls possible.
{
  const { card, calls } = makeCard(picked,
    climate("unavailable", rangeAttrs));
  out.unavailableHtml = card.shadowRoot.innerHTML;
  out.unavailableClicked = click(card, "[data-heater-mode]",
    "heaterMode", "heat");
  out.unavailableCalls = calls;
}
// Pieces: switch on, off confirm, number target stepper.
const pieces = {
  heater_switch_entity: "switch.heater",
  heater_probe_entity: "sensor.heater_probe",
  heater_target_entity: "number.heater_target",
  heater_alarm_entity: "binary_sensor.heater_alarm",
};
function pieceStates(switchState, targetState, targetAttrs) {
  const states = baseStates();
  states["switch.heater"] = { state: switchState,
    attributes: {} };
  states["sensor.heater_probe"] = { state: "26.0",
    attributes: { unit_of_measurement: "°C" } };
  states["number.heater_target"] = { state: targetState,
    attributes: targetAttrs || { unit_of_measurement: "°C",
      min: 10, max: 26, step: 0.5 } };
  states["binary_sensor.heater_alarm"] = { state: "off",
    attributes: {} };
  return states;
}
{
  const { card, calls } = makeCard(pieces,
    pieceStates("off", "25.5"));
  out.piecesHtml = card.shadowRoot.innerHTML;
  click(card, "[data-heater-switch]", "heaterSwitch", "on");
  out.pieceSwitchOnCalls = calls;
}
{
  const { card, calls } = makeCard(pieces,
    pieceStates("on", "25.5"));
  click(card, "[data-heater-switch]", "heaterSwitch", "off");
  out.pieceOffBeforeConfirmCalls = [...calls];
  out.pieceConfirmHtml = card.shadowRoot.innerHTML;
  click(card, "[data-heater-confirm-off]");
  out.pieceOffAfterConfirmCalls = calls;
}
{
  const { card, calls } = makeCard(pieces,
    pieceStates("on", "26.0"));
  click(card, "[data-heater-piece-target-step]",
    "heaterPieceTargetStep", "1");
  out.pieceTargetAtMaxCalls = [...calls];
  click(card, "[data-heater-piece-target-step]",
    "heaterPieceTargetStep", "-1");
  out.pieceTargetStepCalls = calls;
}
// Sensor target: display only, no steppers.
{
  const config = { ...pieces,
    heater_target_entity: "sensor.heater_target" };
  const states = pieceStates("on", "25.5");
  states["sensor.heater_target"] = { state: "25.5",
    attributes: { unit_of_measurement: "°C" } };
  const { card, calls } = makeCard(config, states);
  out.sensorTargetHtml = card.shadowRoot.innerHTML;
  out.sensorTargetClicked = click(card,
    "[data-heater-piece-target-step]",
    "heaterPieceTargetStep", "1");
  out.sensorTargetCalls = calls;
}
// Climate precedence: pieces controls not rendered.
{
  const states = pieceStates("off", "25.5");
  states["climate.heater"] = { state: "heat",
    attributes: rangeAttrs };
  const { card, calls } = makeCard(
    { ...picked, ...pieces }, states);
  out.climateWinsHtml = card.shadowRoot.innerHTML;
  click(card, "[data-heater-mode]", "heaterMode", "fan_only");
  out.climateWinsCalls = calls;
}
// Spanish confirm labels.
{
  const { card } = makeCard({ ...picked, language: "es" },
    climate("heat", rangeAttrs));
  click(card, "[data-heater-mode]", "heaterMode", "off");
  out.spanishConfirmHtml = card.shadowRoot.innerHTML;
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


class HeaterControlTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = _run_harness()

    def test_mode_buttons_highlight_and_pause(self):
        html = self.out["modeHtml"]
        self.assertIn('data-heater-mode="heat"', html)
        self.assertIn('data-heater-mode="fan_only"', html)
        self.assertIn('data-heater-mode="off"', html)
        self.assertIn(">Heat<", html)
        self.assertIn(">Pause<", html)
        # Current mode (heat) highlighted.
        self.assertIn(
            'heater-control active" data-heater-mode="heat"',
            html)
        self.assertTrue(self.out["clickedPause"])
        self.assertEqual(self.out["pauseCalls"], [{
            "domain": "climate", "service": "set_hvac_mode",
            "data": {"entity_id": "climate.heater",
                     "hvac_mode": "fan_only"},
        }])
        self.assertEqual(self.out["heatCalls"], [{
            "domain": "climate", "service": "set_hvac_mode",
            "data": {"entity_id": "climate.heater",
                     "hvac_mode": "heat"},
        }])

    def test_pause_unsupported_not_offered(self):
        html = self.out["noPauseHtml"]
        self.assertNotIn('data-heater-mode="fan_only"', html)
        self.assertIn('data-heater-mode="heat"', html)
        self.assertIn('data-heater-mode="off"', html)

    def test_off_confirm_flow(self):
        self.assertEqual(self.out["offBeforeConfirmCalls"], [])
        self.assertIn("Turn heater off?",
                      self.out["confirmHtml"])
        self.assertIn("data-heater-confirm-off",
                      self.out["confirmHtml"])
        self.assertEqual(self.out["offAfterCancelCalls"], [])
        self.assertNotIn("Turn heater off?",
                         self.out["afterCancelHtml"])
        self.assertEqual(self.out["offAfterConfirmCalls"], [{
            "domain": "climate", "service": "set_hvac_mode",
            "data": {"entity_id": "climate.heater",
                     "hvac_mode": "off"},
        }])

    def test_range_steppers_preserve_width_and_clamp(self):
        self.assertEqual(self.out["rangeStepUpCalls"], [{
            "domain": "climate", "service": "set_temperature",
            "data": {"entity_id": "climate.heater",
                     "target_temp_low": 24.5,
                     "target_temp_high": 26.5},
        }])
        # Already at max: no call.
        self.assertEqual(self.out["rangeAtMaxCalls"], [])
        # Step down past min: whole range stops at min,
        # width (2.0) preserved.
        self.assertEqual(self.out["rangeClampMinCalls"], [{
            "domain": "climate", "service": "set_temperature",
            "data": {"entity_id": "climate.heater",
                     "target_temp_low": 10,
                     "target_temp_high": 12},
        }])

    def test_single_target_step_and_clamp(self):
        self.assertEqual(self.out["singleStepCalls"], [{
            "domain": "climate", "service": "set_temperature",
            "data": {"entity_id": "climate.heater",
                     "temperature": 25.05},
        }])

    def test_unavailable_no_controls_no_calls(self):
        self.assertNotIn("data-heater-mode",
                         self.out["unavailableHtml"])
        self.assertNotIn("data-heater-target-step",
                         self.out["unavailableHtml"])
        self.assertFalse(self.out["unavailableClicked"])
        self.assertEqual(self.out["unavailableCalls"], [])

    def test_pieces_switch_and_off_confirm(self):
        self.assertIn('data-heater-switch="on"',
                      self.out["piecesHtml"])
        self.assertEqual(self.out["pieceSwitchOnCalls"], [{
            "domain": "switch", "service": "turn_on",
            "data": {"entity_id": "switch.heater"},
        }])
        self.assertEqual(
            self.out["pieceOffBeforeConfirmCalls"], [])
        self.assertIn("Turn heater off?",
                      self.out["pieceConfirmHtml"])
        self.assertEqual(
            self.out["pieceOffAfterConfirmCalls"], [{
                "domain": "switch", "service": "turn_off",
                "data": {"entity_id": "switch.heater"},
            }])

    def test_pieces_target_stepper_clamp(self):
        self.assertEqual(
            self.out["pieceTargetAtMaxCalls"], [])
        self.assertEqual(self.out["pieceTargetStepCalls"], [{
            "domain": "number", "service": "set_value",
            "data": {"entity_id": "number.heater_target",
                     "value": 25.5},
        }])

    def test_sensor_target_display_only(self):
        self.assertNotIn("data-heater-piece-target-step",
                         self.out["sensorTargetHtml"])
        self.assertFalse(self.out["sensorTargetClicked"])
        self.assertEqual(self.out["sensorTargetCalls"], [])

    def test_climate_precedence_controls(self):
        html = self.out["climateWinsHtml"]
        self.assertIn('data-heater-mode="fan_only"', html)
        self.assertNotIn("data-heater-switch", html)
        self.assertEqual(self.out["climateWinsCalls"], [{
            "domain": "climate", "service": "set_hvac_mode",
            "data": {"entity_id": "climate.heater",
                     "hvac_mode": "fan_only"},
        }])

    def test_spanish_confirm(self):
        html = self.out["spanishConfirmHtml"]
        self.assertIn("¿Apagar el calentador?", html)
        self.assertIn(">Confirmar<", html)
        self.assertIn(">Cancelar<", html)


if __name__ == "__main__":
    unittest.main()
