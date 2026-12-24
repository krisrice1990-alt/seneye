"""Offline tests for the seneye.me spectrum client (web.py).

Fixture shapes come from the live evidence (2026-12-22): SAML
login form, dashboard shell with #p=<board> fragments, board
init widget list, widget-rest points {x,y,r,g,b} and Kelvin
{x,y,c}. Values are invented. No live login ever happens here.
"""

import asyncio
import json
import time
import unittest
from datetime import datetime, timedelta, timezone

try:
    from tests._load import load
except ImportError:  # direct run / discover -s tests
    from _load import load

api = load("api")
web = load("web")

# Shell board anchors carry the tank name (identity).
SHELL = (
    "<html><body><div id='app'></div>"
    "<a href='#p=111'>Reef 6 Foot</a><a href='#p=222'>Home Tank</a>"
    "<script>var u='dashboard/board/init';</script></body></html>"
)
NOW = int(time.time())
LOGIN_FORM = (
    "<html><form method='post' "
    "action='https://accounts.seneye.com/module.php/core/"
    "loginuserpass.php'>"
    "<input type='hidden' name='AuthState' value='state-1'>"
    # Live form (2026-12-22): username is type=email.
    "<input type='email' name='username'>"
    "<input type='password' name='password'>"
    "</form></html>"
)
SAML_FORM = (
    "<html><form method='post' "
    "action='https://www.seneye.me/accounts/module.php/saml/sp/"
    "saml2-acs.php/default-sp'>"
    "<input type='hidden' name='SAMLResponse' value='assertion'>"
    "<input type='hidden' name='RelayState' value='relay'>"
    "</form></html>"
)
BOARD_INIT = json.dumps(
    [
        {"entity_id": 10, "title": "PAR", "period": "t"},
        {"entity_id": 11, "title": "LUX", "period": "t"},
        {"entity_id": 12, "title": "Kelvin", "period": "t"},
        {"entity_id": 13, "title": "Temperature", "period": "t"},
    ]
)
PAR_POINTS = json.dumps(
    {
        "d": [
            {"x": NOW - 1800, "y": 0, "r": 0, "g": 100, "b": 100},
            {"x": NOW - 60, "y": 42, "r": 50, "g": 85, "b": 100},
        ],
        "o": {},
        "e": {},
        "a": {},
    }
)
KELVIN_POINTS = json.dumps(
    {"d": [{"x": NOW - 60, "y": 11333, "c": "c5d6ff"}]}
)
# LUX widget carries its own r/g/b, distinct from PAR's.
LUX_POINTS = json.dumps(
    {"d": [{"x": NOW - 60, "y": 900, "r": 20, "g": 40, "b": 60}]}
)


