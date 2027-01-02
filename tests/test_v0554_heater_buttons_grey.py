"""v0.5.55 (issue #2, 2027-01-01 23:43): "(0.0 °C vs
Seneye) still needs to be in grey text. Heater and border
now inline with my heating state. Buttons now do not match
the state of my switch."

v0.5.52 made the state word, border and lit On/Off button
all follow the actively-heating entity. The word/border
are right now; the buttons control the switch (his smart
plug, which stays on), so their highlight must match the
switch. The probe-vs-Seneye difference is grey text in
both the pieces row and the climate row.
"""

import json
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
JS = (ROOT / "custom_components/seneye/frontend"
      / "seneye-card.js").read_text()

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
function render(config, states) {
  const card = document.createElement("seneye-card");
  card.setConfig({ type: "custom:seneye-card", entities,
    ...config });
  card.hass = { states, language: "en", entities: {},
    devices: {}, callService: () => {
      throw new Error("heater row must not call services");
    } };
  return card.shadowRoot.innerHTML;
}
const pieces = {
  heater_switch_entity: "switch.plug",
  heater_probe_entity: "sensor.probe",
  heater_target_entity: "number.target_low",
  heater_target_high_entity: "number.target_high",
  heater_alarm_low_entity: "number.alarm_low",
  heater_alarm_high_entity: "number.alarm_high",
  heater_heating_entity: "binary_sensor.heating",
};
function states(switchState, heatingState) {
  return {
    "sensor.tank_temperature": { state: "28.0",
      attributes: { unit_of_measurement: "°C" } },
    "switch.plug": { state: switchState, attributes: {} },
    "sensor.probe": { state: "28.0",
      attributes: { unit_of_measurement: "°C" } },
    "number.target_low": { state: "27.4",
      attributes: { unit_of_measurement: "°C" } },
    "number.target_high": { state: "28.0",
      attributes: { unit_of_measurement: "°C" } },
    "number.alarm_low": { state: "27.0",
      attributes: { unit_of_measurement: "°C" } },
    "number.alarm_high": { state: "30.0",
      attributes: { unit_of_measurement: "°C" } },
    "binary_sensor.heating": { state: heatingState,
      attributes: {} },
  };
}
const out = {};
// 23:43: plug on, element off -- word Off, On button lit.
out.plugOnNotHeating = render(pieces, states("on", "off"));
out.heating = render(pieces, states("on", "on"));
out.switchOff = render(pieces, states("off", "off"));
// Climate row carries the same grey difference.
out.climate = render(
  { heater_entity: "climate.heater" },
  { "sensor.tank_temperature": { state: "28.0",
      attributes: { unit_of_measurement: "°C" } },
    "climate.heater": { state: "heat",
      attributes: { hvac_action: "idle",
        hvac_modes: ["heat", "off"],
        current_temperature: 28.0,
        target_temp_low: 27.4, target_temp_high: 28.0,
        temperature_unit: "°C" } } });
console.log(JSON.stringify(out));
"""

ON_LIT = ('heater-control active"\n          '
          'data-heater-switch="on"')
OFF_LIT = ('heater-control active"\n          '
           'data-heater-switch="off"')
GREY = ('<span class="heater-temp-vs">'
        '(0.0 °C vs Seneye)</span>')


@unittest.skipUnless(shutil.which("node"), "node required")
class HeaterButtonsGreyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        proc = subprocess.run(
            ["node", "-e", HARNESS,
             str(ROOT / "custom_components/seneye/frontend"
                 / "seneye-card.js")],
            capture_output=True, text=True, timeout=60)
        if proc.returncode != 0:
            raise AssertionError(proc.stderr)
        cls.out = json.loads(proc.stdout)

    def test_version(self):
        self.assertIn('"version": "0.5.57"',
                      (ROOT / "custom_components/seneye"
                       / "manifest.json").read_text())

    def test_buttons_match_switch_word_matches_heating(self):
        html = self.out["plugOnNotHeating"]
        # Word/border follow heating: Off, no heating.
        self.assertIn('data-heater-state="off"', html)
        self.assertIn(
            '<span class="heater-state">Off</span>', html)
        # Buttons follow the switch: plug on, On lit.
        self.assertIn(ON_LIT, html)
        self.assertNotIn(OFF_LIT, html)

    def test_heating_and_switch_off_buttons(self):
        html = self.out["heating"]
        self.assertIn('data-heater-state="heating"', html)
        self.assertIn(ON_LIT, html)
        self.assertNotIn(OFF_LIT, html)
        html = self.out["switchOff"]
        self.assertIn('data-heater-state="off"', html)
        self.assertIn(OFF_LIT, html)
        self.assertNotIn(ON_LIT, html)

    def test_vs_seneye_grey_both_rows(self):
        self.assertIn(GREY, self.out["plugOnNotHeating"])
        self.assertIn(GREY, self.out["climate"])
        # Probe value itself keeps its label/zone colour.
        self.assertIn('heater-temp-label">Probe</span> '
                      '28.0 °C ' + GREY,
                      self.out["plugOnNotHeating"])
        # Grey via the secondary text colour.
        self.assertIn(".heater-temp-vs {", JS)
        self.assertIn(
            "color: var(--secondary-text-color, #9e9e9e);",
            JS)


if __name__ == "__main__":
    unittest.main()
