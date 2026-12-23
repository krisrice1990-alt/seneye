import pathlib, unittest
JS = pathlib.Path("custom_components/seneye/frontend/seneye-card.js").read_text()
class Multigraph(unittest.TestCase):
    def test_never_collapses(self):
        self.assertIn('kind === "graph" && !this._historyKey', JS)
        self.assertIn("min-height: 180px", JS)
    def test_info_icon_and_range(self):
        self.assertIn('class="action info"', JS)
        self.assertIn('data-history-hours="24"', JS)
        self.assertIn('data-history-hours="168"', JS)
        self.assertNotIn('last_24h"))}</strong>', JS)
    def test_zone_colours(self):
        self.assertIn("zoneColour", JS)
        # Shading is vertical under the curve, never
        # horizontal zone bands across the graph.
        self.assertNotIn("zoneBands", JS)
        self.assertIn("shading is vertical, under", JS)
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
