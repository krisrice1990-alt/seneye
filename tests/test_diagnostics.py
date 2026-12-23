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
            integration_version="0.2.1",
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


    def test_spectrum_section_included_and_scrubbed(self):
        payload = diagnostics.build_diagnostics_payload(
            integration_version="0.3.8",
            home_assistant_version=None,
            config_data={"email": "a@b.example", "password": "hunter2"},
            config_options={},
            snapshot={
                "spectrum": {
                    "enabled": True,
                    "device_count": 0,
                    "last_error": "login failed for a@b.example hunter2",
                },
            },
        )
        self.assertTrue(payload["spectrum"]["enabled"])
        self.assertEqual(payload["spectrum"]["device_count"], 0)
        text = json.dumps(payload)
        self.assertNotIn("a@b.example", text)
        self.assertNotIn("hunter2", text)

    def test_empty_snapshot_still_builds(self):
        payload = diagnostics.build_diagnostics_payload(
            integration_version="0.2.1",
            home_assistant_version=None,
            config_data={"email": "a@b.example", "password": "hunter2"},
            config_options={},
            snapshot={},
        )
        self.assertEqual(payload["connection"], {})
        self.assertIsNone(payload["devices"])


    def test_scrubs_keys_encoded_variants_and_sensitive_fields(self):
        payload = diagnostics.build_diagnostics_payload(
            integration_version="0.2.1",
            home_assistant_version=None,
            config_data={"email": "a@b.example", "password": "hunter2"},
            config_options={"a@b.example": "x", "token": "abc"},
            snapshot={
                "connection": {
                    "last_error": "A%40B.EXAMPLE hunter%32",
                    "authorization": "Basic abc",
                },
                "devices": [{"hunter2": "a@b.example"}],
            },
        )
        text = json.dumps(payload)
        self.assertNotIn("a@b.example", text.lower())
        self.assertNotIn("a%40b", text.lower())
        self.assertNotIn("hunter", text.lower())
        self.assertEqual(payload["config_entry"]["options"]["token"], "**REDACTED**")
        self.assertEqual(payload["connection"]["authorization"], "**REDACTED**")


if __name__ == "__main__":
    unittest.main()


class DiagnosticsBackupTruthTests(unittest.TestCase):
    """Group 7: diagnostics must not repeat the false claim
    that credentials live in the config entry only."""

    def test_credentials_text_names_backup_and_clear(self):
        payload = diagnostics.build_diagnostics_payload(
            integration_version="0.5.10",
            home_assistant_version=None,
            config_data={"email": "a@b.example", "password": "hunter2"},
            config_options={},
            snapshot={},
            backup_account_count=2,
            backup_saved_for_this_account=True,
        )
        credentials = payload["integration"]["credentials"]
        self.assertIn("settings-backup", credentials)
        self.assertIn("survives entry removal", credentials)
        self.assertIn("clear_settings_backup", credentials)
        self.assertIn("all accounts", credentials)
        self.assertNotIn("config entry and redacted", credentials)
        backup = payload["settings_backup"]
        self.assertEqual(backup["saved_accounts"], 2)
        self.assertIs(backup["saved_for_this_account"], True)
        self.assertIn("not included", backup["contents"])
        text = json.dumps(payload)
        self.assertNotIn("a@b.example", text)
        self.assertNotIn("hunter2", text)


class DiagnosticsRangeTweaksTests(unittest.TestCase):
    def test_range_tweaks_summarized_without_device_ids(self):
        payload = diagnostics.build_diagnostics_payload(
            integration_version="0.5.10",
            home_assistant_version=None,
            config_data={"email": "a@b.example", "password": "hunter2"},
            config_options={
                "range_tweaks": {
                    "preset": "reef",
                    "values": {"device-123": {"ph_safe_max": 8.4}},
                }
            },
            snapshot={},
        )
        tweaks = payload["config_entry"]["options"]["range_tweaks"]
        self.assertEqual(tweaks["preset"], "reef")
        self.assertEqual(tweaks["device_count"], 1)
        self.assertEqual(tweaks["tweak_count"], 1)
        self.assertNotIn("device-123", json.dumps(payload))
