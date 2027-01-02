"""v0.5.45 owner gauge fixes: no icon, trend right,
unit+name under reading, all coloured bands."""

import json
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
COMPONENT = ROOT / "custom_components" / "seneye"
JS = (COMPONENT / "frontend" / "seneye-card.js").read_text(
    encoding="utf-8")
README = (ROOT / "README.md").read_text(encoding="utf-8")


class GaugeTests(unittest.TestCase):
    def test_no_icon_unit_name_under_reading(self):
        dial = JS[JS.index("_dial([key, title, icon], look)"):]
        dial = dial[:dial.index("_slideClass")]
        self.assertIn('class="dial-unit"', dial)
        # No icon on gauges or rings (v0.5.50 rings same).
        self.assertIn(
            '<span class="tile-title">${esc(this._title(key))}</span>',
            dial)
        self.assertNotIn("${icon} ${esc(this._title(key))}", dial)
        # Unit before name, both after the value.
        self.assertLess(dial.index('class="tile-value"'),
                        dial.index('class="dial-unit"'))
        self.assertLess(dial.index('class="dial-unit"'),
                        dial.index('class="tile-title">${esc'))

    def test_trend_right(self):
        # Ring trend right; gauge trend larger, bottom of
        # the horseshoe (v0.5.50).
        self.assertIn('class="dial-trend ${gauge ? "gauge" : "ring"}"',
                      JS)
        self.assertIn(".dial-trend.ring { left: 50%; bottom: 2px;", JS)
        self.assertIn(".dial-trend.gauge { left: 50%; bottom: 0;",
                      JS)

    def test_all_coloured_bands(self):
        for cls in ("good", "warn", "bad"):
            self.assertIn(f".dial-band.{cls}", JS)
        self.assertIn("_gaugeBands(key)", JS)
        self.assertIn('class="dial-band ${seg.cls}"', JS)
        self.assertIn('class="dial-needle"', JS)
        # Bands only from confirmed bounds.
        bands = JS[JS.index("_gaugeBands(key)"):]
        bands = bands[:bands.index("_gaugeFraction")]
        self.assertIn("b.confirmed", bands)

    def test_version_and_readme(self):
        manifest = json.loads(
            (COMPONENT / "manifest.json").read_text())
        self.assertEqual(manifest["version"], "0.5.55")
        self.assertIn("all coloured bands showing", README)
        self.assertIn("trend arrow ↗ ↘ ≈ centred underneath", README)
        self.assertIn("bottom of the horseshoe", README)


if __name__ == "__main__":
    unittest.main()
