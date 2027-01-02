"""v0.5.41 owner fixes (simulated).

Reporter (issue #2, 2026-12-27): "Ammonia is measured";
"Blurb for RGB exists in the info. No need at bottom of
graph"; "Extra i" (the RAW RGB graph card carried the info
button in both the title line and the RGB value line).
NH4/O2 stay calculated by Seneye.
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
CONST = (
    ROOT / "custom_components" / "seneye" / "const.py"
).read_text(encoding="utf-8")
MANIFEST = (
    ROOT / "custom_components" / "seneye" / "manifest.json"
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
  " spectrumCurveSvg, spectrumCaption };");
const out = {};
out.info = globalThis.__seneye.SENEYE_READING_INFO;
const rgb = { blue: 83, green: 100, red: 50 };
out.curve = globalThis.__seneye.spectrumCurveSvg(
  rgb, "RAW Spectrum", "measured just now", null,
  globalThis.__seneye.spectrumCaption(rgb));
const card = document.createElement("seneye-graph-card");
card.setConfig({ entities: {
  nh3: "sensor.tank_nh3",
} });
card._hass = { language: "en", states: {
  "sensor.tank_nh3": { state: "0.026",
    attributes: { unit_of_measurement: "ppm" } },
} };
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


class OwnerFixesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = _run()

    def test_ammonia_measured_nh4_o2_calculated(self):
        info = self.out["info"]
        self.assertEqual(info["nh3"]["kind"], "measured")
        self.assertEqual(info["nh4"]["kind"], "calculated")
        self.assertEqual(info["o2"]["kind"], "calculated")
        self.assertIn("Measured", self.out["nh3Modal"])
        self.assertNotIn(
            "Calculated by Seneye", self.out["nh3Modal"])
        self.assertIn(
            "| Ammonia (NH3) | ppm (same number in mg/L), "
            "measured,", README)

    def test_rgb_blurb_in_modal_not_under_graph(self):
        curve = self.out["curve"]
        self.assertNotIn("Seneye reports only B/G/R %", curve)
        self.assertNotIn(
            "not a measured wavelength spectrum", curve)
        # Age note under the graph stays.
        self.assertIn("measured just now", curve)
        # The blurb itself stays in the info modal.
        self.assertIn(
            "not a measured wavelength spectrum",
            self.out["rgbModal"])

    def test_no_extra_info_i_on_rgb_header(self):
        # The graph title line carries the one info button;
        # the RGB value line must not add a second.
        self.assertNotIn(
            'rgbNow + seneyeGraphInfoButton("rgb"', JS)
        self.assertIn(
            "seneyeGraphInfoButton(graphKey,", JS)

    def test_version(self):
        self.assertIn('SENEYE_CARD_VERSION = "0.5.53"', JS)
        self.assertIn('VERSION = "0.5.53"', CONST)
        self.assertIn('"version": "0.5.53"', MANIFEST)
        self.assertIn("Seneye cards v0.5.53", README)


if __name__ == "__main__":
    unittest.main()
