"""v0.5.33 built-in debug logger.

Reporter could not find HA debug logging for the lights-off
100% red/green spectrum. Configure -> Readings -> Debug
logger captures recent polls/spectrum fetches (redacted,
bounded) into diagnostics; current raw B/G/R is always in
diagnostics, logger on or off.
"""

import json
import pathlib
import unittest

from _load import load

load("const")
load("api")
debug_logger = load("debug_logger")
diagnostics = load("diagnostics")
const = load("const")

ROOT = pathlib.Path(__file__).resolve().parent.parent
COMPONENT = ROOT / "custom_components" / "seneye"
README = (ROOT / "README.md").read_text(encoding="utf-8")


def _text(name):
    return (COMPONENT / name).read_text(encoding="utf-8")


class CaptureTests(unittest.TestCase):
    def test_off_by_default_records_nothing(self):
        logger = debug_logger.DebugLogger("a@b.example", "hunter2")
        self.assertFalse(logger.enabled)
        logger.record({"type": "poll"})
        snap = logger.snapshot()
        self.assertEqual(snap["entry_count"], 0)
        self.assertEqual(snap["entries"], [])

    def test_on_captures_off_keeps_capture(self):
        logger = debug_logger.DebugLogger(
            "a@b.example", "hunter2", enabled=True
        )
        logger.record({
            "type": "spectrum",
            "spectrum_current": [{
                "source": "lux",
                "red_percent": 100.0,
                "green_percent": 100.0,
                "blue_percent": 0.0,
            }],
        })
        logger.set_enabled(False)
        logger.record({"type": "poll"})  # off: not captured
        snap = logger.snapshot()
        self.assertFalse(snap["enabled"])
        self.assertEqual(snap["entry_count"], 1)
        entry = snap["entries"][0]
        self.assertIn("captured_at", entry)
        current = entry["spectrum_current"][0]
        self.assertEqual(current["red_percent"], 100.0)
        self.assertEqual(current["blue_percent"], 0.0)

    def test_ring_bounded_entries_and_bytes(self):
        logger = debug_logger.DebugLogger(enabled=True)
        for index in range(30):
            logger.record({"type": "poll", "index": index})
        snap = logger.snapshot()
        self.assertEqual(
            snap["entry_count"], debug_logger.MAX_ENTRIES
        )
        self.assertEqual(snap["entries"][0]["index"], 10)
        big = debug_logger.DebugLogger(enabled=True)
        for _ in range(10):
            big.record({
                "type": "poll",
                "raw_payloads": [{"blob": "x" * 50000}],
            })
        size = len(json.dumps(big.snapshot()).encode())
        self.assertLessEqual(
            size, debug_logger.MAX_TOTAL_BYTES + 4096
        )


class RedactionTests(unittest.TestCase):
    def test_secrets_ids_names_never_stored(self):
        logger = debug_logger.DebugLogger(
            "a@b.example", "hunter2", enabled=True
        )
        logger.record({
            "type": "poll",
            "raw_payloads": [{
                "endpoint": "v1",
                "payload": [{
                    "id": "device-123",
                    "description": "Reef 6 Foot",
                    "status": {
                        "slide_serial": "SLIDE999",
                        "token": "tok-abc",
                    },
                    "exps": {
                        "lux": {"curr": 2.0},
                        "kelvin": {"curr": 0.0},
                    },
                    "note": "login a@b.example hunter2",
                    "other": "someone@else.example",
                }],
            }],
            "error": "GET ?user=a@b.example&pwd=hunter2",
        })
        text = json.dumps(logger.snapshot())
        for secret in (
            "a@b.example", "hunter2", "device-123",
            "Reef 6 Foot", "SLIDE999", "tok-abc",
            "someone@else.example",
        ):
            self.assertNotIn(secret, text)
        # The useful data survives.
        self.assertIn('"curr": 2.0', text)
        self.assertIn("**REDACTED**", text)


