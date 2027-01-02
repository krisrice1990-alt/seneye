"""v0.5.55 (issue #2, 2027-01-01 23:20): heater saying ON
when actually OFF, and Probe/Target/Alarm capitalised white.

Root cause: the reporter's hand-mapped switch is a smart
plug powering the controller, so it stays on while the
heating element is off (probe at the top of target). The
row took its state word, orange border and lit On button
from that switch; the picked actively-heating entity only
added "Heating" when on. Now a known actively-heating
entity drives the effective state (Heating / Off), switch
off still wins, and a missing/unavailable heating entity
falls back to the switch state.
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
// Reporter setup: smart-plug switch, probe, target low/high,
// alarm setpoints, actively-heating binary sensor.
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
  const s = {
    "sensor.tank_temperature": { state: "27.9",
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
  };
  if (heatingState !== null) {
    s["binary_sensor.heating"] = { state: heatingState,
      attributes: {} };
  }
  return s;
}
const out = {};
// The 23:20 screenshot: plug on, element off.
out.plugOnNotHeating = render(pieces, states("on", "off"));
out.heating = render(pieces, states("on", "on"));
out.switchOffStaleHeating = render(pieces, states("off", "on"));
out.heatingUnavailable = render(pieces,
  states("on", "unavailable"));
out.heatingMissing = render(pieces, states("on", null));
// No heating entity picked at all: switch state as before.
const noHeating = { ...pieces };
delete noHeating.heater_heating_entity;
out.noHeatingPick = render(noHeating, states("on", "off"));
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which("node"), "node required")
class HeaterOnOffTests(unittest.TestCase):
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
        self.assertIn('"version": "0.5.56"',
                      (ROOT / "custom_components/seneye"
                       / "manifest.json").read_text())

    def test_plug_on_not_heating_says_off(self):
        html = self.out["plugOnNotHeating"]
        self.assertIn('data-heater-state="off"', html)
        self.assertIn(
            '<span class="heater-state">Off</span>', html)
        self.assertNotIn(
            '<span class="heater-state">On</span>', html)
        self.assertIn('data-heater-heating="off"', html)
        # Buttons match the switch (v0.5.55 reporter):
        # plug on, so On lit even though not heating.
        self.assertIn(
            'heater-control active"\n          '
            'data-heater-switch="on"', html)
        self.assertNotIn(
            'heater-control active"\n          '
            'data-heater-switch="off"', html)

    def test_heating_says_heating_on_lit(self):
        html = self.out["heating"]
        self.assertIn('data-heater-state="heating"', html)
        self.assertIn(
            '<span class="heater-state">Heating</span>', html)
        self.assertIn(
            'heater-control active"\n          '
            'data-heater-switch="on"', html)

    def test_switch_off_wins_over_stale_heating(self):
        html = self.out["switchOffStaleHeating"]
        self.assertIn('data-heater-state="off"', html)
        self.assertIn(
            '<span class="heater-state">Off</span>', html)

    def test_unknown_heating_falls_back_to_switch(self):
        for key in ("heatingUnavailable", "heatingMissing",
                    "noHeatingPick"):
            html = self.out[key]
            self.assertIn('data-heater-state="on"', html, key)
            self.assertIn(
                '<span class="heater-state">On</span>',
                html, key)

    def test_labels_capitalised_white(self):
        html = self.out["plugOnNotHeating"]
        for label, value in (("Probe", "28.0"),
                             ("Target", "27.4–28.0"),
                             ("Alarm", "27.0–30.0")):
            self.assertIn(
                f'heater-temp-label">{label}</span> {value}',
                html)
        self.assertNotIn(">probe ", html)
        self.assertNotIn(">target ", html)
        self.assertNotIn(">alarm ", html)
        # White on dark, readable dark on light.
        self.assertIn(".card.dark .heater-temp-label "
                      "{ color: #fff; }", JS)
        self.assertIn(".card.light .heater-temp-label "
                      "{ color: #16202e; }", JS)
        # Values keep their zone colours.
        self.assertIn("heater-temp-target", html)
        self.assertIn("heater-temp-alarm", html)


if __name__ == "__main__":
    unittest.main()
