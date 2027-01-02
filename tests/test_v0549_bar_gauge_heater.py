"""v0.5.50 (issue #2): dodger-blue below-limit gauge band,
optional linear bar gauge above graph, heater range pieces
(target-high) + single-ended climate target."""
import json, pathlib, unittest
ROOT = pathlib.Path(__file__).resolve().parent.parent
C = ROOT / "custom_components" / "seneye"
JS = (C / "frontend" / "seneye-card.js").read_text()
README = (ROOT / "README.md").read_text()

class V0549(unittest.TestCase):
    def test_below_limit_dodger_blue(self):
        self.assertIn('{ from: axisMin, to: min.value, cls: "low" }', JS)
        self.assertIn('{ from: 0, to: min.value, cls: "low" }', JS)
        self.assertIn(".dial-band.low { stroke: #1e90ff; }", JS)
        self.assertIn(".bar-gauge-seg.low { background: #1e90ff; }", JS)
    def test_bar_gauge_option(self):
        self.assertIn("show_bar_gauge", JS)
        self.assertIn("_barGaugeHtml(key)", JS)
        self.assertIn("${this._barGaugeHtml(key)}${body}", JS)
        self.assertIn('id="show_bar_gauge"', JS)
        self.assertIn("show_bar_gauge: false", JS)
        self.assertIn("Linear bar gauge", README)
    def test_heater_target_high_piece(self):
        self.assertIn("heater_target_high_entity", JS)
        for f in ["const.py","config_flow.py","dashboard.py","strings.json"]:
            self.assertIn("target_high", (C/f).read_text(), f)
        self.assertIn("validate_dashboard_heater_target_high_entity",
                      (C/"const.py").read_text())
    def test_single_ended_climate_target(self):
        self.assertIn("Single-ended range", JS)
        self.assertIn('"target_temp_low" : "target_temp_high"', JS)
    def test_version(self):
        m = json.loads((C/"manifest.json").read_text())
        self.assertEqual(m["version"], "0.5.59")
        self.assertIn('SENEYE_CARD_VERSION = "0.5.59"', JS)
        self.assertIn("not been tested on a real heater", README)
if __name__ == "__main__":
    unittest.main()
