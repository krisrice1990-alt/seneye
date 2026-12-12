"""Offline tests for diagnostics redaction."""

import json
import unittest

from _load import load

load("const")
load("api")
diagnostics = load("diagnostics")


class DiagnosticsTests(unittest.TestCase):
    def test_credentials_never_in_payload(self):
        payload = diagnostics.build_diagnostics_payload(
            integration_version="0.2.0",
            home_assistant_version="2026.12.0",
            config_data={"email": "a@b.example", "password": "hunter2"},
            config_options={"poll_interval_minutes": 5},
            snapshot={
                "connection": {
                    "auth_method": "query",
                    "last_error": (
                        "GET ?user=a@b.example&pwd=hunter2 failed "
                        "for a@b.example"
                    ),
                },
                "devices": [
                    {"description": "Tank a@b.example", "readings": {"ph": 8.1}}
                ],
            },
        )
        text = json.dumps(payload)
        self.assertNotIn("a@b.example", text)
        self.assertNotIn("hunter2", text)
        self.assertEqual(payload["config_entry"]["data"]["email"], "**REDACTED**")
        self.assertEqual(
            payload["config_entry"]["data"]["password"], "**REDACTED**"
        )
        self.assertEqual(payload["connection"]["auth_method"], "query")
        self.assertEqual(payload["devices"][0]["readings"]["ph"], 8.1)


    def test_empty_snapshot_still_builds(self):
        payload = diagnostics.build_diagnostics_payload(
            integration_version="0.2.0",
            home_assistant_version=None,
            config_data={"email": "a@b.example", "password": "hunter2"},
            config_options={},
            snapshot={},
        )
        self.assertEqual(payload["connection"], {})
        self.assertIsNone(payload["devices"])


if __name__ == "__main__":
    unittest.main()
