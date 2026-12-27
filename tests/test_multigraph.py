import pathlib, unittest
ROOT = pathlib.Path(__file__).resolve().parent.parent
JS = (ROOT / "custom_components" / "seneye" / "frontend"
      / "seneye-card.js").read_text()
class Multigraph(unittest.TestCase):
    def test_never_collapses(self):
        self.assertIn('kind === "graph" && this._historyKey !== graphKey', JS)
        self.assertIn("min-height: 180px", JS)
    def test_info_icon_and_range(self):
        self.assertIn('class="action history-shortcut"', JS)
        self.assertIn('>Hx</button>', JS)
        self.assertIn('data-history-hours="24"', JS)
        self.assertIn('data-history-hours="168"', JS)
        self.assertNotIn('last_24h"))}</strong>', JS)
    def test_gradient_shading(self):
        # Smooth vertical value gradient under the curve
        # (green low -> yellow -> orange/red high), never
        # flat per-segment in/out columns or zone bands.
        self.assertIn("seneye-history-gradient", JS)
        # Colour follows the limits: dodger blue below
        # min, red above max.
        self.assertIn("#1e90ff", JS)
        self.assertIn("above the limit red, below the limit dodger blue", JS)
        # RGB line joins short sparse gaps but breaks
        # across outages; spectrum points sit at
        # representative wavelengths.
        self.assertIn("breaks the line", JS)
        self.assertIn("blue 450 nm, green 530 nm, red 660 nm", JS)
        self.assertIn("smooth vertical gradient", JS)
        self.assertNotIn("zoneColour", JS)
        self.assertNotIn("zoneBands", JS)
    def test_raw_spectrum_and_rgb_graph(self):
        self.assertIn("RAW Spectrum (PAR)", JS)
        self.assertIn("RAW Spectrum (Lux)", JS)
        self.assertIn('class="graph-info-btn"', JS)
        self.assertIn("rgbHistorySvg", JS)
        self.assertIn('"RAW RGB"', JS)
        self.assertIn("_chipLabel", JS)
        self.assertIn('ph: "pH"', JS)
        self.assertIn('rgb: "RGB"', JS)
    def test_history_sends_end_time(self):
        # Home Assistant defaults end_time to one day after
        # the start; without it the 7d graph only fetched
        # the oldest day and showed no data.
        self.assertIn("&end_time=${end}", JS)
        self.assertIn("new Date(windowEnd).toISOString()", JS)
    def test_limit_line_text_at_left(self):
        self.assertIn('x="${left + 6}"', JS)
        self.assertNotIn(
            'x="${w - right}" y="${py(v) - 5}"', JS)
if __name__ == "__main__":
    unittest.main()
