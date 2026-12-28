"""v0.5.43 dashboard rebuild (simulated, no HA).

Owner issue #2, 2026-12-28: "I deleted my views to test
the rebuilding. No dashboard reappeared." Diagnostics:
dashboard_form "card", dashboard_edited repair active.
Root cause: deleting views changed the config hash, so
sync read it as user-edited and froze it forever; and a
whole-dashboard delete changed no device signature, so
nothing resynced until reload/restart/option save.
"""

import asyncio
import json
import pathlib
import types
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

    def _created(self, options=None):
        dashboards = {}
        collection = _FakeCollection(dashboards)
        hass = self.harness._hass_with_lovelace(
            dashboards, collection
        )
        entry = FakeEntry(options=dict(options or OPTIONS))
        coordinator = self.harness._coordinator()
        self.assertTrue(asyncio.run(
            dashboard_mod.async_sync_dashboard(
                hass, entry, coordinator
            )
        ))
        return hass, entry, coordinator, dashboards, collection

    def _sync(self, hass, entry, coordinator):
        return asyncio.run(
            dashboard_mod.async_sync_dashboard(
                hass, entry, coordinator
            )
        )

    def test_deleted_views_rebuild_with_picks(self):
        hass, entry, coordinator, dashboards, _c = (
            self._created()
        )
        saved = dashboards["seneye-entry-1"].config
        self.assertIn("button.feeder_feed_now", str(saved))
        self.assertIn("climate.heater_controller", str(saved))
        # Owner deletes every view in the UI.
        dashboards["seneye-entry-1"].config["views"] = []
        self.assertTrue(self._sync(hass, entry, coordinator))
        rebuilt = dashboards["seneye-entry-1"].config
        self.assertTrue(
            dashboard_mod._config_has_content(rebuilt)
        )
        self.assertTrue(
            dashboard_mod._is_managed(rebuilt, "entry-1")
        )
        # Stored feed/heater picks survive the rebuild.
        self.assertIn("button.feeder_feed_now", str(rebuilt))
        self.assertIn(
            "climate.heater_controller", str(rebuilt)
        )

    def test_empty_sections_marker_stripped_rebuilds(self):
        # HA may drop the marker key when saving an edit;
        # the creation-ownership record still proves the
        # emptied dashboard is ours.
        hass, entry, coordinator, dashboards, _c = (
            self._created()
        )
        dashboards["seneye-entry-1"].config = {
            "title": "Seneye",
            "views": [{
                "title": "Home",
                "sections": [{"cards": []}],
            }],
        }
        self.assertTrue(self._sync(hass, entry, coordinator))
        rebuilt = dashboards["seneye-entry-1"].config
        self.assertTrue(
            dashboard_mod._config_has_content(rebuilt)
        )

    def test_unproven_empty_dashboard_left_alone(self):
        dashboards = {
            "seneye-entry-1": _FakeDashboard(
                config={"title": "Mine", "views": []}
            )
        }
        collection = _FakeCollection(dashboards)
        collection.items = [
            {"id": "dash-9", "url_path": "seneye-entry-1"}
        ]
        hass = self.harness._hass_with_lovelace(
            dashboards, collection
        )
        entry = FakeEntry(options=dict(OPTIONS))
        self.assertTrue(self._sync(
            hass, entry, self.harness._coordinator()
        ))
        self.assertEqual(
            dashboards["seneye-entry-1"].saves, []
        )
        self.assertEqual(
            dashboards["seneye-entry-1"].config["title"],
            "Mine",
        )

    def test_edited_with_content_left_alone(self):
        hass, entry, coordinator, dashboards, _c = (
            self._created()
        )
        dashboards["seneye-entry-1"].config["title"] = "Mine"
        self.assertTrue(self._sync(hass, entry, coordinator))
        self.assertEqual(
            dashboards["seneye-entry-1"].config["title"],
            "Mine",
        )

    def test_none_opt_out_after_views_deleted(self):
        hass, entry, coordinator, dashboards, collection = (
            self._created()
        )
        dashboards["seneye-entry-1"].config["views"] = []
        entry.options = {"dashboard_form": "none"}
        self.assertTrue(self._sync(hass, entry, coordinator))
        self.assertEqual(collection.deleted, ["dash-1"])
        self.assertNotIn("seneye-entry-1", dashboards)
        # And it stays gone: no rebuild under "none".
        self.assertTrue(self._sync(hass, entry, coordinator))
        self.assertNotIn("seneye-entry-1", dashboards)

    def test_whole_dashboard_deleted_recreates_on_sync(self):
        hass, entry, coordinator, dashboards, collection = (
            self._created()
        )
        dashboards.pop("seneye-entry-1")
        collection.items = []
        self.assertTrue(self._sync(hass, entry, coordinator))
        self.assertIn("seneye-entry-1", dashboards)
        self.assertTrue(dashboard_mod._config_has_content(
            dashboards["seneye-entry-1"].config
        ))

    def test_triggers_wired(self):
        # Lovelace save event (views deleted in UI) and the
        # next-poll missing-dashboard check both resync;
        # form "none" is respected by the poll check.
        self.assertIn('"lovelace_updated"', DASHBOARD_PY)
        self.assertIn("missing_attempted", DASHBOARD_PY)
        self.assertIn(
            "Rebuilt Seneye dashboard", DASHBOARD_PY
        )

    def test_readme_rebuild_steps_plain(self):
        self.assertIn(
            "delete its views (or the whole dashboard)",
            README,
        )
        self.assertIn("pick **None**", README)
        self.assertIn("feed, heater and custom entities", README)

    def test_version_pins(self):
        manifest = json.loads(
            (COMPONENT / "manifest.json").read_text()
        )
        self.assertEqual(manifest["version"], "0.5.43")
        self.assertIn(
            'VERSION = "0.5.43"',
            (COMPONENT / "const.py").read_text(),
        )
        self.assertIn("Seneye cards v0.5.43", README)


if __name__ == "__main__":
    unittest.main()