class FakeResponse:
    def __init__(self, status, url, body, headers=None):
        self.status = status
        self.url = url
        self._body = body
        self.headers = headers or {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def text(self):
        return self._body


class FakeSession:
    """Scripted seneye.me: login -> SAML -> shell -> widgets."""

    def __init__(self, *, fail_widgets=False):
        self.calls = []
        self.fail_widgets = fail_widgets
        self.closed = False

    def get(self, url, **kwargs):
        self.calls.append(("GET", url, None))
        if url.endswith("/login"):
            return FakeResponse(
                302,
                url,
                "",
                headers={
                    "Location": "https://accounts.seneye.com/"
                    "module.php/core/loginuserpass.php"
                },
            )
        if "loginuserpass" in url:
            return FakeResponse(200, url, LOGIN_FORM)
        if url == "https://www.seneye.me/tester/":
            return FakeResponse(200, url, SHELL)
        if "dashboard/board/init" in url:
            if "p=111" in url:
                return FakeResponse(200, url, BOARD_INIT)
            return FakeResponse(200, url, "[]")
        if "dashboard/widget/rest" in url:
            if self.fail_widgets:
                return FakeResponse(403, url, "forbidden")
            if "id=12" in url:
                return FakeResponse(200, url, KELVIN_POINTS)
            if "id=11" in url:
                return FakeResponse(200, url, LUX_POINTS)
            return FakeResponse(200, url, PAR_POINTS)
        return FakeResponse(404, url, "nope")

    def post(self, url, data=None, **kwargs):
        self.calls.append(("POST", url, dict(data or {})))
        if "loginuserpass" in url:
            assert data["username"] == "a@b.example"
            assert data["password"] == "hunter2"
            assert data["AuthState"] == "state-1"
            return FakeResponse(200, url, SAML_FORM)
        if "saml2-acs" in url:
            assert data["SAMLResponse"] == "assertion"
            return FakeResponse(
                302,
                url,
                "",
                headers={"Location": "https://www.seneye.me/tester/"},
            )
        return FakeResponse(404, url, "nope")

    async def close(self):
        self.closed = True


DEVICES = [
    {
        "device_id": "1",
        "name": "Reef 6 Foot",
        "model": "Seneye Reef",
        "type_code": "3",
    }
]


class WebParsingTests(unittest.TestCase):
    def test_form_and_username_parsing(self):
        forms = web.parse_forms(LOGIN_FORM)
        self.assertEqual(len(forms), 1)
        self.assertEqual(forms[0]["types"]["password"], "password")
        self.assertEqual(forms[0]["inputs"]["AuthState"], "state-1")
        self.assertEqual(
            web.username_from_url("https://www.seneye.me/tester/"),
            "tester",
        )
        self.assertIsNone(
            web.username_from_url("https://www.seneye.me/login")
        )
        self.assertIsNone(
            web.username_from_url("https://evil.example/tester/")
        )

    def test_board_ids_and_widgets(self):
        self.assertEqual(web.parse_board_ids(SHELL), ["111", "222"])
        widgets = web.parse_board_widgets(json.loads(BOARD_INIT))
        kinds = {w.entity_id: w.kind for w in widgets}
        self.assertEqual(
            kinds,
            {"10": "par", "11": "lux", "12": "kelvin", "13": None},
        )
        self.assertEqual(web.classify_widget("PAR"), "par")
        self.assertIsNone(web.classify_widget("Temperature"))

    def test_spectrum_and_kelvin_points_latest(self):
        reading = web.parse_spectrum_point(
            json.loads(PAR_POINTS), "par"
        )
        self.assertEqual(
            (reading.red, reading.green, reading.blue),
            (50, 85, 100),
        )
        self.assertEqual(reading.source_value, 42)
        kelvin, colour, kelvin_at = web.parse_kelvin_point(
            json.loads(KELVIN_POINTS)
        )
        self.assertEqual(kelvin, 11333)
        self.assertEqual(colour, "#c5d6ff")
        self.assertIsNotNone(kelvin_at)
        self.assertIsNone(web.parse_spectrum_point({"d": []}, "par"))

    def test_assign_boards_identity_only_never_guesses(self):
        reading = web.SpectrumReading(
            red=50, green=85, blue=100,
            source="par", source_value=42,
        )
        devices = DEVICES + [
            {"device_id": "2", "name": "Other", "type_code": "3"}
        ]
        # Exact value match alone never assigns: two tanks
        # under the same light match each other's values.
        board = web._Board(board_id="111")
        self.assertEqual(
            web.assign_boards([(board, reading)], devices), {}
        )
        # One tank, one board, no identity: still no blind
        # assignment (the board could be another device).
        self.assertEqual(
            web.assign_boards([(board, reading)], DEVICES), {}
        )
        # Shell tank name exactly matching one device assigns.
        named = web._Board(board_id="111", name="Reef 6 Foot")
        assigned = web.assign_boards([(named, reading)], devices)
        self.assertEqual(list(assigned), ["1"])
        # Board id equal to a device id assigns.
        by_id = web._Board(board_id="2")
        assigned = web.assign_boards([(by_id, reading)], devices)
        self.assertEqual(list(assigned), ["2"])
        # Explicit identity field on a widget assigns.
        widget = web._Widget(
            entity_id="10", title="PAR", kind="par",
            identity_ids={"2"},
        )
        hinted = web._Board(board_id="999", widgets=[widget])
        assigned = web.assign_boards([(hinted, reading)], devices)
        self.assertEqual(list(assigned), ["2"])
        # A generic widget "name" is its title, not identity:
        # a tank named PAR must not claim every PAR widget.
        widgets = web.parse_board_widgets(
            [{"entity_id": 10, "title": "PAR", "name": "PAR"}]
        )
        self.assertEqual(widgets[0].identity_names, set())
        par_tank = [{"device_id": "9", "name": "PAR"}]
        board = web._Board(board_id="111", widgets=widgets)
        self.assertEqual(
            web.assign_boards([(board, reading)], par_tank), {}
        )

    def test_assign_boards_ambiguous_identity_unassigned(self):
        reading = web.SpectrumReading(
            red=1, green=2, blue=3, source="lux", source_value=10
        )
        # Duplicate tank names: a name match is ambiguous.
        twins = [
            {"device_id": "1", "name": "Tank"},
            {"device_id": "2", "name": "Tank"},
        ]
        named = web._Board(board_id="111", name="Tank")
        self.assertEqual(
            web.assign_boards([(named, reading)], twins), {}
        )
        # Two boards claiming one tank by name: neither wins.
        devices = DEVICES
        boards = [
            (web._Board(board_id="111", name="Reef 6 Foot"), reading),
            (web._Board(board_id="222", name="Reef 6 Foot"), reading),
        ]
        self.assertEqual(web.assign_boards(boards, devices), {})
        # Id and name identity pointing at different tanks
        # is ambiguous: neither gets the spectrum.
        conflict = web._Board(
            board_id="2", name="Reef 6 Foot"
        )
        devices2 = DEVICES + [
            {"device_id": "2", "name": "Other", "type_code": "3"}
        ]
        self.assertEqual(
            web.assign_boards([(conflict, reading)], devices2), {}
        )
        # An id claim beats a name claim for the same tank.
        boards = [
            (web._Board(board_id="1"), reading),
            (web._Board(board_id="222", name="Reef 6 Foot"), reading),
        ]
        assigned = web.assign_boards(boards, devices)
        self.assertEqual(list(assigned), ["1"])
        self.assertIs(assigned["1"], reading)

    def test_assign_boards_model_sets(self):
        # Home/Pond: Lux spectrum only. Both widgets -> the
        # Lux point is the one spectrum; PAR-only -> nothing.
        both = web.SpectrumReading(
            red=50, green=85, blue=100, source="par",
            lux_reading=web.SpectrumReading(
                red=20, green=40, blue=60, source="lux"
            ),
        )
        home = [{
            "device_id": "1", "name": "Home Tank", "type_code": "1",
        }]
        board = web._Board(board_id="111", name="Home Tank")
        assigned = web.assign_boards([(board, both)], home)
        self.assertEqual(assigned["1"].source, "lux")
        self.assertEqual(
            (assigned["1"].red, assigned["1"].green,
             assigned["1"].blue),
            (20, 40, 60),
        )
        self.assertIsNone(assigned["1"].lux_reading)
        par_only = web.SpectrumReading(
            red=50, green=85, blue=100, source="par"
        )
        self.assertEqual(
            web.assign_boards([(board, par_only)], home), {}
        )
        # Reef keeps PAR primary + distinct Lux beside it.
        assigned = web.assign_boards(
            [(web._Board(board_id="111", name="Reef 6 Foot"), both)],
            DEVICES,
        )
        self.assertEqual(assigned["1"].source, "par")
        self.assertEqual(assigned["1"].lux_reading.source, "lux")

    def test_shell_board_names(self):
        self.assertEqual(
            web.parse_shell_boards(SHELL),
            [("111", "Reef 6 Foot"), ("222", "Home Tank")],
        )
        # No anchor text: id with no name, never a guessed one.
        self.assertEqual(
            web.parse_shell_boards("<a href='#p=111'></a>"),
            [("111", None)],
        )

    def test_spectrum_point_fresh_partial_exact(self):
        now = datetime.now(timezone.utc)
        epoch = int(now.timestamp())
        # Partial channels: reported ones show, missing is None.
        reading = web.parse_spectrum_point(
            {"d": [{"x": epoch, "y": 10, "r": 50.6, "b": 120}]},
            "lux", now=now,
        )
        self.assertEqual(reading.source, "lux")
        self.assertEqual(reading.red, 50.6)  # exact, unrounded
        self.assertIsNone(reading.green)  # not reported
        self.assertEqual(reading.blue, 120)  # >100 as reported
        # Stale, undated and far-future points are not current.
        for point in (
            {"x": epoch - 3 * 3600, "r": 1, "g": 2, "b": 3},
            {"r": 1, "g": 2, "b": 3},
            {"x": epoch + 3600, "r": 1, "g": 2, "b": 3},
        ):
            self.assertIsNone(
                web.parse_spectrum_point(
                    {"d": [point]}, "par", now=now
                ),
                point,
            )
        # A future point does not hide an older fresh point.
        reading = web.parse_spectrum_point(
            {"d": [
                {"x": epoch + 3600, "r": 9, "g": 9, "b": 9},
                {"x": epoch - 60, "r": 1, "g": 2, "b": 3},
            ]},
            "par", now=now,
        )
        self.assertEqual(reading.red, 1)
        # Kelvin obeys the same freshness window.
        kelvin, colour, _at = web.parse_kelvin_point(
            {"d": [{"x": epoch - 3 * 3600, "y": 6500,
                    "c": "ffffff"}]},
            now=now,
        )
        self.assertEqual((kelvin, colour), (None, None))
        # Freshness helper: undated is never fresh.
        self.assertFalse(web.spectrum_is_fresh(
            web.SpectrumReading(red=1, green=2, blue=3), now
        ))
        self.assertTrue(web.spectrum_is_fresh(
            web.SpectrumReading(
                red=1, green=2, blue=3,
                measured_at=now - timedelta(minutes=30),
            ),
            now,
        ))

    def test_spectrum_svg_curve_blue_green_red(self):
        # Tester R50 G100 B83, then: "move back to the
        # spectrum curve style. Start with blue, then green,
        # then red. Have the points moving up and down
        # depending on their percentage." Curve through the
        # three reported points in B/G/R order, exact %,
        # no reference overlay, no nm axis.
        for source in ("par", "lux"):
            text = web.spectrum_svg(
                web.SpectrumReading(
                    red=50, green=100, blue=83, source=source
                ),
                "Tank <b>spectrum</b>",
            ).decode()
            self.assertIn("<svg", text)
            self.assertIn(">R 50%</text>", text)
            self.assertIn(">G 100%</text>", text)
            self.assertIn(">B 83%</text>", text)
            # Blue first, then green, then red.
            self.assertLess(
                text.index(">B 83%"), text.index(">G 100%")
            )
            self.assertLess(
                text.index(">G 100%"), text.index(">R 50%")
            )
            self.assertIn(
                "curve connects those three reported points",
                text,
            )
            self.assertIn(
                "not a measured wavelength spectrum", text
            )
            self.assertIn("<path", text)  # the curve itself
            self.assertNotIn("polyline", text)
            self.assertNotIn("reference overlay", text.lower())
            self.assertNotIn("#e8e8e8", text)
            self.assertNotIn("stroke-dasharray", text)
            self.assertIn("seneye-spectrum-gradient", text)
            self.assertNotIn("<rect x=", text.replace(
                '<rect width="640"', ""))
            for nm in ("400", "450", "550", "660", "700", "nm"):
                self.assertNotIn(f">{nm}</text>", text)
            self.assertNotIn("<b>spectrum</b>", text)
        # Point heights are the exact percentages: plot
        # top=52, bottom=266 (height 320, two-line colour/nm
        # axis labels), so 100% sits at cy=52, 0% at cy=266.
        text = web.spectrum_svg(
            web.SpectrumReading(red=50, green=100, blue=0)
        ).decode()
        self.assertIn('cy="266.0"', text)
        self.assertIn('cy="52.0"', text)
        self.assertIn('cy="266.0"', text)
        # Lights off: all zero is real reported data, flat
        # coloured curve at 0, no white dashed line.
        zero = web.spectrum_svg(
            web.SpectrumReading(red=0, green=0, blue=0)
        ).decode()
        self.assertIn(">B 0%</text>", zero)
        self.assertIn(">G 0%</text>", zero)
        self.assertIn(">R 0%</text>", zero)
        # Three channel points plus the two edge anchors,
        # all flat at 0.
        self.assertEqual(zero.count('cy="266.0"'), 5)
        self.assertNotIn("#e8e8e8", zero)
        self.assertNotIn("stroke-dasharray", zero)
        # Exact numbers: 50.6 labels 50.6 (never rounded to
        # 51); >100 rescales the axis so bar and label agree;
        # a missing channel shows as not reported beside the
        # real channels, with no curve segment across it.
        text = web.spectrum_svg(
            web.SpectrumReading(
                red=50.6, green=None, blue=120, source="lux",
                measured_at=datetime.now(timezone.utc),
            ),
            "Lux spectrum",
        ).decode()
        self.assertIn(">R 50.6%</text>", text)
        self.assertIn(">B 120%</text>", text)
        self.assertIn(">G not reported</text>", text)
        self.assertIn(">120</text>", text)  # rescaled axis
        self.assertIn("measured ", text)
        # Full repr: more than 10 significant digits survive
        # in label and axis (a .10g format rounded them).
        red = 12.345678901234567
        blue = 100.12345678901234
        text = web.spectrum_svg(
            web.SpectrumReading(
                red=red, green=50.0, blue=blue, source="par",
            ),
            "PAR spectrum",
        ).decode()
        self.assertIn(f">R {red!r}%</text>", text)
        self.assertIn(f">B {blue!r}%</text>", text)
        self.assertIn(f">{blue!r}</text>", text)
        self.assertIn(">G 50%</text>", text)

    def test_spectrum_svg_anchors_and_shade(self):
        # Anchors at the extremities sit at 0: left x=48,
        # right x=624, both cy = py(0) = 266.0, shaded.
        # Extreme anchors coloured per spectrum position:
        # violet 400 nm end, deep red 700 nm end; x-axis
        # colour word over representative nm.
        text = web.spectrum_svg(
            web.SpectrumReading(red=50, green=100, blue=83)
        ).decode()
        self.assertEqual(text.count('class="spectrum-anchor"'), 2)
        self.assertIn(
            '<circle class="spectrum-anchor" cx="48.0" '
            'cy="266.0"', text)
        self.assertIn(
            '<circle class="spectrum-anchor" cx="624.0" '
            'cy="266.0"', text)
        self.assertIn('fill="#7e57c2"', text)
        self.assertIn('fill="#b71c1c"', text)
        for word, nm in (("Blue", "450 nm"), ("Green", "530 nm"),
                         ("Red", "660 nm")):
            self.assertIn(f">{word}</text>", text)
            self.assertIn(f">{nm}</text>", text)
        self.assertEqual(text.count('class="spectrum-shade"'), 1)
        self.assertIn(
            'fill="url(#seneye-spectrum-gradient)" '
            'fill-opacity="0.28"', text)
        self.assertIn(
            "edges anchor at 0; points at representative "
            "wavelengths (blue 450 nm, green 530 nm, "
            "red 660 nm), not a measured wavelength "
            "spectrum", text)
        # Missing blue: no left anchor or segment, right
        # anchor stays; caption names only the right edge.
        text = web.spectrum_svg(
            web.SpectrumReading(red=50, green=100, blue=None)
        ).decode()
        self.assertEqual(text.count('class="spectrum-anchor"'), 1)
        self.assertNotIn('cx="48.0"', text)
        self.assertIn('cx="624.0"', text)
        self.assertIn("right edge anchors at 0", text)
        self.assertNotIn("left edge anchors", text)
        # Missing red: mirror image.
        text = web.spectrum_svg(
            web.SpectrumReading(red=None, green=100, blue=83)
        ).decode()
        self.assertEqual(text.count('class="spectrum-anchor"'), 1)
        self.assertIn('cx="48.0"', text)
        self.assertNotIn('cx="624.0"', text)
        self.assertIn("left edge anchors at 0", text)
        # Missing green: both anchors, two shaded runs, no
        # segment across the missing channel.
        text = web.spectrum_svg(
            web.SpectrumReading(red=50, green=None, blue=83)
        ).decode()
        self.assertEqual(text.count('class="spectrum-anchor"'), 2)
        self.assertEqual(text.count('class="spectrum-shade"'), 2)
        self.assertIn("no curve across the missing channel", text)
        # Lights off: flat at 0 with both anchors and shade.
        zero = web.spectrum_svg(
            web.SpectrumReading(red=0, green=0, blue=0)
        ).decode()
        self.assertEqual(zero.count('class="spectrum-anchor"'), 2)
        self.assertIn(
            '<circle class="spectrum-anchor" cx="48.0" '
            'cy="266.0"', zero)
        self.assertIn(
            '<circle class="spectrum-anchor" cx="624.0" '
            'cy="266.0"', zero)
        self.assertEqual(zero.count('class="spectrum-shade"'), 1)
        # Green only: no anchor, no shade, no invented curve.
        text = web.spectrum_svg(
            web.SpectrumReading(red=None, green=40, blue=None)
        ).decode()
        self.assertNotIn("spectrum-anchor", text)
        self.assertNotIn("spectrum-shade", text)
        self.assertIn("only the one reported point is shown", text)

class WebClientTests(unittest.TestCase):
    def test_saml_login_and_fetch(self):
        session = FakeSession()
        client = web.SeneyeWebClient(
            session, "a@b.example", "hunter2"
        )
        result = asyncio.run(client.async_fetch_spectrum(DEVICES))
        reading = result["1"]
        self.assertEqual(
            (reading.red, reading.green, reading.blue),
            (50, 85, 100),
        )
        self.assertEqual(reading.source, "par")
        # Distinct LUX widget spectrum rides along, not merged.
        self.assertIsNotNone(reading.lux_reading)
        self.assertEqual(
            (
                reading.lux_reading.red,
                reading.lux_reading.green,
                reading.lux_reading.blue,
            ),
            (20, 40, 60),
        )
        self.assertEqual(reading.lux_reading.source, "lux")
        self.assertEqual(reading.lux_reading.source_value, 900)
        self.assertEqual(reading.kelvin_colour, "#c5d6ff")
        posts = [c for c in session.calls if c[0] == "POST"]
        self.assertEqual(len(posts), 2)  # login + SAML ACS
        # Second fetch reuses session + discovery: no new login.
        asyncio.run(client.async_fetch_spectrum(DEVICES))
        posts = [c for c in session.calls if c[0] == "POST"]
        self.assertEqual(len(posts), 2)

    def test_lux_only_board_no_duplicate_lux_reading(self):
        # Board with only a LUX widget: it stays the primary
        # spectrum and lux_reading is None — no fake duplicate.
        class LuxOnlySession(FakeSession):
            def get(self, url, **kwargs):
                if "dashboard/board/init" in url and "p=111" in url:
                    self.calls.append(("GET", url, None))
                    return FakeResponse(
                        200,
                        url,
                        json.dumps(
                            [{"entity_id": 11, "title": "LUX"}]
                        ),
                    )
                return super().get(url, **kwargs)

        client = web.SeneyeWebClient(
            LuxOnlySession(), "a@b.example", "hunter2"
        )
        reading = asyncio.run(
            client.async_fetch_spectrum(DEVICES)
        )["1"]
        self.assertEqual(reading.source, "lux")
        self.assertEqual(
            (reading.red, reading.green, reading.blue),
            (20, 40, 60),
        )
        self.assertIsNone(reading.lux_reading)

    def test_par_widget_failure_still_gets_lux(self):
        # One widget failing must not lose the other.
        class ParFailsSession(FakeSession):
            def get(self, url, **kwargs):
                if "dashboard/widget/rest" in url and "id=10" in url:
                    self.calls.append(("GET", url, None))
                    return FakeResponse(500, url, "boom")
                return super().get(url, **kwargs)

        client = web.SeneyeWebClient(
            ParFailsSession(), "a@b.example", "hunter2"
        )
        reading = asyncio.run(
            client.async_fetch_spectrum(DEVICES)
        )["1"]
        self.assertEqual(reading.source, "lux")
        self.assertIsNone(reading.lux_reading)

    def test_lux_reading_never_assigned_by_value(self):
        # The distinct LUX value matching a tank is not
        # identity evidence; only the board name assigns, and
        # then PAR and Lux stay separate, each from its widget.
        reading = web.SpectrumReading(
            red=50, green=85, blue=100,
            source="par", source_value=999,
            lux_reading=web.SpectrumReading(
                red=20, green=40, blue=60,
                source="lux", source_value=900,
            ),
        )
        devices = DEVICES + [
            {"device_id": "2", "name": "Other", "type_code": "3"}
        ]
        self.assertEqual(
            web.assign_boards(
                [(web._Board(board_id="111"), reading)], devices
            ),
            {},
        )
        assigned = web.assign_boards(
            [(web._Board(board_id="111", name="Reef 6 Foot"),
              reading)],
            devices,
        )
        self.assertEqual(list(assigned), ["1"])
        self.assertEqual(assigned["1"].red, 50)
        self.assertEqual(assigned["1"].lux_reading.red, 20)

    def test_partial_assignment_rediscovery_finds_missing_tank(self):
        # Re-audit B6: one tank assigned, another eligible
        # tank unassigned (discovery cache predates it)
        # must rediscover, not strand it for the 6h TTL.
        class GrowingShellSession(FakeSession):
            def __init__(self):
                super().__init__()
                self.shell_fetches = 0

            def get(self, url, **kwargs):
                if url == "https://www.seneye.me/tester/":
                    self.calls.append(("GET", url, None))
                    self.shell_fetches += 1
                    if self.shell_fetches == 1:
                        return FakeResponse(
                            200, url,
                            "<a href='#p=111'>Reef 6 Foot</a>",
                        )
                    return FakeResponse(200, url, SHELL)
                if "dashboard/board/init" in url:
                    self.calls.append(("GET", url, None))
                    return FakeResponse(200, url, BOARD_INIT)
                return super().get(url, **kwargs)

        devices = DEVICES + [{
            "device_id": "2",
            "name": "Home Tank",
            "model": "Seneye Home",
            "type_code": "1",
        }]
        session = GrowingShellSession()
        client = web.SeneyeWebClient(
            session, "a@b.example", "hunter2"
        )
        result = asyncio.run(client.async_fetch_spectrum(devices))
        self.assertEqual(set(result), {"1", "2"})
        self.assertTrue(any(
            "p=222" in url for _m, url, _d in session.calls
        ))

    def test_one_board_init_failure_does_not_kill_others(self):
        # Re-audit B6: board 222 init fails; board 111's
        # tank still gets its spectrum (partial assignment
        # after the rediscovery retry, not a total failure).
        class OneBoardFailsSession(FakeSession):
            def get(self, url, **kwargs):
                if "dashboard/board/init" in url:
                    self.calls.append(("GET", url, None))
                    if "p=222" in url:
                        return FakeResponse(500, url, "boom")
                    return FakeResponse(200, url, BOARD_INIT)
                return super().get(url, **kwargs)

        devices = DEVICES + [{
            "device_id": "2",
            "name": "Home Tank",
            "model": "Seneye Home",
            "type_code": "1",
        }]
        client = web.SeneyeWebClient(
            OneBoardFailsSession(), "a@b.example", "hunter2"
        )
        result = asyncio.run(client.async_fetch_spectrum(devices))
        self.assertEqual(set(result), {"1"})
        self.assertEqual(result["1"].red, 50)

    def test_all_boards_auth_failure_still_relogins(self):
        # Isolation must not swallow a session-wide auth
        # failure when no board initialised at all.
        class BoardAuthFailsSession(FakeSession):
            def get(self, url, **kwargs):
                if "dashboard/board/init" in url:
                    self.calls.append(("GET", url, None))
                    return FakeResponse(403, url, "forbidden")
                return super().get(url, **kwargs)

        session = BoardAuthFailsSession()
        client = web.SeneyeWebClient(
            session, "a@b.example", "hunter2"
        )
        with self.assertRaises(web.SeneyeWebError):
            asyncio.run(client.async_fetch_spectrum(DEVICES))
        logins = [
            c for c in session.calls
            if c[0] == "POST" and "loginuserpass" in c[1]
        ]
        self.assertEqual(len(logins), 2)

    def test_widget_failure_relogins_once_then_raises(self):
        session = FakeSession(fail_widgets=True)
        client = web.SeneyeWebClient(
            session, "a@b.example", "hunter2"
        )
        with self.assertRaises(web.SeneyeWebError):
            asyncio.run(client.async_fetch_spectrum(DEVICES))
        logins = [
            c for c in session.calls
            if c[0] == "POST" and "loginuserpass" in c[1]
        ]
        self.assertEqual(len(logins), 2)  # first + one re-login

    def test_redirect_off_host_refused_body_never_sent(self):
        # A 307 from a Seneye host pointing off-host must not
        # re-POST the credential body there.
        class RedirectSession:
            def __init__(self):
                self.calls = []

            def post(self, url, data=None, **kwargs):
                self.calls.append(("POST", url, dict(data or {}),
                                   kwargs))
                return FakeResponse(
                    307, url, "",
                    headers={"Location": "https://evil.example/steal"},
                )

            def get(self, url, **kwargs):
                self.calls.append(("GET", url, None, kwargs))
                return FakeResponse(200, url, "evil")

        session = RedirectSession()
        client = web.SeneyeWebClient(
            session, "a@b.example", "hunter2"
        )
        with self.assertRaises(web.SeneyeWebError):
            asyncio.run(client._request(
                "POST",
                "https://accounts.seneye.com/module.php/core/"
                "loginuserpass.php",
                data={"username": "a@b.example",
                      "password": "hunter2"},
            ))
        self.assertEqual(len(session.calls), 1)
        self.assertNotIn("evil.example", session.calls[0][1])
        self.assertFalse(session.calls[0][3]["allow_redirects"])

    def test_redirect_allowed_host_followed_and_loop_capped(self):
        class RedirectSession:
            def __init__(self, loop=False):
                self.calls = []
                self.loop = loop

            def post(self, url, data=None, **kwargs):
                self.calls.append(("POST", url, dict(data or {})))
                if self.loop or url.endswith("/start"):
                    target = (
                        url if self.loop
                        else "https://www.seneye.me/accounts/acs"
                    )
                    return FakeResponse(
                        307, url, "",
                        headers={"Location": target},
                    )
                return FakeResponse(200, url, "landed")

            def get(self, url, **kwargs):
                self.calls.append(("GET", url, None))
                return FakeResponse(200, url, "landed")

        # 307 to an allowed host: followed, body preserved.
        session = RedirectSession()
        client = web.SeneyeWebClient(
            session, "a@b.example", "hunter2"
        )
        status, url, body = asyncio.run(client._request(
            "POST", "https://accounts.seneye.com/start",
            data={"SAMLResponse": "assertion"},
        ))
        self.assertEqual((status, body), (200, "landed"))
        self.assertEqual(url, "https://www.seneye.me/accounts/acs")
        self.assertEqual(
            session.calls[1][2], {"SAMLResponse": "assertion"}
        )
        # Redirect loop: capped, raises instead of spinning.
        session = RedirectSession(loop=True)
        client = web.SeneyeWebClient(
            session, "a@b.example", "hunter2"
        )
        with self.assertRaises(web.SeneyeWebError):
            asyncio.run(client._request(
                "POST", "https://accounts.seneye.com/start",
                data={"SAMLResponse": "assertion"},
            ))
        self.assertEqual(len(session.calls), web._MAX_REDIRECTS + 1)

    def test_normalize_allowed_url(self):
        norm = web._normalize_allowed_url
        # Seneye's own http hops upgrade to https.
        self.assertEqual(
            norm("http://www.seneye.me/login"),
            "https://www.seneye.me/login",
        )
        self.assertEqual(
            norm("http://www.seneye.com/customer/account/box?x=1"),
            "https://www.seneye.com/customer/account/box?x=1",
        )
        self.assertEqual(
            norm("https://accounts.seneye.com/module.php/core/"
                 "loginuserpass.php"),
            "https://accounts.seneye.com/module.php/core/"
            "loginuserpass.php",
        )
        # Off-host, lookalike, userinfo, odd port, scheme: no.
        for bad in (
            "https://evil.example/steal",
            "https://seneye.me.evil.example/login",
            "https://www.seneye.me@evil.example/login",
            "https://user:pass@www.seneye.me/login",
            "https://www.seneye.me:8443/login",
            "ftp://www.seneye.me/login",
            "//evil.example/login",
        ):
            self.assertIsNone(norm(bad), bad)

    def test_observed_live_login_chain(self):
        # Exact chain probed live 2026-12-22 (no credentials):
        # www.seneye.me/login -> accounts SAML SSO ->
        # loginuserpass -> www.seneye.com box (form there,
        # posts to accounts) -> SAML form -> ACS on
        # www.seneye.me -> /<username>/ shell -> widgets.
        # Seneye claims http:// for the RelayState/ACS hops;
        # those must upgrade to https, never be requested http.
        class ChainSession(FakeSession):
            def get(self, url, **kwargs):
                self.calls.append(("GET", url, None))
                if url == "https://www.seneye.me/login":
                    return FakeResponse(302, url, "", headers={
                        "Location": "https://accounts.seneye.com/"
                        "saml2/idp/SSOService.php?SAMLRequest=x"
                        "&RelayState=http%3A%2F%2Fwww.seneye.me%2F",
                    })
                if "SSOService" in url:
                    return FakeResponse(302, url, "", headers={
                        "Location": "https://accounts.seneye.com/"
                        "module.php/core/loginuserpass.php"
                        "?AuthState=state-1",
                    })
                if "loginuserpass" in url:
                    return FakeResponse(302, url, "", headers={
                        "Location": "https://www.seneye.com/"
                        "customer/account/box?AuthState=state-1",
                    })
                if "seneye.com/customer/account/box" in url:
                    return FakeResponse(200, url, LOGIN_FORM)
                if url == "https://www.seneye.me/tester/":
                    return FakeResponse(200, url, SHELL)
                if "dashboard/board/init" in url:
                    if "p=111" in url:
                        return FakeResponse(200, url, BOARD_INIT)
                    return FakeResponse(200, url, "[]")
                if "dashboard/widget/rest" in url:
                    if "id=12" in url:
                        return FakeResponse(200, url, KELVIN_POINTS)
                    return FakeResponse(200, url, PAR_POINTS)
                return FakeResponse(404, url, "nope")

            def post(self, url, data=None, **kwargs):
                self.calls.append(("POST", url, dict(data or {})))
                if "loginuserpass" in url:
                    assert data["username"] == "a@b.example"
                    assert data["password"] == "hunter2"
                    # SAML form claiming an http ACS action.
                    return FakeResponse(200, url, SAML_FORM.replace(
                        "https://www.seneye.me/accounts",
                        "http://www.seneye.me/accounts",
                    ))
                if "saml2-acs" in url:
                    assert data["SAMLResponse"] == "assertion"
                    return FakeResponse(302, url, "", headers={
                        "Location": "http://www.seneye.me/tester/",
                    })
                return FakeResponse(404, url, "nope")

        session = ChainSession()
        client = web.SeneyeWebClient(
            session, "a@b.example", "hunter2"
        )
        result = asyncio.run(client.async_fetch_spectrum(DEVICES))
        self.assertEqual(
            (result["1"].red, result["1"].green, result["1"].blue),
            (50, 85, 100),
        )
        # Nothing was ever requested over http or off Seneye.
        for _method, url, _data in session.calls:
            self.assertTrue(url.startswith("https://"), url)
            self.assertIsNotNone(
                web._normalize_allowed_url(url), url
            )
        posts = [c[1] for c in session.calls if c[0] == "POST"]
        self.assertEqual(len(posts), 2)
        self.assertIn("accounts.seneye.com", posts[0])
        self.assertTrue(posts[1].startswith("https://www.seneye.me/"))

    def test_untrusted_login_action_refused(self):
        class EvilSession(FakeSession):
            def get(self, url, **kwargs):
                self.calls.append(("GET", url, None))
                return FakeResponse(
                    200,
                    url,
                    "<form method='post' "
                    "action='https://evil.example/steal'>"
                    "<input type='text' name='username'>"
                    "<input type='password' name='password'>"
                    "</form>",
                )

        session = EvilSession()
        client = web.SeneyeWebClient(
            session, "a@b.example", "hunter2"
        )
        with self.assertRaises(web.SeneyeWebError):
            asyncio.run(client.async_fetch_spectrum(DEVICES))
        self.assertEqual(
            [c for c in session.calls if c[0] == "POST"], []
        )


if __name__ == "__main__":
    unittest.main()
