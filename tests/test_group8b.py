"""Group 8B regressions (simulated, offline only).

No live Home Assistant, Seneye account, or hardware is used:
payloads are hand-built shapes and workflow/card checks read
the shipped files as text.
"""

import copy
import json
import pathlib
import unittest

from _load import load

api = load("api")
const = load("const")
web = load("web")

ROOT = pathlib.Path(__file__).resolve().parent.parent
COMPONENT = ROOT / "custom_components" / "seneye"

REEF = {
    "id": "11974",
    "description": "Reef Device",
    "type": "3",
    "status": {"disconnected": "0", "out_of_water": "0"},
    "exps": {
        "temperature": {"curr": "25,5"},
        "par": {"curr": "120 µmol/s·m²"},
        "lux": {"curr": "9000 lx"},
        "kelvin": {"curr": "0"},
    },
}


class PurTests(unittest.TestCase):
    """PUR: real in Seneye's PC app/SWS, absent from cloud."""

    def test_no_pur_invented_when_payload_has_none(self):
        device = api.parse_devices([copy.deepcopy(REEF)])[0]
        self.assertNotIn("pur", device.readings)

    def test_reported_pur_kept_as_generic_reading(self):
        raw = copy.deepcopy(REEF)
        raw["exps"]["pur"] = {"curr": "77"}
        device = api.parse_devices([raw])[0]
        self.assertEqual(device.readings["pur"].curr, 77.0)

    def test_out_of_range_pur_unknown_not_invented(self):
        raw = copy.deepcopy(REEF)
        raw["exps"]["pur"] = {"curr": "250"}
        device = api.parse_devices([raw])[0]
        self.assertNotIn("pur", device.readings)

    def test_pur_widget_not_classified_as_par(self):
        self.assertIsNone(web.classify_widget("PUR"))
        self.assertEqual(web.classify_widget("PAR"), "par")

    def test_spectrum_svg_curve_through_reported_points(self):
        reading = web.SpectrumReading(
            red=50.0, green=100.0, blue=83.0, source="par"
        )
        svg = web.spectrum_svg(reading, "Tank PAR spectrum").decode()
        self.assertNotIn("PUR", svg)
        # No reference/weighting overlay any more: the only
        # curve is through the three reported B/G/R points.
        self.assertNotIn("pigment", svg)
        self.assertNotIn("polyline", svg)
        self.assertIn("not a measured wavelength spectrum", svg)
        self.assertLess(svg.index(">B 83%"), svg.index(">G 100%"))
        self.assertLess(svg.index(">G 100%"), svg.index(">R 50%"))
        lux = web.spectrum_svg(
            web.SpectrumReading(red=1, green=2, blue=3,
                                source="lux"),
            "Tank Lux spectrum").decode()
        self.assertNotIn("human sensitivity", lux)
        self.assertIn("Lux spectrum", lux)
        self.assertIn("50", svg)