class DiagnosticsTests(unittest.TestCase):
    def test_debug_logger_and_current_spectrum_included(self):
        payload = diagnostics.build_diagnostics_payload(
            integration_version="0.5.38",
            home_assistant_version=None,
            config_data={
                "email": "a@b.example", "password": "hunter2",
            },
            config_options={"debug_logger": "on"},
            snapshot={
                "spectrum": {
                    "enabled": True,
                    "current": [{
                        "source": "lux",
                        "red_percent": 100.0,
                        "green_percent": 100.0,
                        "blue_percent": 0.0,
                        "measured_at": "2026-12-24T19:59:01+00:00",
                    }],
                },
                "debug_logger": {
                    "enabled": True,
                    "entry_count": 1,
                    "entries": [{
                        "type": "poll",
                        "error": "a@b.example hunter2",
                    }],
                },
                "devices": [],
            },
        )
        current = payload["spectrum"]["current"][0]
        self.assertEqual(current["red_percent"], 100.0)
        self.assertEqual(
            current["measured_at"], "2026-12-24T19:59:01+00:00"
        )
        self.assertEqual(
            payload["debug_logger"]["entry_count"], 1
        )
        text = json.dumps(payload)
        self.assertNotIn("a@b.example", text)
        self.assertNotIn("hunter2", text)


class WiringTests(unittest.TestCase):
    def test_validate_debug_logger(self):
        self.assertEqual(const.validate_debug_logger(True), "on")
        self.assertEqual(const.validate_debug_logger(False), "off")
        self.assertEqual(const.validate_debug_logger("on"), "on")
        self.assertEqual(const.validate_debug_logger(None), "off")
        self.assertEqual(const.validate_debug_logger("junk"), "off")
        self.assertEqual(const.DEFAULT_DEBUG_LOGGER, "off")

    def test_configure_toggle_and_live_apply(self):
        flow = _text("config_flow.py")
        self.assertIn("CONF_DEBUG_LOGGER", flow)
        init = _text("__init__.py")
        self.assertIn("debug_logger_enabled=", init)
        self.assertIn("apply_debug_logger", init)
        # Not a reload option: reload would wipe capture.
        reload_keys = init.split("_RELOAD_OPTION_KEYS")[1]
        reload_keys = reload_keys.split("})")[0]
        self.assertNotIn("debug_logger", reload_keys)
        strings = json.loads(_text("strings.json"))
        readings = strings["options"]["step"]["readings"]
        self.assertEqual(
            readings["data"]["debug_logger"], "Debug logger"
        )
        self.assertIn(
            "diagnostics",
            readings["data_description"]["debug_logger"],
        )
        en = json.loads(
            (COMPONENT / "translations" / "en.json")
            .read_text(encoding="utf-8")
        )
        self.assertEqual(strings, en)

    def test_capture_points_and_current_spectrum(self):
        api = _text("api.py")
        self.assertIn("debug_capture_enabled", api)
        self.assertIn("debug_payloads.append", api)
        web = _text("web.py")
        self.assertIn("board_init", web)
        self.assertIn("widget_", web)
        coordinator = _text("coordinator.py")
        for marker in (
            "_spectrum_snapshot",
            '"current": [',
            '"debug_logger": self.debug_logger.snapshot()',
            '"type": "poll"',
            '"type": "spectrum"',
            '"type": "poll_error"',
            '"type": "spectrum_error"',
            "custom_components.seneye",
        ):
            self.assertIn(marker, coordinator)

    def test_readme_flow_and_version_pins(self):
        self.assertIn("Debug logger", README)
        self.assertIn("Wait two polls", README)
        self.assertIn("Download\n   diagnostics", README)
        manifest = json.loads(_text("manifest.json"))
        self.assertEqual(manifest["version"], "0.5.38")
        self.assertEqual(const.VERSION, "0.5.38")
        self.assertIn(
            'SENEYE_CARD_VERSION = "0.5.38"',
            (COMPONENT / "frontend" / "seneye-card.js")
            .read_text(encoding="utf-8"),
        )
        self.assertIn("Seneye cards v0.5.38", README)


if __name__ == "__main__":
    unittest.main()
