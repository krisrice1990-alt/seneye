"""v0.5.38 graph info modal + historic hover (simulated).

Reporter (issue #2, 2026-12-25): the little info button on
the RAW RGB graph on ALL graphs, opening in a modal for
tablets instead of mouseover; every graph says whether the
reading is calculated or measured; recommended ranges for
Tropical, Pond and Marine; historic hover points with the
graph header reading changing to that point in time.
Ranges mirror RANGE_PRESET_VALUES (Marine = Reef preset,
Tropical = Freshwater preset; no Pond preset exists, so
Pond says no recommended range set — nothing invented).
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
CONST = (
    ROOT / "custom_components" / "seneye" / "const.py"
).read_text(encoding="utf-8")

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
  ";globalThis.__seneye = { SENEYE_READING_INFO," +
  " seneyeGraphInfoButton, seneyeNearestPoint," +
  " historySvg, rgbHistorySvg };");
const SENEYE_READING_INFO =
  globalThis.__seneye.SENEYE_READING_INFO;
const graphInfoButton =
  globalThis.__seneye.seneyeGraphInfoButton;
const nearestPoint =
  globalThis.__seneye.seneyeNearestPoint;
const histSvg = globalThis.__seneye.historySvg;
const rgbSvgFn = globalThis.__seneye.rgbHistorySvg;

const out = {};
out.info = SENEYE_READING_INFO;
out.button = graphInfoButton("temperature", "Graph info");
const H = 3600000, now = Date.now(), t0 = now - 24 * H;
out.nearest = nearestPoint(
  [[t0, 27.0], [t0 + 6 * H, null], [t0 + 12 * H, 28.0]],
  t0 + 11 * H);
out.svg = histSvg(
  [[t0, 27.6], [t0 + 12 * H, 28.0], [now, 27.8]],
  27.4, 28.5, "#000", true, t0, now);
out.rgbSvg = rgbSvgFn({
  red: [[t0, 61], [now, 61]],
  green: [[t0, 100], [now, 100]],
  blue: [[t0, 80], [now, 80]],
}, t0, now);
// Modal html from a real card instance, fake hass.
const card = document.createElement("seneye-graph-card");
card.setConfig({ entities: {
  temperature: "sensor.tank_temperature",
  nh3: "sensor.tank_nh3",
} });
card._hass = { language: "en", states: {
  "sensor.tank_temperature": { state: "27.7",
    attributes: { unit_of_measurement: "°C" } },
  "sensor.tank_nh3": { state: "0.026",
    attributes: { unit_of_measurement: "ppm" } },
} };
card._graphInfoKey = "temperature";
out.tempModal = card._graphInfoModal();
card._graphInfoKey = "nh3";
out.nh3Modal = card._graphInfoModal();
card._graphInfoKey = "rgb";
out.rgbModal = card._graphInfoModal();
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


class GraphInfoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = _run()

    def test_measured_calculated_honest(self):
        info = self.out["info"]
        for key in ("temperature", "ph", "light"):
            self.assertEqual(info[key]["kind"], "measured", key)
        for key in ("nh3", "nh4", "o2"):
            self.assertEqual(info[key]["kind"], "calculated", key)
        for key in ("lux", "par", "kelvin", "rgb", "raw"):
            self.assertEqual(info[key]["kind"], "reported", key)

    def test_ranges_mirror_const_presets(self):
        info = self.out["info"]
        # Marine = Reef preset, Tropical = Freshwater preset,
        # exact RANGE_PRESET_VALUES numbers.
        self.assertEqual(info["temperature"]["marine"], [24, 27])
        self.assertEqual(info["temperature"]["tropical"], [23, 26])
        self.assertEqual(info["ph"]["marine"], [7.8, 8.5])
        self.assertEqual(info["nh3"]["marine"], [None, 0.02])
        self.assertEqual(info["o2"]["tropical"], [6, None])
        self.assertIn('"temperature_safe_min": 24.0', CONST)
        self.assertIn('"ph_safe_max": 7.5', CONST)

    def test_modal_content(self):
        temp = self.out["tempModal"]
        self.assertIn('role="dialog"', temp)
        self.assertIn("Measured", temp)
        self.assertIn("27.7 °C", temp)
        self.assertIn("Tropical", temp)
        self.assertIn("23–26 °C", temp)
        self.assertIn("Marine", temp)
        self.assertIn("24–27 °C", temp)
        # No Pond preset exists: said plainly, not invented.
        self.assertIn("Pond", temp)
        self.assertIn("No recommended range set", temp)
        self.assertIn("data-graph-info-close", temp)
        nh3 = self.out["nh3Modal"]
        self.assertIn("Calculated by Seneye", nh3)
        self.assertIn("≤ 0.02 ppm", nh3)
        rgb = self.out["rgbModal"]
        self.assertIn("Reported by Seneye", rgb)
        self.assertIn("not a measured wavelength spectrum", rgb)

    def test_button_is_tap_not_mouseover(self):
        self.assertIn("<button", self.out["button"])
        self.assertIn('data-graph-info="temperature"',
                      self.out["button"])
        self.assertNotIn("title=", self.out["button"])
        # Every graph surface carries the button.
        for marker in ('seneyeGraphInfoButton(key,',
                       'seneyeGraphInfoButton(graphKey,',
                       'seneyeGraphInfoButton("rgb",',
                       'seneyeGraphInfoButton("raw",'):
            self.assertIn(marker, JS)
        self.assertIn("data-graph-info-backdrop", JS)
        self.assertIn('"Escape"', JS)

    def test_historic_hover(self):
        self.assertEqual(self.out["nearest"][1], 28.0)
        for svg in (self.out["svg"], self.out["rgbSvg"]):
            self.assertIn('data-history-svg=', svg)
            self.assertIn('class="history-hover"', svg)
            self.assertIn("history-hover-dot", svg)
            self.assertIn("history-hover-text", svg)
        for marker in ('"pointermove"', '"pointerdown"',
                       '"pointerleave"', '"pointercancel"',
                       "seneyeNearestPoint(",
                       ".graph-now-value",
                       "[data-history-value]"):
            self.assertIn(marker, JS)

    def test_version(self):
        self.assertIn('SENEYE_CARD_VERSION = "0.5.38"', JS)
        self.assertIn('VERSION = "0.5.38"', CONST)


if __name__ == "__main__":
    unittest.main()
