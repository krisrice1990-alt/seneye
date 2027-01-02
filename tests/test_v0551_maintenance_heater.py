"""v0.5.55 (issue #2, 2027-01-01 evening): maintenance write
rejected while polling fine (no reauth loop, login-form
fallback), heater row transparent/thin orange border,
blue-green-red gauge, On/Off in header, temperatures under
the gauge, colour scheme, heating indicator follows the
picked entity itself."""

import asyncio
import json
import pathlib
import unittest

from _load import load

api = load("api")
const = load("const")
R = pathlib.Path(__file__).resolve().parents[1]
JS = (R / "custom_components/seneye/frontend/seneye-card.js").read_text()
COORD = (R / "custom_components/seneye/coordinator.py").read_text()


class _Content:
    def __init__(self, body):
        self._body = body

    async def iter_chunked(self, size):
        yield self._body


class _Response:
    def __init__(self, status, payload):
        self.status = status
        body = b"" if payload is None else json.dumps(payload).encode()
        self.content = _Content(body)
        self.headers = {"Content-Length": str(len(body))}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False


class _Session:
    def __init__(self, answers):
        self.answers = list(answers)
        self.requests = []

    def request(self, method, url, headers=None, data=None,
                params=None, **kwargs):
        self.requests.append(
            {"method": method, "url": url, "headers": headers or {},
             "data": data, "params": params})
        status, payload = self.answers.pop(0)
        return _Response(status, payload)


def _client(answers):
    session = _Session(answers)
    return session, api.SeneyeClient(session, "a@b.example", "hunter2")


class MaintenanceWriteTests(unittest.TestCase):
    def test_appsen_rejected_basic_accepted(self):
        session, client = _client(
            [(401, None), (200, {"a": True, "e": 1765501200})])
        result = asyncio.run(client.async_toggle_maintenance("555"))
        self.assertTrue(result.active)
        self.assertEqual(len(session.requests), 2)
        self.assertTrue(session.requests[0]["headers"]
                        ["Authorization"].startswith("appsen "))
        self.assertTrue(session.requests[1]["headers"]
                        ["Authorization"].startswith("Basic "))
        self.assertEqual(client.last_write_auth, "basic")

    def test_query_login_last(self):
        # v0.5.55: query login comes after the v1 basic forms.
        session, client = _client(
            [(403, None), (401, None), (403, None),
             (200, {"a": False, "e": None})])
        result = asyncio.run(client.async_toggle_maintenance("555"))
        self.assertFalse(result.active)
        self.assertEqual(len(session.requests), 4)
        self.assertNotIn("Authorization",
                         session.requests[3]["headers"])
        self.assertEqual(session.requests[3]["params"]["user"],
                         "a@b.example")
        self.assertEqual(client.last_write_auth, "query")

    def test_non_auth_status_not_retried(self):
        # A 429 judges the request, not the login form: one
        # POST only, never a double toggle.
        session, client = _client([(429, None)])
        with self.assertRaises(api.SeneyeWriteError):
            asyncio.run(client.async_toggle_maintenance("555"))
        self.assertEqual(len(session.requests), 1)

    def test_slide_auth_fallback_no_code_echo(self):
        session, client = _client(
            [(401, None), (200, {"code": "newserial"})])
        result = asyncio.run(
            client.async_activate_slide("555", "CODE123"))
        self.assertEqual(result.slide_serial, "newserial")
        self.assertEqual(len(session.requests), 2)

    def test_no_reauth_from_write_rejection(self):
        self.assertNotIn('_start_reauth("maintenance write")', COORD)
        self.assertNotIn('_start_reauth("slide activation")', COORD)
        self.assertNotIn('_start_reauth("website")', COORD)
        # Poll auth failure still starts reauth.
        self.assertIn('_start_reauth("API")', COORD)
        self.assertIn('"last_write_auth"', COORD)


class HeaterCardTests(unittest.TestCase):
    def test_version(self):
        self.assertIn('"version": "0.5.56"',
                      (R / "custom_components/seneye/manifest.json")
                      .read_text())

    def test_transparent_thin_orange_border(self):
        self.assertIn(
            ".heater-row.heating, .heater-row.on {\n"
            "        border: 1px solid rgba(251,140,0,.9);\n"
            "        background: transparent; box-shadow: none; }",
            JS)
        self.assertNotIn("background: rgba(251,140,0,.12);\n"
                         "        box-shadow: inset 4px", JS)

    def test_gauge_blue_green_red_no_yellow(self):
        self.assertIn(
            ".bar-gauge-seg.heating-zone { background: #43a047; }",
            JS)
        self.assertIn('seg(axisMin, tLo, "low")', JS)
        self.assertIn('seg(Math.max(tHi, tLo), axisMax, "bad")', JS)
        self.assertNotIn('"warn") +\n            (aHi', JS)

    def test_on_off_in_header_gauge_below(self):
        header = JS.index("${this._heaterPiecesControls(byKey)}\n"
                          "      ${heaterGauge}")
        self.assertGreater(header, 0)

    def test_temperatures_under_gauge_colour_scheme(self):
        for text in ("heater-scale", "heater-scale-current",
                     "heater-temp-below", "heater-temp-target",
                     "heater-temp-alarm", "▲ ${format(needle)}"):
            self.assertIn(text, JS)

    def test_heating_follows_picked_entity_only(self):
        # Heating claimed only from the picked entity being
        # on; switch on alone never claims it.
        self.assertIn(
            "byKey.heater_heating_entity?.raw === \"on\"", JS)
        self.assertIn('data-heater-heating=', JS)
        # Switch-domain heating entities accepted (display
        # only), in card, validator and Configure alike.
        self.assertIn(
            '["binary_sensor", "switch", "input_boolean"]', JS)
        self.assertEqual(
            const.validate_dashboard_heater_heating_entity(
                "switch.heating"), "switch.heating")
        self.assertEqual(
            const.validate_dashboard_heater_heating_entity(
                "binary_sensor.heating"), "binary_sensor.heating")
        self.assertEqual(
            const.validate_dashboard_heater_heating_entity(
                "sensor.heating"), "")


if __name__ == "__main__":
    unittest.main()
