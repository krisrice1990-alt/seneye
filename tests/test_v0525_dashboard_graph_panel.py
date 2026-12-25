"""v0.5.25 dashboard graphs panel (simulated, no HA).

Generated Seneye Dashboard graphs section: panel (one
graph card per reading, default) / single / off, per
tank, visibility ticks, accent + limits + spectrum
wiring, built-in forms unchanged, Configure pick.
"""

import asyncio
import json
import pathlib
import unittest

import test_ha_wiring as wiring

view_cards = wiring.view_cards

config_flow = wiring.config_flow
const = wiring.const
dashboard_mod = wiring.dashboard_mod
FakeEntry = wiring.FakeEntry

ROOT = pathlib.Path(__file__).resolve().parent.parent
README = (ROOT / "README.md").read_text()


def _device(name, model, type_code, keys):
    slug = name.lower().replace(" ", "_")
    return {
        "name": name,
        "model": model,
        "type_code": type_code,
        "device_id": slug,
        "range_confirmed": True,
        "entities": {
            key: f"sensor.{slug}_{key}" for key in keys
        },
    }


REEF_KEYS = [
    "temperature", "ph", "nh3", "nh4", "o2", "lux", "par",
    "kelvin", "status", "light_red", "light_green",
    "light_blue", "temperature_safe_min",
    "temperature_safe_max", "nh3_warning",
    "nh3_safe_max",
]
HOME_KEYS = [
    "temperature", "ph", "nh3", "o2", "light", "status",
    "light_red", "light_green", "light_blue",
]


def _reef():
    return _device("Reef 6 Foot", "Seneye Reef", "3", REEF_KEYS)


def _home():
    return _device("Home Tank", "Seneye Home", "1", HOME_KEYS)


def _build(devices, form="card", **options):
    settings = dashboard_mod.DashboardSettings.from_options(
        options
    )
    return dashboard_mod.build_dashboard_config(
        form, "entry-1", devices, settings
    )


def _panel(view):
    return [
        card for card in view_cards(view)
        if card["type"] == "custom:seneye-graph-card"
    ]


