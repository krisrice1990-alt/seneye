"""v0.5.34 warning fixes + yellow spectrum stop.

Reporter screenshot: HA warned about deprecated
DeviceEntry.config_entries access and an invalid "pH"
unit; RAW Spectrum gradient had no yellow stop.
"""

import pathlib
import types
import unittest

from _load import load

const = load("const")

ROOT = pathlib.Path(__file__).resolve().parent.parent
COMPONENT = ROOT / "custom_components" / "seneye"


def _text(name):
    return (COMPONENT / name).read_text(encoding="utf-8")


class DeviceOwnerTests(unittest.TestCase):
    def test_config_entry_id_owner(self):
        entry = types.SimpleNamespace(config_entry_id="e1")
        self.assertEqual(
            const.device_owner_entry_ids(entry), {"e1"}
        )

    def test_never_reads_deprecated_property(self):
        class DeviceEntry:
            config_entry_id = "e1"

            @property
            def config_entries(self):
                raise AssertionError("deprecated access")

        self.assertEqual(
            const.device_owner_entry_ids(DeviceEntry()), {"e1"}
        )

    def test_legacy_stored_set_without_property(self):
        entry = types.SimpleNamespace(
            config_entry_id=None, config_entries={"e1", "e2"}
        )
        self.assertEqual(
            const.device_owner_entry_ids(entry), {"e1", "e2"}
        )

    def test_no_owner(self):
        self.assertEqual(
            const.device_owner_entry_ids(
                types.SimpleNamespace(config_entry_id=None)
            ),
            set(),
        )

    def test_no_deprecated_access_in_code(self):
        for name in ("coordinator.py", "entity.py"):
            self.assertNotIn(
                'getattr(device_entry, "config_entries"',
                _text(name),
            )
            self.assertIn("device_owner_entry_ids", _text(name))


class PhUnitTests(unittest.TestCase):
    def test_ph_sensor_unitless(self):
        sensor = _text("sensor.py")
        self.assertNotIn(
            'native_unit_of_measurement="pH"', sensor
        )
        self.assertIn("SensorDeviceClass.PH", sensor)

    def test_ph_limit_number_unitless(self):
        number = _text("number.py")
        self.assertNotIn(
            '_attr_native_unit_of_measurement = "pH"', number
        )


class YellowStopTests(unittest.TestCase):
    def test_yellow_stop_between_green_and_red(self):
        js = _text("frontend/seneye-card.js")
        gradient = js.split(
            '<linearGradient id="seneye-spectrum-gradient"'
        )[1].split("</linearGradient>")[0]
        green = gradient.index("#66bb6a")
        yellow = gradient.index("#fdd835")
        red = gradient.index("#ef5350")
        self.assertLess(green, yellow)
        self.assertLess(yellow, red)
        # 580 nm on the 400-700 scale.
        self.assertIn(
            '<stop offset="0.6" stop-color="#fdd835"/>', js
        )


class VersionTests(unittest.TestCase):
    def test_version(self):
        self.assertEqual(const.VERSION, "0.5.36")
        self.assertIn(
            '"version": "0.5.36"', _text("manifest.json")
        )
        self.assertIn(
            'SENEYE_CARD_VERSION = "0.5.36"',
            _text("frontend/seneye-card.js"),
        )


if __name__ == "__main__":
    unittest.main()
