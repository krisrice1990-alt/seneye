"""v0.5.32 RGB header colours + spectrum default off.

Reporter: "Make the RGB graphs have the second line in
Red, Green and Blue" and "Default RAW Spectrum graph
(PAR / Lux curve) OFF" on the dashboard.
"""

import json
import pathlib
import unittest

import test_ha_wiring as wiring

view_cards = wiring.view_cards
dashboard_mod = wiring.dashboard_mod
const = wiring.const

ROOT = pathlib.Path(__file__).resolve().parent.parent
JS = (
    ROOT / "custom_components" / "seneye" / "frontend"
    / "seneye-card.js"
).read_text(encoding="utf-8")
README = (ROOT / "README.md").read_text(encoding="utf-8")


def _device():
    keys = [
        "temperature", "ph", "nh3", "nh4", "o2", "lux",
        "par", "kelvin", "status", "light_red",
        "light_green", "light_blue",
    ]
    return {
        "name": "Reef 6 Foot",
        "model": "Seneye Reef",
        "type_code": "3",
        "device_id": "reef",
        "range_confirmed": True,
        "entities": {
            key: f"sensor.reef_{key}" for key in keys
        },
    }


def _build(**options):
    settings = dashboard_mod.DashboardSettings.from_options(
        options
    )
    return dashboard_mod.build_dashboard_config(
        "card", "entry-1", [_device()], settings
    )


class RgbHeaderColourTests(unittest.TestCase):
    def test_values_coloured_per_channel(self):
        self.assertIn("function seneyeRgbValue(channel", JS)
        # RGB header (R/G/B) and RAW header (B/G/R) both
        # wrap each value in its channel colour span.
        self.assertIn("seneyeRgbValue(c,", JS)
        self.assertIn("seneyeRgbValue(channel,", JS)
        for channel, dark, light in (
            ("red", "#ef5350", "#c62828"),
            ("green", "#66bb6a", "#2e7d32"),
            ("blue", "#42a5f5", "#1565c0"),
        ):
            self.assertIn(
                f'.rgb-value[data-rgb-value="{channel}"]'
                f" {{ color: {dark}; }}",
                JS,
            )
            self.assertIn(
                f'.card.light .rgb-value'
                f'[data-rgb-value="{channel}"]',
                JS,
            )
            self.assertIn(f"color: {light};", JS)


class SpectrumCurveDefaultTests(unittest.TestCase):
    def test_default_off_top_card_panel_stays(self):
        self.assertEqual(
            const.DASHBOARD_TOGGLE_DEFAULTS[
                const.CONF_DASHBOARD_SPECTRUM_CURVE
            ],
            "off",
        )
        config = _build()
        cards = view_cards(config["views"][0])
        top = cards[0]
        self.assertEqual(top["type"], "custom:seneye-card")
        self.assertEqual(top.get("show_spectrum"), False)
        self.assertNotIn("spectrum_style", top)
        # Spectrum entities stay mapped for the editor.
        self.assertIn("light_red", top["entities"])
        panel = [
            c for c in cards
            if c["type"] == "custom:seneye-graph-card"
        ]
        readings = [c["reading"] for c in panel]
        self.assertIn("rgb", readings)
        self.assertIn("raw", readings)
        for card in panel:
            self.assertNotEqual(
                card.get("show_spectrum"), False
            )

    def test_stored_on_brings_bars_back(self):
        config = _build(dashboard_spectrum_curve="on")
        cards = view_cards(config["views"][0])
        top = cards[0]
        self.assertNotEqual(top.get("show_spectrum"), False)
        self.assertEqual(top.get("spectrum_style"), "bars")

    def test_stored_on_graphs_off_keeps_curve(self):
        config = _build(
            dashboard_graph_style="off",
            dashboard_spectrum_curve="on",
        )
        cards = view_cards(config["views"][0])
        top = [
            c for c in cards
            if c["type"] == "custom:seneye-card"
        ][0]
        self.assertNotEqual(top.get("show_spectrum"), False)
        self.assertNotIn("spectrum_style", top)

    def test_card_set_light_card_default_off(self):
        config = _build(dashboard_card_set="set")
        cards = view_cards(config["views"][0])
        light = [
            c for c in cards
            if c["type"] == "custom:seneye-light-card"
        ]
        self.assertTrue(light)
        self.assertEqual(
            light[0].get("show_spectrum"), False
        )

    def test_configure_label_and_readme(self):
        for name in ("strings.json", "translations/en.json"):
            data = json.loads(
                (
                    ROOT / "custom_components" / "seneye"
                    / name
                ).read_text(encoding="utf-8")
            )
            step = data["options"]["step"]["dashboard"]
            self.assertIn(
                "dashboard_spectrum_curve", step["data"]
            )
            self.assertIn(
                "off by default",
                step["data_description"][
                    "dashboard_spectrum_curve"
                ],
            )
        self.assertIn(
            "Dashboard RAW Spectrum curve", README
        )
        self.assertIn("R value red, G", README)

    def test_version_bumped(self):
        manifest = json.loads(
            (
                ROOT / "custom_components" / "seneye"
                / "manifest.json"
            ).read_text(encoding="utf-8")
        )
        self.assertEqual(manifest["version"], "0.5.37")
        self.assertEqual(const.VERSION, "0.5.37")
        self.assertIn(
            'SENEYE_CARD_VERSION = "0.5.37"', JS
        )
        self.assertIn("Seneye cards v0.5.37", README)


if __name__ == "__main__":
    unittest.main()