class GraphPanelTests(unittest.TestCase):
    def test_default_is_panel_one_graph_per_reading(self):
        config = _build([_reef()])
        cards = view_cards(config["views"][0])
        self.assertEqual(cards[0]["type"], "custom:seneye-card")
        panel = _panel(config["views"][0])
        self.assertEqual(
            [c["reading"] for c in panel],
            ["temperature", "ph", "nh3", "nh4", "o2",
             "lux", "par", "kelvin", "rgb", "raw"],
        )
        for card in panel:
            self.assertTrue(card["hide_chip_row"])
            self.assertTrue(card["hide_header"])
            self.assertTrue(card["hide_top_border"])
            self.assertTrue(card["seneye_generated"])
            self.assertFalse(card["show_alert"])
        # No built-in history graphs in the shipped form.
        self.assertFalse(any(
            c["type"] == "history-graph" for c in cards
        ))
        self.assertTrue(
            dashboard_mod._is_managed(config, "entry-1")
        )

    def test_panel_wires_limits_spectrum_and_accent(self):
        config = _build(
            [_reef()], dashboard_accent_mode="theme"
        )
        panel = _panel(config["views"][0])
        temp = panel[0]
        self.assertEqual(temp["accent"], "theme")
        self.assertIn("temperature_safe_min", temp["entities"])
        self.assertIn("temperature_safe_max", temp["entities"])
        self.assertIn("light_red", temp["entities"])
        rgb = panel[-2]
        self.assertEqual(rgb["reading"], "rgb")
        self.assertIn("light_blue", rgb["entities"])

    def test_home_panel_light_and_lux_spectrum(self):
        config = _build([_home()])
        panel = _panel(config["views"][0])
        self.assertEqual(
            [c["reading"] for c in panel],
            ["temperature", "ph", "nh3", "o2", "light",
             "rgb", "raw"],
        )

    def test_single_style_one_card_with_chips(self):
        config = _build(
            [_reef()], dashboard_graph_style="single"
        )
        panel = _panel(config["views"][0])
        self.assertEqual(len(panel), 1)
        self.assertEqual(panel[0]["reading"], "temperature")
        self.assertNotIn("hide_chip_row", panel[0])
        self.assertNotIn("hide_header", panel[0])

    def test_off_style_no_graphs_section(self):
        for form in ("card", "card_set"):
            config = _build(
                [_reef()], form=form,
                dashboard_graph_style="off",
            )
            self.assertEqual(
                _panel(config["views"][0]), [], form
            )

    def test_unticked_readings_and_spectrum_leave_panel(self):
        config = _build(
            [_reef()],
            dashboard_cards=["temperature", "ph"],
        )
        panel = _panel(config["views"][0])
        self.assertEqual(
            [c["reading"] for c in panel],
            ["temperature", "ph"],
        )
        # Warning entities still ride the top card even
        # though their readings are unticked (banner on).
        top = view_cards(config["views"][0])[0]
        self.assertIn("nh3", top["entities"])

    def test_multi_tank_panel_per_tank(self):
        config = _build([_reef(), _home()])
        self.assertEqual(len(config["views"]), 2)
        reef_panel = _panel(config["views"][0])
        home_panel = _panel(config["views"][1])
        self.assertIn(
            "par", [c["reading"] for c in reef_panel]
        )
        self.assertNotIn(
            "par", [c["reading"] for c in home_panel]
        )
        for card in home_panel:
            self.assertTrue(all(
                "home_tank" in entity
                for entity in card["entities"].values()
            ))

    def test_card_set_and_compact_get_panel_no_duplicate(self):
        config = _build([_reef()], form="card_set")
        types = [
            c["type"] for c in view_cards(config["views"][0])
        ]
        self.assertEqual(types[:3], [
            "custom:seneye-readings-card",
            "custom:seneye-light-card",
            "custom:seneye-status-card",
        ])
        self.assertTrue(all(
            t == "custom:seneye-graph-card" for t in types[3:]
        ))
        config = _build(
            [_reef()], dashboard_card_set="compact"
        )
        cards = view_cards(config["views"][0])
        self.assertEqual(
            cards[0]["type"], "custom:seneye-compact-card"
        )
        self.assertTrue(_panel(config["views"][0]))

    def test_builtin_forms_ignore_graph_style(self):
        for style in ("panel", "single", "off"):
            config = _build(
                [_reef()], form="seneye",
                dashboard_graph_style=style,
            )
            text = json.dumps(config)
            self.assertIn("history-graph", text, style)
            self.assertNotIn(
                "seneye-graph-card", text, style
            )

    def test_validator_and_configure_pick(self):
        validate = const.validate_dashboard_graph_style
        self.assertEqual(validate(None), "panel")
        self.assertEqual(validate("bogus"), "panel")
        self.assertEqual(validate(" SINGLE "), "single")
        self.assertEqual(validate("off"), "off")
        entry = FakeEntry(options={"dashboard_theme": "light"})
        flow = config_flow.SeneyeConfigFlow.async_get_options_flow(
            entry
        )
        created = asyncio.run(flow.async_step_graphs({
            "dashboard_graph_style": "single",
            "dashboard_range_lines": "none",
        }))
        self.assertEqual(
            created["data"]["dashboard_graph_style"], "single"
        )
        self.assertEqual(
            created["data"]["dashboard_range_lines"], "none"
        )
        self.assertEqual(
            created["data"]["dashboard_theme"], "light"
        )
        # Absent pick keeps the stored/default panel.
        flow = config_flow.SeneyeConfigFlow.async_get_options_flow(
            FakeEntry(options={})
        )
        created = asyncio.run(flow.async_step_graphs({}))
        self.assertEqual(
            created["data"]["dashboard_graph_style"], "panel"
        )

    def test_version_and_readme(self):
        manifest = json.loads((
            ROOT / "custom_components" / "seneye"
            / "manifest.json"
        ).read_text())
        self.assertEqual(manifest["version"], "0.5.36")
        self.assertEqual(const.VERSION, "0.5.36")
        self.assertIn("Dashboard graph style", README)
        self.assertIn("Seneye cards v0.5.36", README)


class LimitLineColourTests(unittest.TestCase):
    """Max line red, min line green, warning orange."""

    def test_builtin_history_line_colours(self):
        device = _reef()
        device["entities"].update({
            "nh3_warning": "sensor.reef_6_foot_nh3_warning",
        })
        config = _build([device], form="seneye")
        lines = {}
        for card in view_cards(config["views"][0]):
            for sub in card.get("cards", [card]):
                if sub.get("type") == "history-graph":
                    for entity in sub["entities"][1:]:
                        lines[entity["name"]] = entity["color"]
        self.assertEqual(lines["Your limit min"], "#43a047")
        self.assertEqual(lines["Your limit max"], "#e53935")
        self.assertEqual(lines["Your warning"], "#fb8c00")

    def test_unconfirmed_lines_stay_grey(self):
        card = dashboard_mod._history_card(
            "Temperature", "sensor.t", 24,
            (("temperature_safe_min", "sensor.t_min"),
             ("temperature_safe_max", "sensor.t_max"),
             ("nh3_warning", "sensor.t_warn")),
            range_confirmed=False,
        )
        self.assertTrue(all(
            e["color"] == "#9e9e9e" for e in card["entities"][1:]
        ))

    def test_card_js_line_colours_value_shading_unchanged(self):
        js = (
            ROOT / "custom_components" / "seneye" / "frontend"
            / "seneye-card.js"
        ).read_text()
        self.assertIn(
            'label === "max" ? "#e53935"', js
        )
        self.assertIn('isWarning ? "#fb8c00" : "#43a047"', js)
        # Value shading/judging gradient untouched: dodger
        # blue below min, green inside, red above max.
        self.assertIn(
            'return [[0, "#1e90ff"], [offsetOf(loLim), "#43a047"],',
            js,
        )
        self.assertIn("green for your limit", README)


if __name__ == "__main__":
    unittest.main()