class ParsingTests(unittest.TestCase):
    def test_decimal_comma_and_trailing_units(self):
        device = api.parse_devices([copy.deepcopy(REEF)])[0]
        self.assertEqual(
            device.readings["temperature"].curr, 25.5
        )
        self.assertEqual(device.readings["lux"].curr, 9000.0)

    def test_reserved_generic_key_namespaced(self):
        raw = copy.deepcopy(REEF)
        raw["exps"]["status"] = {"curr": "3"}
        raw["exps"]["ph_setting"] = {"curr": "8"}
        device = api.parse_devices([raw])[0]
        self.assertIn("reading_status", device.readings)
        self.assertIn("reading_ph_setting", device.readings)
        self.assertNotIn("status", device.readings)

    def test_reserved_namespacing_until_unique_keeps_both(self):
        # Re-audit2 4 (simulated): "status" namespaces to
        # reading_status, but a literal reading_status
        # reading is also reported. Namespace until unique:
        # both are kept distinct, neither dropped, and the
        # renaming is logged.
        api._LOGGED_PARSE_PROBLEMS.clear()
        raw = copy.deepcopy(REEF)
        raw["exps"]["status"] = {"curr": "3"}
        raw["exps"]["reading_status"] = {"curr": "7"}
        raw["exps"]["reading_reading_status"] = {"curr": "9"}
        with self.assertLogs(api._LOGGER, level="WARNING") as logs:
            device = api.parse_devices([raw])[0]
        self.assertEqual(
            device.readings["reading_status"].curr, 7.0
        )
        self.assertEqual(
            device.readings["reading_reading_status"].curr, 9.0
        )
        self.assertEqual(
            device.readings[
                "reading_reading_reading_status"
            ].curr,
            3.0,
        )
        self.assertTrue(
            any("namespaced" in line for line in logs.output)
        )
        # Reverse order collision: the reserved key sorts
        # before its namespaced form, so the literal
        # reading_<key> arrives second. Both still kept.
        raw = copy.deepcopy(REEF)
        raw["exps"]["activate_slide"] = {"curr": "5"}
        raw["exps"]["reading_activate_slide"] = {"curr": "6"}
        raw["exps"]["ph_setting"] = {"curr": "8"}
        raw["exps"]["reading_ph_setting"] = {"curr": "8.5"}
        device = api.parse_devices([raw])[0]
        self.assertEqual(
            device.readings["reading_activate_slide"].curr, 5.0
        )
        self.assertEqual(
            device.readings[
                "reading_reading_activate_slide"
            ].curr,
            6.0,
        )
        self.assertEqual(
            device.readings["reading_ph_setting"].curr, 8.0
        )
        self.assertEqual(
            device.readings["reading_reading_ph_setting"].curr,
            8.5,
        )

    def test_case_variant_duplicate_first_wins(self):
        raw = copy.deepcopy(REEF)
        raw["exps"] = {
            "temperature": {"curr": "20"},
            "Temperature": {"curr": "99"},
        }
        device = api.parse_devices([raw])[0]
        self.assertEqual(
            device.readings["temperature"].curr, 20.0
        )


class ConstTests(unittest.TestCase):
    def test_entry_identity_none_fallback(self):
        class Entry:
            unique_id = None
            entry_id = "abc123"

        self.assertEqual(
            const.entry_identity(Entry()), "entry-abc123"
        )

    def test_range_lines_legacy_water_reads_as_all(self):
        self.assertEqual(
            const.validate_dashboard_range_lines("water"), "all"
        )
        self.assertNotIn("water", const.DASHBOARD_RANGE_LINE_CHOICES)

    def test_photo_local_path_accepted(self):
        self.assertEqual(
            const.validate_dashboard_photo("/local/tank.jpg"),
            "/local/tank.jpg",
        )
        self.assertEqual(
            const.validate_dashboard_photo('/local/a b".jpg'), ""
        )


class ShippedFileTests(unittest.TestCase):
    def read(self, *parts):
        return ROOT.joinpath(*parts).read_text()

    # Workflow files are verified by CI running them, not by a
    # unit test reading them: the connector cannot push workflow
    # files, so asserting their contents here fails CI on the
    # older workflow still on GitHub.

    def test_blueprint_ha_version_aligned(self):
        hacs = json.loads(self.read("hacs.json"))
        for name in ("seneye_safety.yaml", "seneye_warnings.yaml"):
            text = self.read(
                "blueprints", "automation",
                "krisrice1990-alt", name,
            )
            self.assertIn(hacs["homeassistant"], text, name)

    def test_strings_have_new_errors(self):
        for name in ("strings.json", "translations/en.json"):
            data = json.loads(
                (COMPONENT / name).read_text()
            )
            text = json.dumps(data)
            for key in ("invalid_email", "empty_password",
                        "invalid_option"):
                self.assertIn(key, text, f"{name}:{key}")

    def test_slide_code_password_mode(self):
        text = (COMPONENT / "text.py").read_text()
        self.assertIn("TextMode.PASSWORD", text)
        card = (
            COMPONENT / "frontend" / "seneye-card.js"
        ).read_text()
        self.assertIn('type="password"', card)

    def test_diagnostics_version_fallback(self):
        text = (COMPONENT / "diagnostics.py").read_text()
        self.assertIn("VERSION", text)


if __name__ == "__main__":
    unittest.main()
