"""Dashboard rebuild under the strategy model (simulated).

Owner issue #2, 2026-12-28: deleting views never rebuilt.
Marketplace review then required dropping the auto-created
dashboard entirely: the user adds a dashboard with the
custom:seneye strategy, and opening it regenerates views
from stored picks. Deleting that dashboard stays deleted.
"""

import json
import pathlib
import unittest

import test_ha_wiring as wiring

dashboard_mod = wiring.dashboard_mod
FakeEntry = wiring.FakeEntry
_FakeCollection = wiring._FakeCollection
_FakeDashboard = wiring._FakeDashboard

ROOT = pathlib.Path(__file__).resolve().parent.parent
COMPONENT = ROOT / "custom_components" / "seneye"
README = (ROOT / "README.md").read_text(encoding="utf-8")
DASHBOARD_PY = (COMPONENT / "dashboard.py").read_text(
    encoding="utf-8"
)

OPTIONS = {
    "dashboard_form": "card",
    "dashboard_feed_entity": "button.feeder_feed_now",
    "dashboard_heater_entity": "climate.heater_controller",
}


class RebuildTests(unittest.TestCase):
    def setUp(self):
        self.harness = wiring.DashboardTests(
            "test_builders_three_forms"
        )
        self.harness.setUp()

    def tearDown(self):
        self.harness.tearDown()

    def _generate(self, options=None, dashboards=None):
        dashboards = {} if dashboards is None else dashboards
        collection = _FakeCollection(dashboards)
        hass = self.harness._hass_with_lovelace(
            dashboards, collection
        )
        entry = FakeEntry(options=dict(options or OPTIONS))
        coordinator = self.harness._coordinator()
        config = dashboard_mod.async_generate_dashboard_config(
            hass, entry, coordinator
        )
        return hass, entry, coordinator, dashboards, collection, config

    def test_deleted_views_rebuild_with_picks(self):
        _h, _e, _c, dashboards, collection, config = (
            self._generate()
        )
        self.assertTrue(
            dashboard_mod._config_has_content(config)
        )
        self.assertIn("button.feeder_feed_now", str(config))
        self.assertIn(
            "climate.heater_controller", str(config)
        )
        self.assertEqual(collection.created, [])
        self.assertEqual(dashboards, {})

    def test_empty_sections_marker_stripped_rebuilds(self):
        dashboards = {
            "seneye-entry-1": _FakeDashboard(config={
                "title": "Seneye",
                "views": [{
                    "title": "Home",
                    "sections": [{"cards": []}],
                }],
            })
        }
        _h, _e, _c, _d, collection, config = self._generate(
            dashboards=dashboards
        )
        self.assertTrue(
            dashboard_mod._config_has_content(config)
        )
        self.assertEqual(
            dashboards["seneye-entry-1"].saves, []
        )
        self.assertEqual(collection.deleted, [])

    def test_unproven_empty_dashboard_left_alone(self):
        dashboards = {
            "seneye-entry-1": _FakeDashboard(
                config={"title": "Mine", "views": []}
            )
        }
        _h, _e, _c, _d, collection, _config = self._generate(
            dashboards=dashboards
        )
        self.assertEqual(
            dashboards["seneye-entry-1"].saves, []
        )
        self.assertEqual(
            dashboards["seneye-entry-1"].config["title"],
            "Mine",
        )
        self.assertEqual(collection.created, [])

    def test_edited_with_content_left_alone(self):
        dashboards = {
            "seneye-entry-1": _FakeDashboard(
                config={"title": "Mine", "views": [
                    {"cards": [{"type": "markdown"}]}]}
            )
        }
        _h, _e, _c, _d, _col, config = self._generate(
            dashboards=dashboards
        )
        self.assertTrue(config["views"])
        self.assertEqual(
            dashboards["seneye-entry-1"].config["title"],
            "Mine",
        )

    def test_none_opt_out_after_views_deleted(self):
        _h, _e, _c, dashboards, collection, config = (
            self._generate({"dashboard_form": "none"})
        )
        self.assertIn("dashboard is off", str(config))
        self.assertEqual(collection.created, [])
        self.assertEqual(dashboards, {})

    def test_whole_dashboard_deleted_recreates_on_sync(self):
        # Deleted stays deleted: generation alone never
        # recreates a dashboard in Lovelace.
        _h, _e, _c, dashboards, collection, config = (
            self._generate()
        )
        self.assertTrue(config["views"])
        self.assertEqual(dashboards, {})
        self.assertEqual(collection.created, [])

    def test_triggers_wired(self):
        self.assertIn("@callback", DASHBOARD_PY)
        self.assertIn("def _on_registry_update", DASHBOARD_PY)
        self.assertIn("seneye/dashboard", DASHBOARD_PY)
        self.assertNotIn("lovelace/dashboards/create", DASHBOARD_PY)
        self.assertNotIn("async_create_item", DASHBOARD_PY)
        self.assertNotIn("async_save", DASHBOARD_PY)

    def test_readme_rebuild_steps_plain(self):
        self.assertIn("custom:seneye", README)
        self.assertIn("never creates a dashboard", README)

    def test_version_pins(self):
        manifest = json.loads(
            (COMPONENT / "manifest.json").read_text()
        )
        self.assertEqual(manifest["version"], "0.5.58")
        self.assertIn(
            'VERSION = "0.5.58"',
            (COMPONENT / "const.py").read_text(),
        )
        self.assertIn("Seneye cards v0.5.58", README)


if __name__ == "__main__":
    unittest.main()
