"""v0.5.59 (issue #2, 2027-01-02 02:43): all ten v0.5.58
maintenance variants 403'd. Official Seneye V2 2.0.18
(UWP, shared Xamarin code) sends maintenance as DELETE
and slide as JSON POST, appsen token, seneye Accept, and
a "<maker> - <model> - <platform> - App <version>"
User-Agent with no X-Requested-With. That app form now
goes first; custom methods stay as fallbacks.
"""

import asyncio
import json
import pathlib
import unittest

from _load import load

api = load("api")
R = pathlib.Path(__file__).resolve().parents[1]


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
             "headers": headers or {}, "data": data,
             "params": params})
        status, payload = self.answers.pop(0)
        return _Response(status, payload)


def _client(answers):
    session = _Session(answers)
    return session, api.SeneyeClient(
        session, "a@b.example", "hunter2")


class AppMethodTests(unittest.TestCase):
    def test_version(self):
        self.assertIn(
            '"version": "0.5.60"',
            (R / "custom_components/seneye/manifest.json")
            .read_text())

    def test_maintenance_delete_app_form_first(self):
        session, client = _client([(200, {"a": True})])
        result = asyncio.run(
            client.async_toggle_maintenance("555"))
        self.assertTrue(result.active)
        req = session.requests[0]
        self.assertEqual(req["method"], "DELETE")
        self.assertEqual(
            req["url"],
            "https://api.seneye.com/v2/sud/555/maintenance")
        self.assertIsNone(req["data"])
        self.assertTrue(req["headers"]["Authorization"]
                        .startswith("appsen "))
        self.assertEqual(req["headers"]["Accept"],
                         "application/seneye")
        self.assertEqual(
            req["headers"]["User-Agent"],
            "Seneye - Home Assistant - Android - App 2.1.2")
        self.assertNotIn("X-Requested-With", req["headers"])
        self.assertEqual(client.last_write_auth, "appsen-uwp")
        self.assertEqual(client.last_write_method, "DELETE")

    def test_slide_post_app_form_first(self):
        session, client = _client(
            [(200, {"code": "newserial"})])
        result = asyncio.run(
            client.async_activate_slide("555", "CODE123"))
        self.assertEqual(result.slide_serial, "newserial")
        req = session.requests[0]
        self.assertEqual(req["method"], "POST")
        self.assertEqual(json.loads(req["data"]),
                         {"serial": "CODE123"})
        self.assertNotIn("X-HTTP-Method-Override",
                         req["headers"])
        self.assertEqual(client.last_write_auth, "appsen-uwp")

    def test_delete_403_falls_back_custom_method(self):
        session, client = _client(
            [(403, None), (200, {"a": False})])
        result = asyncio.run(
            client.async_toggle_maintenance("555"))
        self.assertFalse(result.active)
        self.assertEqual(
            [r["method"] for r in session.requests],
            ["DELETE", "MAINTENANCE"])
        self.assertEqual(client.last_write_attempts, [
            "DELETE /v2/sud/{id}/maintenance "
            "appsen-uwp HTTP 403",
            "MAINTENANCE /v2/sud/{id}/maintenance "
            "appsen HTTP 200"])


if __name__ == "__main__":
    unittest.main()
