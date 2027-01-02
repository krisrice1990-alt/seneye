"""Marketplace review fixes (Frenck, hacs/default PR #16475).

All seven points, simulated: strategy dashboard opt-in only,
own-path resources only, card escaping/photo, @callback
registry watch, async_refresh verification poll, registry
temperature unit left alone at setup, website auth errors
only on real credential rejection.
"""

import asyncio
import json
import pathlib
import types
import unittest

import test_ha_wiring as wiring

dashboard_mod = wiring.dashboard_mod
frontend_mod = wiring.frontend_mod
web_mod = wiring.web_mod
FakeEntry = wiring.FakeEntry
FakeHass = wiring.FakeHass

ROOT = pathlib.Path(__file__).resolve().parent.parent
COMPONENT = ROOT / "custom_components" / "seneye"
README = (ROOT / "README.md").read_text(encoding="utf-8")
JS = (COMPONENT / "frontend" / "seneye-card.js").read_text(
    encoding="utf-8"
)


class StrategyDashboardTests(unittest.TestCase):
    def setUp(self):
        self.harness = wiring.DashboardTests(
            "test_builders_three_forms"
        )
        self.harness.setUp()

    def tearDown(self):
        self.harness.tearDown()

    def test_no_lovelace_internals_no_creation(self):
        source = (COMPONENT / "dashboard.py").read_text()
        for banned in (
            "lovelace/dashboards/create",
            "_dashboards_collection",
            "async_create_item",
            "async_save",
            "show_in_sidebar",
        ):
            self.assertNotIn(banned, source)
        self.assertIn("seneye/dashboard", source)
        self.assertIn("ll-strategy-dashboard-seneye", JS)
        self.assertIn("ll-strategy-view-seneye", JS)
        self.assertIn('type: "seneye/dashboard"', JS)
        self.assertIn("custom:seneye", README)
        self.assertIn("never creates a dashboard", README)

    def test_generation_preserves_picks_creates_nothing(self):
        dashboards = {}
        collection = wiring._FakeCollection(dashboards)
        hass = self.harness._hass_with_lovelace(
            dashboards, collection
        )
        entry = FakeEntry(options={
            "dashboard_form": "card",
            "dashboard_feed_entity": "button.feeder_feed_now",
            "dashboard_heater_entity": "climate.heater_controller",
        })
        config = dashboard_mod.async_generate_dashboard_config(
            hass, entry, self.harness._coordinator()
        )
        self.assertIn("button.feeder_feed_now", str(config))
        self.assertIn("climate.heater_controller", str(config))
        self.assertIn("custom:seneye-graph-card", str(config))
        self.assertEqual(collection.created, [])
        self.assertEqual(dashboards, {})

    def test_registry_watch_callback(self):
        source = (COMPONENT / "dashboard.py").read_text()
        self.assertIn(
            "@callback\n    def _on_registry_update", source
        )


class ResourceTests(unittest.TestCase):
    def test_only_own_path_touched(self):
        own = {"res_type": "module",
               "url": "/seneye-card/seneye-card.js?v=1"}
        self.assertTrue(
            frontend_mod._is_seneye_card_resource(own))
        self.assertFalse(
            frontend_mod._is_foreign_card_resource(own))
        for url in (
            "/local/seneye-card.js",
            "https://example.com/x/seneye-card.js",
            "/other/seneye-card.js/",
            "seneye-card.js",
        ):
            item = {"res_type": "module", "url": url}
            self.assertFalse(
                frontend_mod._is_seneye_card_resource(item), url)
            self.assertTrue(
                frontend_mod._is_foreign_card_resource(item), url)
        css = {"res_type": "css",
               "url": "/local/seneye-card.js"}
        self.assertFalse(
            frontend_mod._is_foreign_card_resource(css))


