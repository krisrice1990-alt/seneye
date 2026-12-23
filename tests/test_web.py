"""Offline tests for the seneye.me spectrum client (web.py).

Fixture shapes come from the live evidence (2026-12-22): SAML
login form, dashboard shell with #p=<board> fragments, board
init widget list, widget-rest points {x,y,r,g,b} and Kelvin
{x,y,c}. Values are invented. No live login ever happens here.
"""

import asyncio
import json
import unittest

from tests._load import load

api = load("api")
web = load("web")

SHELL = (
    "<html><body><div id='app'></div>"
    "<a href='#p=111'>Reef</a><a href='#p=222'>Home</a>"
    "<script>var u='dashboard/board/init';</script></body></html>"
)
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
            {"x": 1000, "y": 0, "r": 0, "g": 100, "b": 100},
            {"x": 2000, "y": 42, "r": 50, "g": 85, "b": 100},
        ],
        "o": {},
        "e": {},
        "a": {},
    }
)
KELVIN_POINTS = json.dumps(
    {"d": [{"x": 2000, "y": 11333, "c": "c5d6ff"}]}
)
# LUX widget carries its own r/g/b, distinct from PAR's.
LUX_POINTS = json.dumps(
    {"d": [{"x": 2000, "y": 900, "r": 20, "g": 40, "b": 60}]}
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
        "par": 42,
        "lux": 900,
        "kelvin": 11333,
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
        kelvin, colour = web.parse_kelvin_point(
            json.loads(KELVIN_POINTS)
        )
        self.assertEqual(kelvin, 11333)
        self.assertEqual(colour, "#c5d6ff")
        # Out-of-range / missing channels are rejected, not faked.
        self.assertIsNone(
            web.parse_spectrum_point(
                {"d": [{"x": 1, "y": 1, "r": 150, "g": 1, "b": 1}]},
                "par",
            )
        )
        self.assertIsNone(web.parse_spectrum_point({"d": []}, "par"))

    def test_assign_boards_never_guesses(self):
        reading = web.SpectrumReading(
            red=50, green=85, blue=100,
            source="par", source_value=42, kelvin_value=11333,
        )
        board = web._Board(board_id="111")
        # Value match assigns to the right tank among two.
        devices = DEVICES + [
            {"device_id": "2", "name": "Other", "par": 3,
             "lux": 10, "kelvin": 6000}
        ]
        assigned = web.assign_boards([(board, reading)], devices)
        self.assertEqual(list(assigned), ["1"])
        # No evidence with two tanks: unassigned, not guessed.
        reading2 = web.SpectrumReading(
            red=1, green=2, blue=3, source="par", source_value=999
        )
        self.assertEqual(
            web.assign_boards([(board, reading2)], devices), {}
        )
        # One tank, one board: assigned.
        assigned = web.assign_boards([(board, reading2)], DEVICES)
        self.assertEqual(list(assigned), ["1"])

    def test_assign_boards_ties_and_weak_matches_unassigned(self):
        # Two dark tanks, two dark boards: identical scores.
        # Assigning either pairing would be a guess.
        dark_devices = [
            {"device_id": "1", "name": "A", "par": 0, "kelvin": 0},
            {"device_id": "2", "name": "B", "par": 0, "kelvin": 0},
        ]
        dark = web.SpectrumReading(
            red=0, green=100, blue=100,
            source="par", source_value=0, kelvin_value=0,
        )
        boards = [
            (web._Board(board_id="111"), dark),
            (web._Board(board_id="222"), dark),
        ]
        self.assertEqual(web.assign_boards(boards, dark_devices), {})
        # Weak-only evidence (PAR 25% off, nothing else) with a
        # clear margin still does not assign.
        weak = web.SpectrumReading(
            red=1, green=2, blue=3, source="par", source_value=75
        )
        devices = [
            {"device_id": "1", "name": "A", "par": 100},
            {"device_id": "2", "name": "B", "par": 3},
        ]
        self.assertEqual(
            web.assign_boards([(web._Board(board_id="1"), weak)],
                              devices),
            {},
        )
        # A device-id hint assigns even in the dark-tie case.
        hinted = web._Board(board_id="111", hints={"2"})
        assigned = web.assign_boards(
            [(hinted, dark)], dark_devices
        )
        self.assertEqual(list(assigned), ["2"])
        # Clear value match still assigns (exact PAR + Kelvin
        # vs a tank that matches neither).
        clear = web.SpectrumReading(
            red=50, green=85, blue=100,
            source="par", source_value=42, kelvin_value=11333,
        )
        devices = DEVICES + [
            {"device_id": "2", "name": "Other", "par": 3,
             "lux": 10, "kelvin": 6000}
        ]
        assigned = web.assign_boards(
            [(web._Board(board_id="111"), clear)], devices
        )
        self.assertEqual(list(assigned), ["1"])

    def test_spectrum_svg_curve(self):
        reading = web.SpectrumReading(red=50, green=85, blue=100)
        svg = web.spectrum_svg(reading, "Tank <b>spectrum</b>")
        text = svg.decode()
        self.assertIn("<svg", text)
        # Marker labels are the curve height at each channel
        # centre, not the raw channel %: raw green 85% sits in
        # the PAR dip, so the dip label reads G 4%. The raw
        # Seneye percentages are captioned on the graph.
        self.assertIn(">B 100%</text>", text)
        self.assertIn(">G 4%</text>", text)
        self.assertIn(">R 90%</text>", text)
        self.assertIn("Seneye R 50% \u00b7 G 85% \u00b7 B 100%", text)
        for nm in ("400", "450", "550", "660", "700"):
            self.assertIn(f">{nm}</text>", text)
        self.assertNotIn("<b>spectrum</b>", text)  # title escaped
        lux = web.spectrum_svg(
            web.SpectrumReading(
                red=50, green=100, blue=83, source="lux"
            )
        ).decode()
        for nm in ("400", "465", "545", "620", "700"):
            self.assertIn(f">{nm}</text>", lux)
        # Tester 2026-12-22: "green dip ... saying 100% does
        # not make sense even though the graph shows
        # correctly" (R50 G100 B83). PAR dip label must match
        # the dip; Lux bell peaks at green, so G 100% there.
        par = web.spectrum_svg(
            web.SpectrumReading(
                red=50, green=100, blue=83, source="par"
            )
        ).decode()
        self.assertIn(">G 4%</text>", par)
        self.assertNotIn(">G 100%</text>", par)
        self.assertIn("Seneye R 50% \u00b7 G 100% \u00b7 B 83%", par)
        self.assertIn(">G 100%</text>", lux)

    def test_spectrum_curve_shapes(self):
        # Tester seneye.me screenshots 2026-12-22, R50 G100
        # B83: PAR two peaks with green dip, LUX single bell.
        reading = web.SpectrumReading(
            red=50, green=100, blue=83, source="par"
        )
        par = dict(web.spectrum_curve_points(reading, "par"))
        self.assertAlmostEqual(par[450], 100, delta=2)
        self.assertLess(par[550], 10)  # dip near zero
        self.assertAlmostEqual(par[660], 90, delta=2)
        self.assertEqual(par[400], 0)
        self.assertEqual(par[700], 0)
        lux = dict(web.spectrum_curve_points(reading, "lux"))
        peak_nm = max(lux, key=lux.get)
        self.assertTrue(535 <= peak_nm <= 565)
        self.assertAlmostEqual(lux[peak_nm], 100, delta=2)
        # Bell: falls away both sides, no second peak.
        self.assertLess(lux[465], lux[545])
        self.assertLess(lux[620], lux[545])
        self.assertLess(lux[660], lux[620])
        # Default kind follows the source widget.
        self.assertEqual(
            web.spectrum_curve_points(reading),
            web.spectrum_curve_points(reading, "par"),
        )
        # Honest weighting: green-only light is a small PAR
        # curve, dark is flat zero on both.
        green = web.SpectrumReading(red=0, green=100, blue=0)
        self.assertLess(
            max(v for _, v in web.spectrum_curve_points(green, "par")),
            10,
        )
        dark = web.SpectrumReading(red=0, green=0, blue=0)
        for kind in ("par", "lux"):
            self.assertTrue(
                all(
                    v == 0
                    for _, v in web.spectrum_curve_points(dark, kind)
                )
            )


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

    def test_assign_boards_lux_value_scores(self):
        # PAR matches neither tank; the distinct LUX value
        # matching one tank is real evidence for that tank.
        reading = web.SpectrumReading(
            red=50, green=85, blue=100,
            source="par", source_value=999,
            lux_reading=web.SpectrumReading(
                red=20, green=40, blue=60,
                source="lux", source_value=900,
            ),
        )
        devices = DEVICES + [
            {"device_id": "2", "name": "Other", "par": 3,
             "lux": 10, "kelvin": 6000}
        ]
        assigned = web.assign_boards(
            [(web._Board(board_id="111"), reading)], devices
        )
        self.assertEqual(list(assigned), ["1"])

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
