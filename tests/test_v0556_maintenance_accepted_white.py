"""v0.5.57 (issue #2, 2027-01-02 00:28/00:31): diagnostics
show the maintenance write landed -- MAINTENANCE
/v1/devices/{id}/maintenance basic HTTP 200 -- but the
answer carried no recognisable state and the poll payload
has no maintenance fields, so it still read as failing.
Plus: Probe/Target/Alarm white to match Heater (the detail
container's opacity dimmed them to grey).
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
        self.requests.append((method, url))
        status, payload = self.answers.pop(0)
        return _Response(status, payload)


def _client(answers):
    session = _Session(answers)
    return session, api.SeneyeClient(
        session, "a@b.example", "hunter2")


class MaintenanceAcceptedTests(unittest.TestCase):
    def test_version(self):
        self.assertIn(
            '"version": "0.5.57"',
            (R / "custom_components/seneye/manifest.json")
            .read_text())

    def test_reporter_route_200_no_state_is_accepted(self):
        # Exactly his diagnostics: v2 appsen 403, then v1
        # basic 200 with no recognisable state. Landed,
        # unreported -- not a failure.
        _session, client = _client(
            [(403, None), (200, {"ok": True})])
        result = asyncio.run(
            client.async_toggle_maintenance("555"))
        self.assertIsNone(result.active)
        self.assertFalse(result.reported)
        self.assertEqual(
            client.last_write_attempts,
            ["MAINTENANCE /v2/sud/{id}/maintenance appsen "
             "HTTP 403",
             "MAINTENANCE /v2/sud/{id}/maintenance "
             "appsen-lower "
             "HTTP 200"])
        self.assertEqual(
            client.last_write_payload_keys, ["ok:bool"])

    def test_answer_shapes(self):
        shapes = [
            ({"a": 1, "e": 1893456000}, True),
            ({"maintenance": True}, True),
            ({"maintenance": {"enabled": "on"}}, True),
            ({"data": {"maintenance_active": 0}}, False),
            ({"result": [{"state": "off"}]}, False),
            (True, True),
            ("on", True),
            ([{"status": {"is_maintenance": 1}}], True),
            ({"status": "Connected"}, None),
            ({"ok": True}, None),
            (None, None),
        ]
        for payload, expected in shapes:
            active, _ends = api._parse_maintenance_answer(
                payload)
            self.assertEqual(active, expected, payload)

    def test_payload_shape_names_only(self):
        shape = api._write_payload_shape(
            {"serial": "SECRETCODE",
             "maintenance": {"a": 1}})
        self.assertIn("serial:str", shape)
        self.assertIn("maintenance.a:int", shape)
        self.assertNotIn("SECRETCODE", " ".join(shape))


class WhiteLabelTests(unittest.TestCase):
    def test_detail_container_does_not_dim_labels(self):
        self.assertIn(
            ".heater-detail { font-weight: 650; opacity: 1; }",
            JS)
        self.assertNotIn(
            ".heater-detail { font-weight: 650; opacity: .78; }",
            JS)

    def test_labels_white_and_heater_weight(self):
        self.assertIn(".card.dark .heater-temp-label "
                      "{ color: #fff; }", JS)
        self.assertIn(".heater-temp-label { font-weight: 800;",
                      JS)
        self.assertIn(".heater-title { font-weight: 800; }", JS)


if __name__ == "__main__":
    unittest.main()
