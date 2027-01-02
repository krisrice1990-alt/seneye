"""v0.5.55 (issue #2, 2027-01-01 23:50): maintenance still
failing on v0.5.53, HTTP 403 on every login form, state
unknown, readings polling fine.

Unauthenticated probing that night: every /v2/sud* path
answers the same 403 application/seneye binary whatever the
method or sub-path, so the v2 auth gate rejects before
routing -- the appsen form is not accepted for that account
while v1 basic/query polling works. Writes now also try the
v1 device path with the logins that poll, and diagnostics
carry every attempt (method, path template, auth, status).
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


class V1RouteTests(unittest.TestCase):
    def test_version(self):
        self.assertIn('"version": "0.5.55"',
                      (R / "custom_components/seneye/manifest.json")
                      .read_text())

    def test_v1_basic_route_after_v2_appsen_403(self):
        session, client = _client(
            [(403, None),
             (200, {"maintenance": {"is_active": True,
                                    "ends": 1765501200}})])
        result = asyncio.run(client.async_toggle_maintenance("555"))
        self.assertTrue(result.active)
        self.assertIsNotNone(result.ends)
        req = session.requests[1]
        self.assertEqual(req["method"], "MAINTENANCE")
        self.assertEqual(
            req["url"],
            "https://api.seneye.com/v1/devices/555/maintenance")
        self.assertTrue(
            req["headers"]["Authorization"].startswith("Basic "))
        self.assertEqual(client.last_write_auth, "basic")
        self.assertEqual(client.last_write_status, 200)
        self.assertEqual(client.last_write_attempts, [
            "MAINTENANCE /v2/sud/{id}/maintenance appsen HTTP 403",
            "MAINTENANCE /v1/devices/{id}/maintenance basic HTTP 200",
        ])

    def test_attempt_order_and_no_id_or_secret_in_records(self):
        session, client = _client([(403, None)] * 8)
        with self.assertRaises(api.SeneyeWriteError) as caught:
            asyncio.run(client.async_toggle_maintenance("555"))
        self.assertIn("no re-authentication", str(caught.exception))
        self.assertEqual(
            [(r["method"], r["url"].split(".com")[1])
             for r in session.requests],
            [("MAINTENANCE", "/v2/sud/555/maintenance"),
             ("MAINTENANCE", "/v1/devices/555/maintenance"),
             ("POST", "/v1/devices/555/maintenance"),
             ("MAINTENANCE", "/v1/devices/555/maintenance"),
             ("POST", "/v1/devices/555/maintenance"),
             ("MAINTENANCE", "/v2/sud/555/maintenance"),
             ("MAINTENANCE", "/v2/sud/555/maintenance"),
             ("POST", "/v2/sud/555/maintenance")])
        self.assertEqual(
            session.requests[2]["headers"]["X-HTTP-Method-Override"],
            "MAINTENANCE")
        joined = " ".join(client.last_write_attempts)
        self.assertNotIn("555", joined)
        self.assertNotIn("hunter2", joined)
        self.assertNotIn("a@b.example", joined)
        self.assertEqual(len(client.last_write_attempts), 8)

    def test_judged_status_stops_chain(self):
        session, client = _client([(403, None), (429, None)])
        with self.assertRaises(api.SeneyeWriteError):
            asyncio.run(client.async_toggle_maintenance("555"))
        self.assertEqual(len(session.requests), 2)

    def test_slide_v1_route(self):
        session, client = _client(
            [(403, None), (200, {"code": "newserial"})])
        result = asyncio.run(
            client.async_activate_slide("555", "CODE123"))
        self.assertEqual(result.slide_serial, "newserial")
        self.assertEqual(
            session.requests[1]["url"],
            "https://api.seneye.com/v1/devices/555/slide")
        self.assertNotIn("CODE123",
                         " ".join(client.last_write_attempts))

    def test_diagnostics_carry_attempts(self):
        self.assertIn('"last_write_attempts"', COORD)
        self.assertIn('"last_write_status"', COORD)


if __name__ == "__main__":
    unittest.main()
