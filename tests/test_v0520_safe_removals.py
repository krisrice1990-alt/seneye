"""v0.5.20 safe removals (simulated, no HA install).

Kris: "Remove the safe stuff" — duplicate presentations
default off, dead Configure picks removed, one accent
pick, dead Lux pickers hidden on a known Reef, entity
pickers folded under Advanced. Stored values from older
versions are honoured silently throughout: nothing an
existing user saved changes under them, and no entity,
card type or dashboard layout was removed.
"""

import asyncio
import json
import pathlib
import unittest

import test_ha_wiring as wiring

config_flow = wiring.config_flow
const = wiring.const
dashboard_mod = wiring.dashboard_mod
FakeEntry = wiring.FakeEntry

ROOT = pathlib.Path(__file__).resolve().parent.parent
COMPONENT = ROOT / "custom_components" / "seneye"
CARD_JS = (COMPONENT / "frontend" / "seneye-card.js").read_text()


def _flow(options=None):
    entry = FakeEntry(options=options or {})
    return config_flow.SeneyeConfigFlow.async_get_options_flow(entry)


def _schema_keys(result):
    raw = result["data_schema"]
    raw = getattr(raw, "schema", raw)
    return {key.key for key in raw}


class DefaultsOffTests(unittest.TestCase):
    def test_extras_off_unless_stored_on(self):
        settings = dashboard_mod.DashboardSettings.from_options({})
        self.assertTrue(settings.banner)
        self.assertFalse(settings.gauges)
        self.assertFalse(settings.slide_countdown)
        self.assertFalse(settings.big_spectrum)
        # A Dashboard section saved before v0.5.20 stored
        # every toggle explicitly; that pick still wins.
        stored = dashboard_mod.DashboardSettings.from_options({
            "dashboard_gauges": "on",
            "dashboard_slide_countdown": "on",
            "dashboard_big_spectrum": "on",
        })
        self.assertTrue(stored.gauges)
        self.assertTrue(stored.slide_countdown)
        self.assertTrue(stored.big_spectrum)
        # Corrupt stored values fall back to the new defaults.
        corrupt = dashboard_mod.DashboardSettings.from_options({
            "dashboard_gauges": "yes",
            "dashboard_big_spectrum": "huge",
        })
        self.assertFalse(corrupt.gauges)
        self.assertFalse(corrupt.big_spectrum)


class RemovedOptionsTests(unittest.TestCase):
    REMOVED = {
        "dashboard": {"dashboard_card_order", "dashboard_header"},
        # dashboard_accent_mode returned in v0.5.22 as the
        # accent source pick (preset / HA theme / custom).
        "card_look": set(),
        "readings": {
            "poll_interval_minutes", "concentration_unit",
            "nh4_decimals",
        },
        "graphs": {"dashboard_graph_hours"},
    }

    def test_removed_fields_absent_from_flow_and_strings(self):
        flow = _flow()
        for step, removed in self.REMOVED.items():
            result = asyncio.run(getattr(flow, f"async_step_{step}")())
            self.assertEqual(result["type"], "form", step)
            self.assertFalse(removed & _schema_keys(result), step)
        for name in ("strings.json", "translations/en.json"):
            steps = json.loads(
                (COMPONENT / name).read_text()
            )["options"]["step"]
            for step, removed in self.REMOVED.items():
                self.assertFalse(
                    removed & set(steps[step]["data"]), (name, step)
                )
                self.assertFalse(
                    removed & set(steps[step]["data_description"]),
                    (name, step),
                )

    def test_stored_removed_values_honoured_not_crashing(self):
        stored = {
            "poll_interval_minutes": 12,
            "concentration_unit": "mg/L",
            "nh4_decimals": 0,
            "dashboard_card_order": "light",
            "dashboard_header": "off",
            "dashboard_graph_hours": 72,
        }
        settings = dashboard_mod.DashboardSettings.from_options(stored)
        self.assertEqual(settings.order, "light")
        self.assertEqual(settings.header, "off")
        self.assertEqual(settings.hours, 72)
        self.assertEqual(
            const.validate_poll_interval(
                stored["poll_interval_minutes"]
            ),
            12,
        )
        self.assertEqual(
            const.validate_concentration_unit(
                stored["concentration_unit"]
            ),
            "mg/L",
        )
        self.assertEqual(
            const.validate_nh4_decimals(stored["nh4_decimals"]), 0
        )
        # Saving every section keeps the stored values merged.
        flow = _flow(dict(stored))
        data = {}
        for step in ("dashboard", "readings", "graphs"):
            created = asyncio.run(getattr(flow, f"async_step_{step}")({}))
            self.assertEqual(created["type"], "create_entry", step)
            data.update(created["data"])
        for key, value in stored.items():
            self.assertEqual(data[key], value, key)
        # Corrupt stored values recover to defaults.
        bad = dashboard_mod.DashboardSettings.from_options({
            "dashboard_card_order": "sideways",
            "dashboard_header": "maybe",
            "dashboard_graph_hours": "soon",
        })
        self.assertEqual(
            (bad.order, bad.header, bad.hours), ("status", "on", 24)
        )

    def test_poll_fixed_at_default_for_new_entries(self):
        # No stored pick: the internal 5-minute poll. A
        # stored pick is honoured (clamped), never slowed.
        self.assertEqual(const.validate_poll_interval(None), 5)
        self.assertEqual(const.DEFAULT_POLL_INTERVAL_MINUTES, 5)
        self.assertEqual(const.validate_poll_interval(3), 3)
        self.assertEqual(const.validate_poll_interval(999), 30)


