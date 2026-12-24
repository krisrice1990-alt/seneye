"""v0.5.28 dashboard columns/card sizing (simulated, no HA).

Reporter screenshot: generated dashboard squeezed into
seven narrow columns, titles wrapping, controls stacking,
tiny charts. Root cause: an HA grid section spanning N
view columns has an inner grid 12*N units wide. The old
code spanned 4 (48 units) with 6-unit graph cards, so HA
packed eight across, and the 12-unit top card took a
quarter width. Sizes are now span-scaled and Auto caps
at three graph cards across.
"""

import json
import pathlib
import unittest

import test_v0526_dashboard_layout as layout

_build = layout._build
_device = layout._device
_cards = layout._cards
_panel = layout._panel
dashboard_mod = layout.dashboard_mod

ROOT = pathlib.Path(__file__).resolve().parent.parent
COMPONENT = ROOT / "custom_components" / "seneye"


class ColumnSizingTests(unittest.TestCase):
    def test_exactly_across_graphs_per_pick(self):
        for pick, across in (
            ("auto", 3), ("2", 2), ("3", 3), ("4", 4),
        ):
            view = _build(
                [_device()], dashboard_columns=pick
            )["views"][0]
            self.assertEqual(view["max_columns"], across)
            section = view["sections"][0]
            self.assertEqual(
                section["column_span"], across
            )
            inner = 12 * section["column_span"]
            panel = _panel(view)
            self.assertTrue(panel, pick)
            for card in panel:
                cols = card["grid_options"]["columns"]
                # Exactly `across` graphs fill one row of
                # the inner grid — never 7-8 squeezed.
                self.assertEqual(inner // cols, across)
                self.assertEqual(inner % cols, 0)
                self.assertGreaterEqual(
                    card["grid_options"]["min_columns"], 6
                )

    def test_top_card_full_width_not_quarter(self):
        for pick in ("auto", "2", "3", "4"):
            view = _build(
                [_device()], dashboard_columns=pick
            )["views"][0]
            self.assertEqual(
                _cards(view)[0]["grid_options"],
                {"columns": "full"},
                pick,
            )

    def test_auto_caps_at_three_stored_pick_honoured(self):
        self.assertEqual(
            dashboard_mod._dashboard_layout(
                dashboard_mod.DashboardSettings()
            ),
            (3, 3),
        )
        settings = (
            dashboard_mod.DashboardSettings.from_options(
                {"dashboard_columns": "4"}
            )
        )
        self.assertEqual(settings.dashboard_columns, "4")
        self.assertEqual(
            dashboard_mod._dashboard_layout(settings),
            (4, 4),
        )
        label = dashboard_mod.DASHBOARD_COLUMNS_LABELS[
            "auto"
        ]
        self.assertIn("up to 3", label)

    def test_help_text_exact_steps(self):
        for name in ("strings.json", "translations/en.json"):
            data = json.loads(
                (COMPONENT / name).read_text()
            )
            text = json.dumps(data, ensure_ascii=False)
            self.assertIn(
                "Settings → Devices & services → Seneye "
                "→ Configure → Dashboard → Dashboard "
                "columns",
                text,
            )
            self.assertIn("pencil icon at the top right", text)
            self.assertIn("up to 3 graph cards across", text)
            self.assertIn(
                "delete that dashboard and the generated "
                "one comes back",
                text,
            )
        self.assertEqual(
            (COMPONENT / "strings.json").read_bytes(),
            (COMPONENT / "translations/en.json").read_bytes(),
        )

    def test_hand_added_card_grid_floor(self):
        js = (
            COMPONENT / "frontend" / "seneye-card.js"
        ).read_text()
        self.assertIn(
            "return { columns: 12, min_columns: 6 };", js
        )

    def test_version_pins(self):
        manifest = json.loads(
            (COMPONENT / "manifest.json").read_text()
        )
        self.assertEqual(manifest["version"], "0.5.28")
        self.assertIn(
            'VERSION = "0.5.28"',
            (COMPONENT / "const.py").read_text(),
        )
        self.assertIn(
            'SENEYE_CARD_VERSION = "0.5.28"',
            (COMPONENT / "frontend"
             / "seneye-card.js").read_text(),
        )
        readme = (ROOT / "README.md").read_text()
        self.assertIn("Seneye cards v0.5.28", readme)
        self.assertIn("up to **3** across", readme)
        self.assertIn("pencil icon at the top right", readme)


if __name__ == "__main__":
    unittest.main()
