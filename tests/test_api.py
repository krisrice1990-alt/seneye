"""Offline tests for Seneye payload parsing, endpoint/auth fallback,
maintenance parsing, and scrubbing.

Fixtures are trimmed from Seneye's documented example payloads at
https://api.seneye.com/ (checked 2026-12-12): Home/Pond/Reef devices,
string values, wrong_slide as a bare int. The v2 fixture follows the
Seneye app model (State/Exps/Maintenance) with capitalised keys.
"""

import asyncio
import base64
import copy
import json
import unittest
from datetime import datetime, timezone

from _load import load

api = load("api")

HOME = {
    "id": "3442",
    "description": "Home Device",
    "type": "1",
    "time_diff": "60",
    "status": {
        "disconnected": "0",
        "slide_serial": "z35wj896rh1",
        "slide_expires": "4102444800",  # 2100-01-01
        "out_of_water": "0",
        "wrong_slide": 0,
        "last_experiment": "1765497600",
    },
    "exps": {
        "temperature": {
            "trend": "-1", "critical_in": "-1", "avg": "20.700",
            "status": "1", "curr": "25.000", "advises": [],
        },
        "ph": {
            "trend": "-1", "critical_in": "-1", "avg": "8.07",
            "status": "0", "curr": "8.12", "advises": [],
        },
        "nh3": {
            "trend": "0", "critical_in": "-1", "avg": "0.008",
            "status": "0", "curr": "0.001", "advises": [],
        },
        "light": {
            "max_value": "1065.7", "status": "0",
            "curr": "12.1986", "advises": [],
        },
    },
}

REEF = {
    "id": "11974",
    "description": "Reef Device",
    "type": "3",
    "status": {
        "disconnected": "1",
        "out_of_water": "0",
        "wrong_slide": 1,
        "last_experiment": "1383066000",
    },
    "exps": {
        "temperature": {"curr": "25.000", "avg": "25.100", "status": "0"},
        "nh4": {"curr": "14.49", "avg": "15.00", "status": "0"},
        "o2": {"curr": "8.2", "avg": "8.2", "status": "0"},
        "lux": {"status": None, "curr": "130", "advises": []},
        "par": {"curr": "0", "advises": []},
        "kelvin": {"curr": "0", "advises": []},
    },
}


V2_DEVICE = {
    "Id": "555",
    "Description": "Reef Tank",
    "Type": 3,
    "Source": "SWS_example",
    "State": {
        "Disconnected": 0,
        "Out_of_water": 0,
        "Wrong_slide": 0,
        "Slide_serial": "abc123",
        "Slide_expires": 4102444800,
        "SlideDaysLeft": 21,
        "Last_experiment": 1765497600,
    },
    "Exps": {
        "Temperature": {"Curr": "25.5", "Avg": "25.1", "Trend": 1,
                        "Status": 0, "Critical_in": -1},
        "PH": {"Curr": "8.1"},
        "NH3": {"Curr": "0.002"},
        "NH4": {"Curr": "14.0"},
        "O2": {"Curr": "7.5"},
        "Lux": {"Curr": "400"},
        "PAR": {"Curr": "40"},
        "Kelvin": {"Curr": "6500"},
    },
    "Maintenance": {"IsActive": True, "Ends": 1765501200},
}


class FakeContent:
    def __init__(self, body):
        self._body = body

    async def iter_chunked(self, size):
        for index in range(0, len(self._body), size):
            yield self._body[index:index + size]


class FakeResponse:
    def __init__(self, status, payload):
        self.status = status
        self._payload = payload
        if isinstance(payload, (bytes, bytearray)):
            body = bytes(payload)
        elif payload is None:
            body = b""
        else:
            body = json.dumps(payload).encode()
        self.content = FakeContent(body)
        self.headers = {"Content-Length": str(len(body))}

    async def json(self, content_type=None):
        return self._payload

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False