class AccentMergeTests(unittest.TestCase):
    def test_effective_accent_maps_old_combos(self):
        eff = const.effective_dashboard_accent
        # Custom colour wins.
        self.assertEqual(eff("custom", "#ff0080", "pond"), "#ff0080")
        # Auto follows the preset; neutral teal with none.
        self.assertEqual(eff("auto", "#ff0080", "pond"), "#42a5f5")
        self.assertEqual(eff("auto", "", "freshwater"), "#66bb6a")
        self.assertEqual(eff("auto", "", "none"), "#26a69a")
        self.assertEqual(eff("auto", "", "reef"), "#26a69a")
        # Custom with no colour falls back to the preset.
        self.assertEqual(eff("custom", "", "pond"), "#42a5f5")
        # Legacy: only a colour stored, non-teal was custom.
        self.assertEqual(eff(None, "#ff0080", "pond"), "#ff0080")
        self.assertEqual(eff(None, "#26a69a", "pond"), "#42a5f5")
        self.assertEqual(eff(None, None, None), "#26a69a")

    def test_one_pick_save_keeps_existing_look(self):
        # Auto + pond preset: picker starts on pond blue,
        # saving untouched keeps pond blue.
        flow = _flow({
            "dashboard_accent_mode": "auto",
            "dashboard_accent": "",
            "dashboard_preset": "pond",
        })
        created = asyncio.run(flow.async_step_card_look({
            "dashboard_accent": [66, 165, 245],
            "dashboard_preset": "pond",
        }))
        self.assertEqual(created["data"]["dashboard_accent"], "#42a5f5")
        settings = dashboard_mod.DashboardSettings.from_options(
            created["data"]
        )
        self.assertEqual(settings.accent, "#42a5f5")
        # Preset changed with picker untouched: accent
        # follows to the new preset colour, as auto did.
        created = asyncio.run(flow.async_step_card_look({
            "dashboard_accent": [66, 165, 245],
            "dashboard_preset": "freshwater",
        }))
        self.assertEqual(created["data"]["dashboard_accent"], "#66bb6a")
        # A deliberately picked colour wins over the preset.
        created = asyncio.run(flow.async_step_card_look({
            "dashboard_accent": [255, 0, 128],
            "dashboard_preset": "pond",
        }))
        self.assertEqual(created["data"]["dashboard_accent"], "#ff0080")
        # Partial submit with no colour keeps the stored
        # mode+colour pair exactly.
        flow = _flow({
            "dashboard_accent_mode": "auto",
            "dashboard_accent": "",
            "dashboard_preset": "pond",
        })
        created = asyncio.run(flow.async_step_card_look({}))
        self.assertEqual(
            created["data"]["dashboard_accent_mode"], "auto"
        )
        self.assertEqual(created["data"]["dashboard_accent"], "")


class EditorTests(unittest.TestCase):
    def test_lux_pickers_hidden_only_on_known_reef(self):
        # The filter is editor-only: config keys stay in
        # ENTITY_FIELDS (accepted, autofillable on unknown /
        # Lux-only tanks) and supported-key logic is intact.
        self.assertIn(
            '.filter(([key]) => !(model === "reef" &&\n'
            '        key.startsWith("lux_light_")))',
            CARD_JS,
        )
        for key in ("lux_light_red", "lux_light_green",
                    "lux_light_blue"):
            self.assertIn(f'["{key}"', CARD_JS)

    def test_entity_pickers_folded_and_checkbox_wording(self):
        self.assertIn("Advanced: entity picks", CARD_JS)
        self.assertIn('<details id="seneye-entities"', CARD_JS)
        self.assertIn("RAW Spectrum graph (", CARD_JS)
        self.assertNotIn("Spectrum graphs (", CARD_JS)


if __name__ == "__main__":
    unittest.main()