class CardEscapingTests(unittest.TestCase):
    def test_keys_and_titles_escaped(self):
        for raw in (
            'data-key="${key}"',
            'data-problem="${key}"',
            'data-graph-reading="${key}"',
            'data-reading="${key}"',
            'data-move="${key}:',
            'data-graph-chip="${key}"',
            '<option value="${v}"',
            '>${text}</option>',
        ):
            self.assertNotIn(raw, JS)
        self.assertIn('data-key="${esc(key)}"', JS)
        self.assertIn('<option value="${esc(v)}"', JS)
        self.assertIn('>${esc(text)}</option>', JS)

    def test_photo_via_element_style(self):
        self.assertIn("element.style.backgroundImage", JS)
        self.assertIn("photoEl.style.backgroundImage", JS)
        self.assertNotIn("photoCss", JS)
        self.assertNotIn('url("${', JS)

    def test_photo_validator_rejects_markup(self):
        const = wiring.const
        for bad in (
            "https://x.example/a.jpg</style><script>",
            "https://x.example/a b.jpg",
            'https://x.example/"a".jpg',
        ):
            self.assertEqual(
                const.validate_dashboard_photo(bad), "", bad)
        self.assertEqual(
            const.validate_dashboard_photo(
                "https://x.example/a.jpg?x=1&y=2"),
            "https://x.example/a.jpg?x=1&y=2",
        )


class WriteRefreshTests(unittest.TestCase):
    def test_verification_poll_is_async_refresh(self):
        source = (COMPONENT / "coordinator.py").read_text()
        self.assertIn(
            'getattr(self, "async_refresh", None)', source)
        self.assertNotIn("async_request_refresh", source)


class TemperatureUnitTests(unittest.TestCase):
    def test_setup_never_writes_registry_unit(self):
        init = (COMPONENT / "__init__.py").read_text()
        # Written only from the options-change listener.
        self.assertEqual(
            init.count("async_apply_temperature_unit("), 1)
        self.assertIn("CONF_TEMPERATURE_UNIT in changed", init)
        entity = (COMPONENT / "entity.py").read_text()
        repair = entity.split(
            "def async_repair_registry_entities")[1]
        self.assertNotIn(
            "async_update_entity_options", repair)


class _Resp:
    def __init__(self, status, url, body):
        self.status = status
        self.url = url
        self._body = body
        self.headers = {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def text(self):
        return self._body


LOGIN_FORM = (
    '<form method="post" '
    'action="https://accounts.seneye.com/loginuserpass.php">'
    '<input name="username" type="text">'
    '<input name="password" type="password"></form>'
)


class _Session:
    def __init__(self, post_status=200, post_body="",
                 get_status=200, get_body=LOGIN_FORM):
        self.post_status = post_status
        self.post_body = post_body
        self.get_status = get_status
        self.get_body = get_body

    def get(self, url, **kwargs):
        return _Resp(self.get_status, url, self.get_body)

    def post(self, url, data=None, **kwargs):
        return _Resp(self.post_status, url, self.post_body)

    async def close(self):
        pass


class WebAuthTests(unittest.TestCase):
    def _login(self, session):
        client = web_mod.SeneyeWebClient(
            session, "a@b.example", "hunter2")
        return asyncio.run(client._async_login())

    def test_5xx_login_page_is_web_error_not_auth(self):
        with self.assertRaises(web_mod.SeneyeWebError) as ctx:
            self._login(_Session(
                get_status=503, get_body="maintenance"))
        self.assertNotIsInstance(
            ctx.exception, web_mod.SeneyeWebAuthError)

    def test_maintenance_layout_is_web_error_not_auth(self):
        with self.assertRaises(web_mod.SeneyeWebError) as ctx:
            self._login(_Session(
                get_body="<html>down for maintenance</html>"))
        self.assertNotIsInstance(
            ctx.exception, web_mod.SeneyeWebAuthError)

    def test_rejected_credentials_are_auth_error(self):
        with self.assertRaises(web_mod.SeneyeWebAuthError):
            self._login(_Session(
                post_status=403,
                post_body=LOGIN_FORM + " invalid password"))

    def test_password_form_with_error_is_auth_error(self):
        with self.assertRaises(web_mod.SeneyeWebAuthError):
            self._login(_Session(
                post_body=LOGIN_FORM +
                "<p>Incorrect username or password</p>"))


class VersionTests(unittest.TestCase):
    def test_version_pins(self):
        manifest = json.loads(
            (COMPONENT / "manifest.json").read_text())
        self.assertEqual(manifest["version"], "0.5.53")
        self.assertIn("Seneye cards v0.5.53", README)


if __name__ == "__main__":
    unittest.main()
