"""v0.5.47 owner fix (issue #2, simulated): rings much
better, larger trend indicator closer to the ring,
underneath it, clear of the unit/name."""

import json
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
COMPONENT = ROOT / "custom_components" / "seneye"
JS = (COMPONENT / "frontend" / "seneye-card.js").read_text(
    encoding="utf-8")
README = (ROOT / "README.md").read_text(encoding="utf-8")


def _rule(selector):
    match = re.search(re.escape(selector) + r" \{([^}]*)\}", JS)
    assert match, selector
    return match.group(1)


class RingTrendTests(unittest.TestCase):
    def test_trend_larger_centred_under_ring(self):
        ring = _rule(".dial-trend.ring")
        self.assertIn("left: 50%", ring)
        self.assertIn("bottom: 2px", ring)
        self.assertIn("transform: translateX(-50%)", ring)
        size = float(re.search(r"font-size: ([\d.]+)rem",
                               ring).group(1))
        # Larger than the old right-hand 1.35rem and the
        # gauge's 1.7rem horseshoe arrow.
        self.assertGreater(size, 1.7)
        self.assertNotIn(".dial-trend.ring { right:", JS)
        # Tablet tile sizes scale the arrow too.
        self.assertIn(".grid.small .dial-trend.ring", JS)
        self.assertIn(".grid.large .dial-trend.ring", JS)

    def test_reserved_strip_no_overlap_unit_name(self):
        # Every ring reserves the same strip under the
        # circle, trend or not, so rows stay aligned; the
        # centre text block stops above that strip.
        for selector, strip, centre in (
                (".tile.dial.rings", "34px", "28px"),
                (".grid.small .tile.dial.rings", "28px", "22px"),
                (".grid.large .tile.dial.rings", "38px", "32px")):
            self.assertIn(f"padding-bottom: {strip}",
                          _rule(selector))
            self.assertIn(
                f"bottom: {centre}",
                _rule(selector + " .dial-centre"))
        self.assertIn("box-sizing: border-box",
                      _rule(".tile.dial.rings"))
        # Unit and name still under the reading, in centre.
        dial = JS[JS.index("_dial([key, title, icon], look)"):]
        dial = dial[:dial.index("_slideClass")]
        self.assertLess(dial.index('class="tile-value"'),
                        dial.index('class="dial-unit"'))
        self.assertLess(dial.index('class="dial-unit"'),
                        dial.index('class="tile-title"'))
        self.assertIn('class="dial-trend ${gauge ? "gauge" : "ring"}"',
                      dial)

    def test_gauge_trend_unchanged(self):
        gauge = _rule(".dial-trend.gauge")
        self.assertIn("left: 50%", gauge)
        self.assertIn("bottom: 0", gauge)
        self.assertIn("font-size: 1.7rem", gauge)

    def test_version_and_readme(self):
        manifest = json.loads(
            (COMPONENT / "manifest.json").read_text())
        self.assertEqual(manifest["version"], "0.5.59")
        self.assertIn('VERSION = "0.5.59"',
                      (COMPONENT / "const.py").read_text())
        self.assertIn('SENEYE_CARD_VERSION = "0.5.59"', JS)
        self.assertIn("Seneye cards v0.5.59", README)
        self.assertIn("trend arrow ↗ ↘ ≈ centred underneath",
                      README)


if __name__ == "__main__":
    unittest.main()
