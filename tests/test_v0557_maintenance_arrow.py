"""v0.5.59 (issue #2, 2027-01-02 01:22/01:32): the Seneye
V2 app showed no maintenance icon after the integration
press (enabling in the app shows 180 minutes at once), so
the v1 route's HTTP 200 never landed server-side. Writes
are v2-only login/header variants; accepted maintenance
ends after 180 minutes. Heater current-temperature arrow
points up/down vs the last temperature and is white.
"""

import asyncio
import json
import pathlib
import unittest

from _load import load

api = load("api")
R = pathlib.Path(__file__).resolve().parents[1]
JS = (R / "custom_components/seneye/frontend"
      / "seneye-card.js").read_text()
COORD = (R / "custom_components/seneye/coordinator.py").read_text()
API = (R / "custom_components/seneye/api.py").read_text()


class _Content:
    def __init__(self, body):
        self._body = body

    async def iter_chunked(self, size):
        yield self._body


class _Response:
    def __init__(self, status, payload):
        self.status = status
        body = (b"" if payload is None
                else json.dumps(payload).encode())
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
            {"method": method, "url": url,
             "headers": headers or {}, "params": params})
        status, payload = self.answers.pop(0)
        return _Response(status, payload)


class MaintenanceV2OnlyTests(unittest.TestCase):
    def test_version(self):
        self.assertIn(
            '"version": "0.5.60"',
            (R / "custom_components/seneye/manifest.json")
            .read_text())

    def test_no_v1_write_route(self):
        session = _Session([(403, None)] * 11)
        client = api.SeneyeClient(
            session, "User@Example.com", "hunter2")
        with self.assertRaises(api.SeneyeWriteError):
            asyncio.run(client.async_toggle_maintenance("555"))
        urls = [r["url"] for r in session.requests]
        self.assertTrue(all("/v2/sud/" in u for u in urls))
        self.assertFalse(any("/v1/" in u for u in urls))
        labels = [a.split()[-3]
                  for a in client.last_write_attempts]
        self.assertEqual(labels, [
            "appsen-uwp", "appsen", "appsen-app", "appsen-lower",
            "appsen-json", "appsen-md5", "basic-seneye",
            "basic", "query-seneye",
            "query", "appsen"])

    def test_lower_email_variant_token(self):
        import base64
        session = _Session([(403, None), (403, None), (403, None),
                            (200, {"a": 1})])
        client = api.SeneyeClient(
            session, "User@Example.com", "hunter2")
        result = asyncio.run(
            client.async_toggle_maintenance("555"))
        self.assertTrue(result.active)
        expected = base64.b64encode(
            b"user@example.com:hunter2").decode()
        self.assertEqual(
            session.requests[3]["headers"]["Authorization"],
            f"appsen {expected}")
        self.assertEqual(client.last_write_auth, "appsen-lower")

    def test_180_minute_end(self):
        self.assertIn("minutes=180", COORD)
        self.assertIn("180 minutes", API)


class HeaterArrowTests(unittest.TestCase):
    def test_arrow_direction_logic(self):
        self.assertIn("_heaterTempArrow(value, sourceId, unit)", JS)
        self.assertIn(
            'arrow: rounded > track.value ? "▲" : "▼"',
            JS)
        self.assertIn("currentArrow", JS)
        self.assertNotIn("`▲ ${format(needle)}`", JS)

    def test_arrow_white_on_dark(self):
        self.assertIn(
            ".card.dark .heater-current-arrow { color: #fff; }",
            JS)
        self.assertIn('class="heater-current-arrow"', JS)


if __name__ == "__main__":
    unittest.main()
