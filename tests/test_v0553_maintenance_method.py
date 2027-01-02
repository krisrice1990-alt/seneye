"""v0.5.55 (issue #2, 2027-01-01 23:24): maintenance button
still failing, HTTP 403 on every login form, no reauth.
Root cause: Seneye writes use custom HTTP methods -- the
API Allow header answers "GET, ACTIVATE, MAINTENANCE, HEAD,
OPTIONS", not POST. Writes now send MAINTENANCE/ACTIVATE,
falling back only on rejections that mean the write did
not land (401/403/405), lastly POST + X-HTTP-Method-Override.
"""

import asyncio
import json
import pathlib
import unittest

from _load import load

api = load("api")
R = pathlib.Path(__file__).resolve().parents[1]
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
            {"method": method, "url": url,
             "headers": headers or {}, "data": data,
             "params": params})
        status, payload = self.answers.pop(0)
        return _Response(status, payload)


def _client(answers):
    session = _Session(answers)
    return session, api.SeneyeClient(session, "a@b.example", "hunter2")


class CustomMethodTests(unittest.TestCase):
    def test_version(self):
        self.assertIn('"version": "0.5.58"',
                      (R / "custom_components/seneye/manifest.json")
                      .read_text())

    def test_maintenance_uses_maintenance_method(self):
        session, client = _client([(200, {"a": True, "e": 1765501200})])
        result = asyncio.run(client.async_toggle_maintenance("555"))
        self.assertTrue(result.active)
        self.assertEqual(len(session.requests), 1)
        req = session.requests[0]
        self.assertEqual(req["method"], "MAINTENANCE")
        self.assertEqual(
            req["url"],
            "https://api.seneye.com/v2/sud/555/maintenance")
        self.assertIsNone(req["data"])
        self.assertTrue(
            req["headers"]["Authorization"].startswith("appsen "))
        self.assertEqual(req["headers"]["Accept"],
                         "application/seneye")
        self.assertEqual(client.last_write_auth, "appsen")
        self.assertEqual(client.last_write_method, "MAINTENANCE")

    def test_slide_uses_activate_method(self):
        session, client = _client([(200, {"code": "newserial"})])
        result = asyncio.run(
            client.async_activate_slide("555", "CODE123"))
        self.assertEqual(result.slide_serial, "newserial")
        req = session.requests[0]
        self.assertEqual(req["method"], "ACTIVATE")
        self.assertEqual(json.loads(req["data"]),
                         {"serial": "CODE123"})
        self.assertEqual(client.last_write_method, "ACTIVATE")

    def test_auth_fallback_keeps_custom_method(self):
        session, client = _client(
            [(403, None), (200, {"a": False, "e": None})])
        result = asyncio.run(client.async_toggle_maintenance("555"))
        self.assertFalse(result.active)
        self.assertEqual(
            [r["method"] for r in session.requests],
            ["MAINTENANCE", "MAINTENANCE"])
        self.assertEqual(client.last_write_auth, "appsen-app")

    def test_method_override_post_is_last_resort(self):
        # v0.5.55 widened the fallback chain (v1 path forms
        # before the v2 override POST); it is still last.
        session, client = _client(
            [(403, None)] * 9
            + [(200, {"a": True, "e": 1765501200})])
        result = asyncio.run(client.async_toggle_maintenance("555"))
        self.assertTrue(result.active)
        self.assertEqual(len(session.requests), 10)
        last = session.requests[-1]
        self.assertEqual(last["method"], "POST")
        self.assertEqual(
            last["headers"]["X-HTTP-Method-Override"],
            "MAINTENANCE")
        self.assertEqual(client.last_write_method, "POST")
        self.assertEqual(client.last_write_auth, "appsen")

    def test_405_falls_back_but_429_never_retried(self):
        session, client = _client(
            [(405, None), (200, {"a": True, "e": None})])
        asyncio.run(client.async_toggle_maintenance("555"))
        self.assertEqual(len(session.requests), 2)
        session, client = _client([(429, None)])
        with self.assertRaises(api.SeneyeWriteError):
            asyncio.run(client.async_toggle_maintenance("555"))
        self.assertEqual(len(session.requests), 1)

    def test_all_rejected_still_no_reauth_wording(self):
        session, client = _client([(403, None)] * 10)
        with self.assertRaises(api.SeneyeWriteError) as caught:
            asyncio.run(client.async_toggle_maintenance("555"))
        self.assertIn("HTTP 403", str(caught.exception))
        self.assertIn("no re-authentication", str(caught.exception))
        self.assertEqual(len(session.requests), 10)

    def test_diagnostics_carry_write_method(self):
        self.assertIn('"last_write_auth"', COORD)
        self.assertIn('"last_write_method"', COORD)


if __name__ == "__main__":
    unittest.main()