class FakeSession:
    """Records requests; answers from a queue of (status, payload)."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.requests = []

    def get(
        self, url, headers=None, params=None, timeout=None,
        allow_redirects=True,
    ):
        self.requests.append(
            {
                "url": url,
                "headers": headers or {},
                "params": params,
                "allow_redirects": allow_redirects,
            }
        )
        status, payload = self.answers.pop(0)
        if isinstance(payload, Exception):
            raise payload
        return FakeResponse(status, payload)

    def post(self, url, **kwargs):
        return self.request("POST", url, **kwargs)

    def request(
        self, method, url, headers=None, data=None, timeout=None,
        allow_redirects=True, params=None,
    ):
        self.requests.append(
            {
                "method": method,
                "url": url,
                "headers": headers or {},
                "data": data,
                "params": params,
                "allow_redirects": allow_redirects,
            }
        )
        status, payload = self.answers.pop(0)
        if isinstance(payload, Exception):
            raise payload
        return FakeResponse(status, payload)


class ParseTests(unittest.TestCase):
    def test_documented_list_payload(self):
        devices = api.parse_devices([copy.deepcopy(HOME), copy.deepcopy(REEF)])
        self.assertEqual(len(devices), 2)
        home, reef = devices
        self.assertEqual(home.model, "Seneye Home")
        self.assertEqual(home.status_text, "Connected")
        self.assertEqual(home.readings["temperature"].curr, 25.0)
        self.assertEqual(home.readings["temperature"].avg, 20.7)
        self.assertEqual(home.readings["ph"].curr, 8.12)
        self.assertEqual(home.readings["light"].max_value, 1065.7)
        self.assertFalse(home.slide_problem())
        self.assertEqual(reef.model, "Seneye Reef")
        self.assertTrue(reef.disconnected)
        self.assertTrue(reef.wrong_slide)
        self.assertTrue(reef.slide_problem())
        self.assertEqual(reef.readings["lux"].curr, 130.0)
        self.assertIsNone(reef.readings["lux"].status)
        self.assertEqual(reef.readings["nh4"].curr, 14.49)
        self.assertNotIn("ph", reef.readings)

    def test_single_dict_shape(self):
        # Community YAML users saw value_json as dict, not list.
        devices = api.parse_devices(copy.deepcopy(HOME))
        self.assertEqual(len(devices), 1)
        self.assertEqual(devices[0].device_id, "3442")

    def test_wrapped_dict_shape(self):
        devices = api.parse_devices({"devices": [copy.deepcopy(HOME)]})
        self.assertEqual(len(devices), 1)

    def test_empty_list_is_valid_no_devices(self):
        self.assertEqual(api.parse_devices([]), [])

    def test_garbage_raises_invalid_response(self):
        with self.assertRaises(api.SeneyeInvalidResponseError):
            api.parse_devices("not json")
        with self.assertRaises(api.SeneyeInvalidResponseError):
            api.parse_devices([{"no_id": True}])

    def test_slide_expired(self):
        raw = copy.deepcopy(HOME)
        raw["status"]["slide_expires"] = "1000000000"  # 2001
        device = api.parse_devices([raw])[0]
        self.assertTrue(device.slide_expired())
        self.assertTrue(device.slide_problem())
        future = datetime(1999, 1, 1, tzinfo=timezone.utc)
        self.assertFalse(device.slide_expired(now=future))

    def test_missing_status_and_readings(self):
        device = api.parse_devices([{"id": "9", "type": "2"}])[0]
        self.assertEqual(device.model, "Seneye Pond")
        self.assertEqual(device.readings, {})
        self.assertIsNone(device.slide_expires)
        # Not reported is unknown, never slide-fine/Connected/fresh.
        self.assertIsNone(device.slide_expired())
        self.assertIsNone(device.slide_problem())
        self.assertIsNone(device.disconnected)
        self.assertIsNone(device.out_of_water)
        self.assertIsNone(device.wrong_slide)
        self.assertIsNone(device.status_text)
        self.assertIsNone(device.is_stale())


    def test_v2_capitalised_payload_and_maintenance(self):
        device = api.parse_devices([copy.deepcopy(V2_DEVICE)])[0]
        self.assertEqual(device.description, "Reef Tank")
        self.assertEqual(device.model, "Seneye Reef")
        self.assertEqual(device.readings["temperature"].curr, 25.5)
        self.assertEqual(device.readings["ph"].curr, 8.1)
        self.assertEqual(device.source, "SWS_example")
        self.assertTrue(device.maintenance_active)
        self.assertIsNotNone(device.maintenance_ends)
        self.assertEqual(device.slide_days_left_reported, 21)
        # Derived from expiry when both are present.
        now = datetime(2099, 12, 22, tzinfo=timezone.utc)
        self.assertEqual(device.slide_days_left(now=now), 10)

    def test_maintenance_variants(self):
        raw = copy.deepcopy(HOME)
        raw["maintenance"] = {"active": "1", "ends": "1765501200"}
        device = api.parse_devices([raw])[0]
        self.assertTrue(device.maintenance_active)
        self.assertIsNotNone(device.maintenance_ends)
        raw["maintenance"] = {"is_active": False}
        device = api.parse_devices([raw])[0]
        self.assertFalse(device.maintenance_active)
        self.assertIsNone(device.maintenance_ends)
        # No maintenance key at all: unknown, not False.
        device = api.parse_devices([copy.deepcopy(HOME)])[0]
        self.assertIsNone(device.maintenance_active)

    def test_slide_days_left_derived_and_absent(self):
        device = api.parse_devices([copy.deepcopy(HOME)])[0]
        now = datetime(2099, 12, 2, tzinfo=timezone.utc)
        self.assertEqual(device.slide_days_left(now=now), 30)
        bare = api.parse_devices([{"id": "9", "type": "2"}])[0]
        self.assertIsNone(bare.slide_days_left())


class ScrubTests(unittest.TestCase):
    def test_scrub_email_password_and_url_params(self):
        text = (
            "GET https://api.seneye.com/v1/devices?user=a@b.example"
            "&pwd=hunter2 failed for a@b.example with hunter2"
        )
        scrubbed = api.scrub_secrets(text, "a@b.example", "hunter2")
        self.assertNotIn("a@b.example", scrubbed)
        self.assertNotIn("hunter2", scrubbed)

    def test_scrub_url_params_without_known_secrets(self):
        scrubbed = api.scrub_secrets("url?user=x&pwd=y&IncludeState=1")
        self.assertNotIn("pwd=y", scrubbed)
        self.assertIn("IncludeState=1", scrubbed)


    def test_account_unique_id_stable_and_not_email(self):
        uid = api.account_unique_id("  A@B.example ")
        self.assertEqual(uid, api.account_unique_id("a@b.example"))
        self.assertNotIn("a@b", uid)


class ClientTests(unittest.TestCase):
    def fetch(self, session):
        client = api.SeneyeClient(session, "a@b.example", "hunter2")
        devices = asyncio.run(client.async_fetch_devices())
        return client, devices

    def test_v2_appsen_first_and_remembered(self):
        session = FakeSession(
            [(200, [copy.deepcopy(V2_DEVICE)]),
             (200, [copy.deepcopy(V2_DEVICE)])]
        )
        client, devices = self.fetch(session)
        self.assertEqual(len(devices), 1)
        self.assertEqual(client.connection_method, "v2-appsen")
        self.assertEqual(client.endpoint, "v2")
        self.assertEqual(client.auth_method, "appsen")
        first = session.requests[0]
        self.assertTrue(first["url"].endswith("/v2/sud"))
        self.assertEqual(first["params"], {"IncludeState": "1"})
        self.assertTrue(
            first["headers"]["Authorization"].startswith("appsen ")
        )
        self.assertEqual(first["headers"]["Accept"], "application/seneye")
        # Second poll: still one request, same endpoint, no password
        # in the URL.
        asyncio.run(client.async_fetch_devices())
        self.assertEqual(len(session.requests), 2)
        self.assertTrue(session.requests[1]["url"].endswith("/v2/sud"))
        self.assertNotIn("hunter2", session.requests[1]["url"])

    def test_fallback_v2_to_v1_basic_on_404(self):
        # HOME carries no maintenance state: the query list and
        # per-device fill are tried once for it (no help), then
        # cooldowns keep the next poll to one request.
        session = FakeSession(
            [(404, None), (200, [copy.deepcopy(HOME)]),
             (200, [copy.deepcopy(HOME)]),
             (200, [copy.deepcopy(HOME)]),
             (200, [copy.deepcopy(HOME)])]
        )
        client, devices = self.fetch(session)
        self.assertEqual(len(devices), 1)
        self.assertEqual(client.connection_method, "v1-basic")
        self.assertTrue(session.requests[1]["url"].endswith("/v1/devices"))
        self.assertEqual(
            session.requests[1]["params"], {"IncludeState": "1"}
        )
        self.assertIn("Authorization", session.requests[1]["headers"])
        self.assertIsNone(devices[0].maintenance_active)
        self.assertEqual(len(session.requests), 4)
        # Remembered: next poll goes straight to v1 basic, and
        # the no-help supplements are in cooldown.
        asyncio.run(client.async_fetch_devices())
        self.assertEqual(len(session.requests), 5)
        self.assertTrue(session.requests[4]["url"].endswith("/v1/devices"))

    def test_fallback_to_query_auth_only_on_rejection(self):
        # Fourth answer is the per-device fill for the missing
        # maintenance state; fifth is the next poll.
        session = FakeSession(
            [(401, None), (401, None), (200, [copy.deepcopy(HOME)]),
             (200, [copy.deepcopy(HOME)]),
             (200, [copy.deepcopy(HOME)])]
        )
        client, devices = self.fetch(session)
        self.assertEqual(len(devices), 1)
        self.assertEqual(client.connection_method, "v1-query")
        self.assertEqual(session.requests[2]["params"]["user"], "a@b.example")
        self.assertTrue(
            session.requests[3]["url"].endswith("/v1/devices/3442")
        )
        # Remembered: next poll goes straight to query, one request.
        asyncio.run(client.async_fetch_devices())
        self.assertEqual(len(session.requests), 5)
        self.assertEqual(
            session.requests[4]["params"]["user"], "a@b.example"
        )

    def test_empty_v2_falls_through_to_v1(self):
        session = FakeSession(
            [(200, []), (200, [copy.deepcopy(HOME)]),
             (200, [copy.deepcopy(HOME)]),
             (200, [copy.deepcopy(HOME)])]
        )
        client, devices = self.fetch(session)
        self.assertEqual(len(devices), 1)
        self.assertEqual(client.connection_method, "v1-basic")

    def test_all_empty_is_no_devices_failure(self):
        session = FakeSession([(200, []), (200, []), (200, [])])
        client = api.SeneyeClient(session, "a@b.example", "hunter2")
        with self.assertRaises(api.SeneyeNoDevicesError):
            asyncio.run(client.async_fetch_devices())
        self.assertEqual(len(session.requests), 3)

    def test_unparseable_v2_falls_through_to_v1(self):
        session = FakeSession(
            [(200, {"nope": True}), (200, [copy.deepcopy(HOME)]),
             (200, [copy.deepcopy(HOME)]),
             (200, [copy.deepcopy(HOME)])]
        )
        client, devices = self.fetch(session)
        self.assertEqual(len(devices), 1)
        self.assertEqual(client.connection_method, "v1-basic")

    def test_all_auth_rejected_raises_auth_error(self):
        session = FakeSession([(401, None), (403, None), (401, None), (403, None)])
        client = api.SeneyeClient(session, "a@b.example", "hunter2")
        with self.assertRaises(api.SeneyeAuthError):
            asyncio.run(client.async_fetch_devices())
        self.assertEqual(len(session.requests), 3)

    def test_connection_error_scrubbed_no_fallback(self):
        session = FakeSession(
            [(0, RuntimeError("boom a@b.example hunter2 pwd=hunter2"))]
        )
        client = api.SeneyeClient(session, "a@b.example", "hunter2")
        with self.assertRaises(api.SeneyeConnectionError) as ctx:
            asyncio.run(client.async_fetch_devices())
        self.assertNotIn("hunter2", str(ctx.exception))
        self.assertNotIn("a@b.example", str(ctx.exception))
        self.assertEqual(len(session.requests), 1)

    def test_http_500_is_connection_error_no_fallback(self):
        session = FakeSession([(500, None)])
        client = api.SeneyeClient(session, "a@b.example", "hunter2")
        with self.assertRaises(api.SeneyeConnectionError):
            asyncio.run(client.async_fetch_devices())
        self.assertEqual(len(session.requests), 1)

    def test_http_429_is_connection_error_no_fallback(self):
        session = FakeSession([(429, None)])
        client = api.SeneyeClient(session, "a@b.example", "hunter2")
        with self.assertRaises(api.SeneyeConnectionError):
            asyncio.run(client.async_fetch_devices())
        self.assertEqual(len(session.requests), 1)

    def test_bare_list_device_filled_per_device(self):
        # Owner diagnostics 2026-12-21: v1 list answered devices
        # with readings {} and no status. The documented
        # per-device call fills them.
        bare = {"id": "3442", "description": "Home Device", "type": "1"}
        # Supplemental query list is still bare; the per-device
        # call is what fills the readings/status.
        session = FakeSession(
            [(401, None), (200, [dict(bare)]), (200, [dict(bare)]),
             (200, [copy.deepcopy(HOME)])]
        )
        client, devices = self.fetch(session)
        self.assertEqual(client.connection_method, "v1-basic")
        self.assertIn("temperature", devices[0].readings)
        fill = session.requests[3]
        self.assertTrue(fill["url"].endswith("/v1/devices/3442"))
        self.assertEqual(fill["params"], {"IncludeState": "1"})

    def test_temporary_debug_shape_names_only(self):
        # HOME has no maintenance state, so both supplemental
        # lists and the fill are tried; shapes stay names-only.
        session = FakeSession(
            [(200, [copy.deepcopy(HOME)])] * 4
        )
        client, devices = self.fetch(session)
        shape = client.debug_shape
        self.assertEqual(shape["connection_method"], "v2-appsen")
        device_shape = shape["list"]["devices"][0]
        self.assertIn("exps", device_shape["keys"])
        self.assertIn("temperature", device_shape["exps_keys"])
        self.assertIn("slide_expires", device_shape["status_keys"])
        self.assertEqual(len(shape["supplements"]), 2)
        self.assertEqual(len(shape["fills"]), 1)
        text = json.dumps(shape)
        self.assertNotIn("25.000", text)
        self.assertNotIn("hunter2", text)

    def test_failed_fill_keeps_bare_device(self):
        bare = {"id": "3442", "description": "Home Device", "type": "1"}
        session = FakeSession(
            [(401, None), (200, [dict(bare)]), (200, [dict(bare)]),
             (500, None), (200, [dict(bare)])]
        )
        client, devices = self.fetch(session)
        self.assertEqual(len(devices), 1)
        self.assertEqual(devices[0].readings, {})
        self.assertTrue(
            session.requests[3]["url"].endswith("/v1/devices/3442")
        )
        # The 500 pauses supplemental fetching: next poll is the
        # primary list only, no hammering a struggling API.
        asyncio.run(client.async_fetch_devices())
        self.assertEqual(len(session.requests), 5)


class TriStateAndMergeTests(unittest.TestCase):
    """Audit group 1: fetch-merge spine + tri-state parsing.

    Simulated payloads only; no live Seneye account is involved.
    Each test fails on the old first-success-wins / missing-is-off
    behaviour and passes on the merge + tri-state behaviour.
    """

    def fetch(self, session):
        client = api.SeneyeClient(session, "a@b.example", "hunter2")
        return client, asyncio.run(client.async_fetch_devices())

    def test_to_bool_variants_and_garbage_is_none(self):
        for value in (
            True, 1, 2, "1", "2", "2.0", "true", "yes", "on",
            "active", "enabled", " ON ",
        ):
            self.assertIs(api._to_bool(value), True, value)
        for value in (
            False, 0, "0", "false", "no", "off", "inactive",
            "disabled", " OFF ",
        ):
            self.assertIs(api._to_bool(value), False, value)
        for value in (
            None, "", "garbage", "maybe", 3, -1, 0.5,
            float("nan"), float("inf"), [], {},
        ):
            self.assertIsNone(api._to_bool(value), value)

    def test_maintenance_words_and_garbage(self):
        # "on"/"active"/"2" used to read as known-off, defeating
        # the unknown-state double-toggle guard; garbage too.
        for value, expected in (
            ("on", True), ("active", True), ("2", True),
            ("off", False), ("inactive", False), ("0", False),
            ("garbage", None), (None, None),
        ):
            raw = copy.deepcopy(HOME)
            raw["maintenance"] = {"is_active": value}
            device = api.parse_devices([raw])[0]
            self.assertIs(device.maintenance_active, expected, value)

    def test_missing_and_garbage_flags_are_none_not_off(self):
        device = api.parse_devices([{
            "id": "9", "description": "Tank", "type": "1",
            "status": {
                "disconnected": "maybe",
                "out_of_water": "garbage",
                "wrong_slide": "perhaps",
            },
            "exps": {"temperature": {"curr": "25"}},
        }])[0]
        self.assertIsNone(device.disconnected)
        self.assertIsNone(device.out_of_water)
        self.assertIsNone(device.wrong_slide)
        self.assertIsNone(device.status_text)
        self.assertIsNone(device.slide_expired())
        self.assertIsNone(device.slide_problem())
        self.assertIsNone(device.is_stale())

    def test_top_level_and_nested_slide_fields_parsed(self):
        device = api.parse_devices([{
            "id": "9", "description": "Tank", "type": "1",
            "disconnected": "0", "out_of_water": "1",
            "wrong_slide": 0,
            "slide_serial": "topserial",
            "slide_expires": "4102444800",
            "slide_days_left": 12,
            "last_experiment": "1765497600",
            "exps": {"temperature": {"curr": "25"}},
        }])[0]
        self.assertIs(device.disconnected, False)
        self.assertIs(device.out_of_water, True)
        self.assertIs(device.wrong_slide, False)
        self.assertEqual(device.slide_serial, "topserial")
        self.assertEqual(device.slide_expires.year, 2100)
        self.assertEqual(device.slide_days_left_reported, 12)
        self.assertIsNotNone(device.last_experiment)
        self.assertIs(device.slide_expired(), False)
        # Nested slide dict, and garbage in status must not hide
        # a real top-level value.
        device = api.parse_devices([{
            "id": "9", "description": "Tank", "type": "1",
            "status": {"slide_serial": "", "disconnected": "junk"},
            "disconnected": "1",
            "slide": {"serial": "nested", "expires": 4102444800,
                      "days_left": 9},
            "exps": {"temperature": {"curr": "25"}},
        }])[0]
        self.assertIs(device.disconnected, True)
        self.assertEqual(device.slide_serial, "nested")
        self.assertEqual(device.slide_expires.year, 2100)
        self.assertEqual(device.slide_days_left_reported, 9)

    # v2 carries maintenance + temperature; v1 carries the
    # status/slide fields and pH. Neither alone is complete.
    V2_PARTIAL = {
        "id": "1", "description": "Tank", "type": "1",
        "maintenance": {"is_active": "on", "ends": 1765501200},
        "exps": {
            "temperature": {"curr": "25.0"},
            "ph": {"curr": None},
        },
    }
    V1_PARTIAL = {
        "id": "1", "description": "Tank", "type": "1",
        "status": {
            "disconnected": "0", "out_of_water": "0",
            "wrong_slide": 0, "slide_serial": "abc",
            "slide_expires": "4102444800",
            "last_experiment": "1765497600",
        },
        "exps": {
            "temperature": {"curr": "99.0", "avg": "24.5"},
            "ph": {"curr": "8.1"},
            "nh3": {"curr": "0.001"},
            "nh4": {"curr": "14.0"},
            "o2": {"curr": "7.5"},
            "light": {"curr": "12.0"},
        },
    }

    def test_merge_partial_v2_and_v1_field_by_field(self):
        session = FakeSession([
            (200, [copy.deepcopy(self.V2_PARTIAL)]),
            (200, [copy.deepcopy(self.V1_PARTIAL)]),
            # Second poll: the helpful v1 route is used again.
            (200, [copy.deepcopy(self.V2_PARTIAL)]),
            (200, [copy.deepcopy(self.V1_PARTIAL)]),
        ])
        client, devices = self.fetch(session)
        device = devices[0]
        self.assertIs(device.maintenance_active, True)
        self.assertIsNotNone(device.maintenance_ends)
        self.assertIs(device.disconnected, False)
        self.assertEqual(device.slide_serial, "abc")
        self.assertIsNotNone(device.slide_expires)
        self.assertIsNotNone(device.last_experiment)
        # Reported values are never overwritten; missing reading
        # curr/sub-fields are filled from the other route.
        self.assertEqual(device.readings["temperature"].curr, 25.0)
        self.assertEqual(device.readings["temperature"].avg, 24.5)
        self.assertEqual(device.readings["ph"].curr, 8.1)
        # Complete after the merge: no query list, no fill.
        self.assertEqual(len(session.requests), 2)
        asyncio.run(client.async_fetch_devices())
        self.assertEqual(len(session.requests), 4)

    def test_partial_readings_fetch_other_route(self):
        # Temperature only, every status field present: still
        # partial for a Home device, so the other route fills
        # pH/NH3/light instead of first-success-wins.
        primary = copy.deepcopy(self.V1_PARTIAL)
        primary["maintenance"] = {"is_active": False}
        primary["exps"] = {"temperature": {"curr": "25.0"}}
        supplement = copy.deepcopy(primary)
        supplement["exps"] = {
            "temperature": {"curr": "25.0"},
            "ph": {"curr": "8.1"},
            "nh3": {"curr": "0.001"},
            "nh4": {"curr": "14.0"},
            "o2": {"curr": "7.5"},
            "light": {"curr": "12.0"},
        }
        session = FakeSession([
            (200, [primary]),
            (200, [supplement]),
        ])
        _client, devices = self.fetch(session)
        self.assertEqual(devices[0].readings["ph"].curr, 8.1)
        self.assertEqual(devices[0].readings["nh3"].curr, 0.001)
        self.assertEqual(devices[0].readings["light"].curr, 12.0)
        self.assertEqual(len(session.requests), 2)

    def test_merge_adds_device_only_other_route_sees(self):
        other = copy.deepcopy(self.V1_PARTIAL)
        other["id"] = "2"
        other["maintenance"] = {"is_active": False}
        session = FakeSession([
            (200, [copy.deepcopy(self.V2_PARTIAL)]),
            (200, [copy.deepcopy(self.V1_PARTIAL), other]),
        ])
        _client, devices = self.fetch(session)
        self.assertEqual(
            [device.device_id for device in devices], ["1", "2"]
        )

    def test_fill_on_any_missing_field_not_only_zero_readings(self):
        # Readings present, slide fields missing: old code never
        # filled because readings was non-empty.
        primary = copy.deepcopy(self.V1_PARTIAL)
        del primary["status"]["slide_serial"]
        del primary["status"]["slide_expires"]
        primary["maintenance"] = {"is_active": False}
        filled = copy.deepcopy(self.V1_PARTIAL)
        filled["maintenance"] = {"is_active": False}
        session = FakeSession([
            (200, [copy.deepcopy(primary)]),
            (200, [copy.deepcopy(primary)]),
            (200, [copy.deepcopy(primary)]),
            (200, [filled]),
        ])
        _client, devices = self.fetch(session)
        self.assertEqual(devices[0].slide_serial, "abc")
        self.assertTrue(
            session.requests[3]["url"].endswith("/v1/devices/1")
        )

    def test_id_mismatch_fill_never_attaches_other_tank(self):
        other = copy.deepcopy(self.V1_PARTIAL)
        other["id"] = "999"
        session = FakeSession([
            (200, [copy.deepcopy(self.V2_PARTIAL)]),
            (200, [copy.deepcopy(self.V2_PARTIAL)]),
            (200, [copy.deepcopy(self.V2_PARTIAL)]),
            (200, [other]),
        ])
        _client, devices = self.fetch(session)
        self.assertEqual(len(devices), 1)
        device = devices[0]
        self.assertEqual(device.device_id, "1")
        # Nothing from tank 999 landed on tank 1.
        self.assertIsNone(device.disconnected)
        self.assertIsNone(device.slide_serial)
        self.assertIsNone(device.readings["ph"].curr)
        self.assertTrue(
            session.requests[3]["url"].endswith("/v1/devices/1")
        )

    def test_supplemental_429_pauses_and_keeps_primary(self):
        session = FakeSession([
            (200, [copy.deepcopy(self.V2_PARTIAL)]),
            (429, None),
            (200, [copy.deepcopy(self.V2_PARTIAL)]),
        ])
        client, devices = self.fetch(session)
        # Primary data kept, missing fields honestly unknown,
        # and no query/fill hammering after the 429.
        self.assertIs(devices[0].maintenance_active, True)
        self.assertIsNone(devices[0].disconnected)
        self.assertEqual(len(session.requests), 2)
        # Next poll: primary only while supplements are paused.
        asyncio.run(client.async_fetch_devices())
        self.assertEqual(len(session.requests), 3)


class HardeningTests(unittest.TestCase):
    def test_implausible_and_nonfinite_readings_become_none(self):
        raw = copy.deepcopy(HOME)
        raw["exps"]["temperature"]["curr"] = "inf"
        raw["exps"]["ph"]["curr"] = "99"
        raw["exps"]["nh3"]["curr"] = True
        raw["exps"]["light"]["curr"] = "1000"
        device = api.parse_devices([raw])[0]
        self.assertIsNone(device.readings["temperature"].curr)
        self.assertIsNone(device.readings["ph"].curr)
        self.assertIsNone(device.readings["nh3"].curr)
        self.assertIsNone(device.readings["light"].curr)

    def test_extreme_int_and_datetime_do_not_crash(self):
        raw = copy.deepcopy(HOME)
        raw["exps"]["temperature"]["trend"] = "inf"
        raw["status"]["slide_expires"] = "999999999999999999"
        raw["status"]["last_experiment"] = "-999999999999"
        device = api.parse_devices([raw])[0]
        self.assertIsNone(device.readings["temperature"].trend)
        self.assertIsNone(device.slide_expires)
        self.assertIsNone(device.last_experiment)

    def test_duplicate_and_malformed_devices_rejected(self):
        # Group 8B: one malformed/duplicate entry no longer
        # fails every good tank beside it; first entry kept.
        devices = api.parse_devices(
            [copy.deepcopy(HOME), copy.deepcopy(HOME)]
        )
        self.assertEqual([d.device_id for d in devices], ["3442"])
        devices = api.parse_devices(
            [copy.deepcopy(HOME), {"no_id": True}]
        )
        self.assertEqual([d.device_id for d in devices], ["3442"])
        # Nothing usable at all is still an invalid response.
        with self.assertRaises(api.SeneyeInvalidResponseError):
            api.parse_devices([{"id": True}])
        with self.assertRaises(api.SeneyeInvalidResponseError):
            api.parse_devices([{"id": ""}])

    def test_advises_bounded_to_scalars(self):
        raw = copy.deepcopy(HOME)
        raw["exps"]["temperature"]["advises"] = [
            {"nested": "x"}, ["y"], "z" * 500, 1, True, None,
        ] + ["extra"] * 20
        advises = api.parse_devices([raw])[0].readings["temperature"].advises
        self.assertLessEqual(len(advises), 10)
        self.assertTrue(all(not isinstance(item, (dict, list)) for item in advises))
        self.assertLessEqual(max(len(str(item)) for item in advises), 200)

    def test_slide_reported_zero_and_partial_day(self):
        raw = copy.deepcopy(HOME)
        raw["status"].pop("slide_expires")
        raw["status"]["slide_days_left"] = 0
        device = api.parse_devices([raw])[0]
        self.assertTrue(device.slide_expired())
        self.assertTrue(device.slide_problem())
        raw = copy.deepcopy(HOME)
        device = api.parse_devices([raw])[0]
        now = datetime(2099, 12, 31, 1, tzinfo=timezone.utc)
        self.assertEqual(device.slide_days_left(now=now), 1)

    def test_stale_reading_detection(self):
        device = api.parse_devices([copy.deepcopy(HOME)])[0]
        fresh = datetime(2025, 12, 12, 1, tzinfo=timezone.utc)
        stale = datetime(2025, 12, 12, 5, tzinfo=timezone.utc)
        # Fixture last_experiment is 2025-12-12 00:00 UTC.
        self.assertFalse(device.is_stale(now=fresh))
        self.assertTrue(device.is_stale(now=stale))

    def test_scrub_encoded_case_and_bare_basic_token(self):
        token = base64.b64encode(b"a@b.example:hunter2").decode()
        text = (
            "A%40B.EXAMPLE hunter%32 HUNTER2 "
            f"Basic {token} {token} "
            "https://a%40b.example:hunter2@api.seneye.com/v1/devices"
        )
        scrubbed = api.scrub_secrets(text, "a@b.example", "hunter2")
        self.assertNotIn("hunter", scrubbed.lower())
        self.assertNotIn(token, scrubbed)
        self.assertNotIn("a%40b", scrubbed.lower())


    def test_too_many_devices_rejected(self):
        # Group 8B: over-long lists truncate (logged), the
        # first MAX_DEVICES tanks still work.
        payload = [{"id": str(index)} for index in range(api.MAX_DEVICES + 1)]
        devices = api.parse_devices(payload)
        self.assertEqual(len(devices), api.MAX_DEVICES)

    def test_future_last_experiment_is_stale(self):
        device = api.SeneyeDevice(
            device_id="1", description="Tank", type_code="1",
            last_experiment=datetime(2100, 1, 1, tzinfo=timezone.utc),
        )
        self.assertTrue(
            device.is_stale(now=datetime(2026, 1, 1, tzinfo=timezone.utc))
        )

    def test_scrub_upper_email_token_and_unicode_password(self):
        token = base64.b64encode("A@B.EXAMPLE:pässword".encode()).decode()
        scrubbed = api.scrub_secrets(
            f"{token} p%C3%A4ss%77ord", "a@b.example", "pässword"
        )
        self.assertNotIn(token, scrubbed)
        self.assertNotIn("ss%77ord", scrubbed)
        self.assertNotIn("p%C3%A4", scrubbed)

    def test_mixed_empty_auth_precedence_is_no_devices(self):
        # Group 8B: an auth rejection beats an empty list —
        # a wrong password must not look like a zero-tank
        # account.
        session = FakeSession([(401, None), (200, []), (401, None)])
        client = api.SeneyeClient(session, "a@b.example", "hunter2")
        with self.assertRaises(api.SeneyeAuthError):
            asyncio.run(client.async_fetch_devices())


class RecoveryTests(unittest.TestCase):
    def remembered_client(self, answers):
        session = FakeSession(answers)
        client = api.SeneyeClient(session, "a@b.example", "hunter2")
        client.attempt = ("v2", "basic")
        return session, client

    def test_remembered_auth_failure_recovers_via_fallback(self):
        session, client = self.remembered_client(
            [(401, None), (200, [copy.deepcopy(HOME)]),
             (200, [copy.deepcopy(HOME)]),
             (200, [copy.deepcopy(HOME)])]
        )
        devices = asyncio.run(client.async_fetch_devices())
        self.assertEqual(len(devices), 1)
        self.assertEqual(client.connection_method, "v1-basic")
        self.assertTrue(all(not r["allow_redirects"] for r in session.requests))

    def test_remembered_empty_recovers_via_fallback(self):
        _session, client = self.remembered_client(
            [(200, []), (200, [copy.deepcopy(HOME)]),
             (200, [copy.deepcopy(HOME)]),
             (200, [copy.deepcopy(HOME)])]
        )
        self.assertEqual(len(asyncio.run(client.async_fetch_devices())), 1)
        self.assertEqual(client.connection_method, "v1-basic")

    def test_remembered_invalid_recovers_via_fallback(self):
        _session, client = self.remembered_client(
            [(200, {"nope": True}), (200, [copy.deepcopy(HOME)]),
             (200, [copy.deepcopy(HOME)]),
             (200, [copy.deepcopy(HOME)])]
        )
        self.assertEqual(len(asyncio.run(client.async_fetch_devices())), 1)

    def test_remembered_all_empty_raises_no_devices(self):
        _session, client = self.remembered_client(
            [(200, []), (200, []), (200, [])]
        )
        with self.assertRaises(api.SeneyeNoDevicesError):
            asyncio.run(client.async_fetch_devices())

    def test_redirect_not_followed_or_fallback(self):
        session, client = self.remembered_client([(302, None)])
        with self.assertRaises(api.SeneyeConnectionError):
            asyncio.run(client.async_fetch_devices())
        self.assertEqual(len(session.requests), 1)
        self.assertFalse(session.requests[0]["allow_redirects"])

    def test_oversized_body_rejected_without_fallback(self):
        body = b"x" * (api.MAX_RESPONSE_BYTES + 1)
        session, client = self.remembered_client([(200, body)])
        with self.assertRaises(api.SeneyeInvalidResponseError):
            asyncio.run(client.async_fetch_devices())
        self.assertEqual(len(session.requests), 1)


class OtherDeviceTests(unittest.TestCase):
    """Any other Seneye device on the account still shows up."""

    def test_unknown_type_and_readings_kept(self):
        device = api.parse_devices([{
            "id": "999",
            "description": "Commercial Tank",
            "type": "9",
            "status": {"disconnected": "0", "leak": "0", "firmware": "v6"},
            "exps": {
                "temperature": {"curr": "24.5"},
                "salinity": {"curr": "35.1", "avg": "35.0"},
                "co2": {"curr": "12"},
                "bad key!": {"curr": "1"},
                "nested": {"curr": {"x": 1}},
            },
        }])[0]
        self.assertEqual(device.model, "Seneye (type 9)")
        self.assertEqual(device.readings["salinity"].curr, 35.1)
        self.assertEqual(device.readings["co2"].curr, 12.0)
        self.assertNotIn("bad key!", device.readings)
        self.assertNotIn("nested", device.readings)
        self.assertEqual(device.extra_status["leak"], 0.0)
        self.assertEqual(device.extra_status["firmware"], "v6")

    def test_named_types(self):
        for type_code, model in (
            ("node", "Seneye (type node)"),
            ("1", "Seneye Home"),
            ("", "Seneye"),
        ):
            device = api.parse_devices(
                [{"id": "1", "type": type_code, "status": {}, "exps": {}}]
            )[0]
            self.assertEqual(device.model, model)


class WriteTests(unittest.TestCase):
    """Slide activation + maintenance toggle, as the app sends them."""

    def client(self, answers):
        session = FakeSession(answers)
        return session, api.SeneyeClient(session, "a@b.example", "hunter2")

    def test_activate_slide_posts_serial_with_app_headers(self):
        session, client = self.client(
            [(200, {"expires": 4102444800, "code": "newserial"})]
        )
        result = asyncio.run(client.async_activate_slide("555", "  CODE123 "))
        request = session.requests[0]
        self.assertEqual(
            request["url"], "https://api.seneye.com/v2/sud/555/slide"
        )
        self.assertEqual(json.loads(request["data"]), {"serial": "CODE123"})
        token = base64.b64encode(b"a@b.example:hunter2").decode()
        self.assertEqual(
            request["headers"]["Authorization"], f"appsen {token}"
        )
        self.assertEqual(
            request["headers"]["Accept"], "application/seneye"
        )
        self.assertFalse(request["allow_redirects"])
        self.assertEqual(result.slide_serial, "newserial")
        self.assertEqual(result.slide_expires.year, 2100)

    def test_activate_slide_error_messages_and_no_code_echo(self):
        for status, fragment in (
            (400, "not recognised"),
            (405, "does not exist"),
            (406, "already registered"),
            (429, "not available"),
        ):
            answers = [(status, {"x": "SECRETCODE"})] * (
                11 if status == 405 else 1)
            _session, client = self.client(answers)
            with self.assertRaises(api.SeneyeWriteError) as caught:
                asyncio.run(client.async_activate_slide("555", "SECRETCODE"))
            self.assertIn(fragment, str(caught.exception))
            self.assertNotIn("SECRETCODE", str(caught.exception))
            self.assertEqual(caught.exception.status, status)

    def test_activate_slide_rejects_empty_code_without_request(self):
        session, client = self.client([])
        with self.assertRaises(api.SeneyeWriteError):
            asyncio.run(client.async_activate_slide("555", "   "))
        self.assertEqual(session.requests, [])

    def test_toggle_maintenance_posts_no_body_and_parses_a_e(self):
        session, client = self.client([(200, {"a": True, "e": 1765501200})])
        result = asyncio.run(client.async_toggle_maintenance("555"))
        request = session.requests[0]
        self.assertEqual(
            request["url"],
            "https://api.seneye.com/v2/sud/555/maintenance",
        )
        self.assertIsNone(request["data"])
        self.assertTrue(result.active)
        self.assertIsNotNone(result.ends)

    def test_toggle_maintenance_missing_state_is_error(self):
        # Reporter 2027-01-02: HTTP 200, no state in the
        # answer, none in the poll either. Accepted and
        # unreported, never raised as a failure.
        _session, client = self.client([(200, {})])
        result = asyncio.run(
            client.async_toggle_maintenance("555"))
        self.assertIsNone(result.active)
        self.assertFalse(result.reported)

    def test_write_auth_rejection(self):
        # Every route/login form rejected (v0.5.55 chain).
        session, client = self.client(
            [(401, None)] * 10 + [(403, None)])
        with self.assertRaises(api.SeneyeWriteError) as caught:
            asyncio.run(client.async_toggle_maintenance("555"))
        self.assertEqual(len(session.requests), 11)
        self.assertIn("HTTP 403", str(caught.exception))
        self.assertIn("not the problem", str(caught.exception))

    def test_appsen_token_scrubbed(self):
        token = base64.b64encode(b"a@b.example:hunter2").decode()
        scrubbed = api.scrub_secrets(
            f"Authorization: appsen {token}", "a@b.example", "hunter2"
        )
        self.assertNotIn(token, scrubbed)


if __name__ == "__main__":
    unittest.main()
