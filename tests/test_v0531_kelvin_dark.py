"""v0.5.31 Kelvin in darkness (simulated, no HA).

Reporter: "Kelvin becomes unknown when the lights are
off. Maybe default it to 0".

Kelvin 0 is darkness and now shows 0 K instead of
unknown — reported 0, or Kelvin omitted while the other
readings arrive and every reported light reading
(PAR/Lux/Light) is 0. Poll failure / missing tank still
unavailable (coordinator availability, unchanged).
Judging: 0 is neutral, never below-min colour or banner
(light never banners). Graph draws 0 along the bottom
overnight; Min/Avg/Max stats describe lit readings only.
"""

import json
import pathlib
import shutil
import subprocess
import unittest

from _load import load

api = load("api")

ROOT = pathlib.Path(__file__).resolve().parent.parent
CARD_JS = (
    ROOT / "custom_components" / "seneye" / "frontend"
    / "seneye-card.js"
)
README = (ROOT / "README.md").read_text(encoding="utf-8")
SENSOR_PY = (
    ROOT / "custom_components" / "seneye" / "sensor.py"
).read_text(encoding="utf-8")


def _device(readings, type_code="3", **kw):
    return api.SeneyeDevice(
        device_id="1", description="Reef",
        type_code=type_code,
        readings={
            key: api.Reading(key, curr=value)
            for key, value in readings.items()
        },
        **kw,
    )


class KelvinDarkBackendTests(unittest.TestCase):
    def test_reported_zero_is_dark(self):
        device = _device(
            {"temperature": 27.7, "par": 0, "lux": 0,
             "kelvin": 0})
        self.assertTrue(device.kelvin_is_dark())
        self.assertTrue(device.reading_is_live("kelvin"))

    def test_missing_kelvin_all_light_zero_is_dark(self):
        device = _device(
            {"temperature": 27.7, "par": 0, "lux": 0})
        self.assertTrue(device.kelvin_is_dark())
        self.assertTrue(device.reading_is_live("kelvin"))

    def test_missing_kelvin_lit_is_not_dark(self):
        device = _device(
            {"temperature": 27.7, "par": 40, "lux": 0})
        self.assertFalse(device.kelvin_is_dark())
        self.assertFalse(device.reading_is_live("kelvin"))

    def test_no_readings_proves_nothing(self):
        self.assertFalse(_device({}).kelvin_is_dark())
        self.assertFalse(
            _device({"temperature": 27.7}).kelvin_is_dark())

    def test_lit_kelvin_not_dark(self):
        device = _device(
            {"par": 40, "lux": 2000, "kelvin": 7600})
        self.assertFalse(device.kelvin_is_dark())

    def test_sensor_no_longer_unknowns_zero(self):
        self.assertNotIn(
            'key == "kelvin" and value == 0', SENSOR_PY)
        self.assertIn("0 means darkness", SENSOR_PY)
        self.assertIn("kelvin_is_dark", SENSOR_PY)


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
  par: "sensor.tank_par", lux: "sensor.tank_lux",
  kelvin: "sensor.tank_kelvin",
  kelvin_safe_min: "sensor.tank_kelvin_safe_min",
  kelvin_safe_max: "sensor.tank_kelvin_safe_max",
  par_safe_min: "sensor.tank_par_safe_min",
  par_safe_max: "sensor.tank_par_safe_max",
};
function state(value, unit) {
  return { state: String(value),
    attributes: { unit_of_measurement: unit } };
}
const H = 3600000;
const now = Date.now();
const t0 = now - 24 * H;
function kelvinGraph(kelvinNow, points) {
  const card = document.createElement("seneye-graph-card");
  card.setConfig({ type: "custom:seneye-graph-card",
    model: "reef", reading: "kelvin", show_stats: true,
    entities });
  card.hass = { language: "en", entities: {}, devices: {},
    callService: () => {}, callApi: async () => [[]],
    states: {
      "sensor.tank_temperature": state(27.7, "°C"),
      "sensor.tank_par": state(0, "µmol/s·m²"),
      "sensor.tank_lux": state(0, "lx"),
      "sensor.tank_kelvin": state(kelvinNow, "K"),
      "sensor.tank_kelvin_safe_min": state(5000, "K"),
      "sensor.tank_kelvin_safe_max": state(7500, "K"),
      "sensor.tank_par_safe_min": state(30, "µmol/s·m²"),
      "sensor.tank_par_safe_max": state(50, "µmol/s·m²"),
    } };
  card._historyKey = "kelvin";
  card._historyHours = 24;
  card._history = { points, windowStart: t0, windowEnd: now };
  card._render();
  return card.shadowRoot.innerHTML;
}
// Lit day, dark night at 0, lit again: one line along
// the bottom overnight; stats over lit readings only.
const pts = [[t0, 7600], [t0 + 4 * H, 7400],
  [t0 + 5 * H, 0], [t0 + 15 * H, 0],
  [t0 + 16 * H, 7500], [now, 0]];
const out = {};
out.dark = kelvinGraph(0, pts);
out.below = kelvinGraph(4000, pts);
out.inRange = kelvinGraph(6500, pts);
console.log(JSON.stringify(out));
"""


class KelvinDarkCardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        node = shutil.which("node")
        if not node:
            raise unittest.SkipTest("node not available")
        result = subprocess.run(
            [node, "-e", HARNESS, str(CARD_JS)],
            capture_output=True, text=True, timeout=60,
        )
        if result.returncode != 0:
            raise AssertionError(result.stderr)
        cls.out = json.loads(result.stdout)
        cls.js = CARD_JS.read_text(encoding="utf-8")

    def test_dark_header_neutral_not_below(self):
        html = self.out["dark"]
        self.assertIn(
            '<span class="graph-now-value unknown">0', html)
        self.assertNotIn("graph-now-value below", html)
        self.assertNotIn("Outside your user limits", html)

    def test_nonzero_below_min_still_colours(self):
        self.assertIn(
            '<span class="graph-now-value below">4000',
            self.out["below"])
        self.assertIn(
            '<span class="graph-now-value good">6500',
            self.out["inRange"])

    def test_stats_lit_only_graph_draws_zero(self):
        html = self.out["dark"]
        # Min/Avg/Max over 7600/7400/7500, never the 0s.
        self.assertIn("Min 7400 K", html)
        self.assertIn("Max 7600 K", html)
        self.assertNotIn("Min 0", html)
        # One continuous line (0 is a real point).
        self.assertEqual(html.count('class="history-line"'), 1)

    def test_version_bumped(self):
        manifest = json.loads(
            (ROOT / "custom_components" / "seneye"
             / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["version"], "0.5.31")
        self.assertIn('SENEYE_CARD_VERSION = "0.5.31"', self.js)
        self.assertIn("Seneye cards v0.5.31", README)
        self.assertIn("Kelvin 0 means darkness", README)


if __name__ == "__main__":
    unittest.main()
