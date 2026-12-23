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
if __name__ == "__main__":
    unittest.main()
