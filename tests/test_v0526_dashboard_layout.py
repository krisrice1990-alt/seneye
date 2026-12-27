"""v0.5.26 dashboard layout batch (simulated, no HA).

1. Old generated dashboard migration: panel/single
   replaces the old built-in extra sections (gauges,
   countdown, 30-day trends, big spectrum) even with
   stored pre-panel toggles on; no empty spectrum note
   beside real spectrum data; edited dashboards are
   still never managed/overwritten.
2. Unused tanks hidden by default, show_unused_tanks
   shows them marked; conservative detection.
3. Sections-view layout, dashboard_columns, equal
   panel graph grid_options.
4. dashboard_graph_stats -> show_stats on graph cards.
"""

import asyncio
import copy
import json
import pathlib
import types
import unittest
from datetime import datetime, timezone

import test_ha_wiring as wiring

api = wiring.api
config_flow = wiring.config_flow
dashboard_mod = wiring.dashboard_mod
FakeEntry = wiring.FakeEntry

ROOT = pathlib.Path(__file__).resolve().parent.parent
COMPONENT = ROOT / "custom_components" / "seneye"

REEF_KEYS = [
    "temperature", "ph", "nh3", "nh4", "o2", "lux", "par",
    "kelvin", "status", "slide_days_left", "light_red",
    "light_green", "light_blue", "temperature_safe_min",
    "temperature_safe_max", "ph_safe_min", "ph_safe_max",
    "nh3_warning", "nh3_safe_max", "o2_safe_min",
    "spectrum_curve",
]
RANGE_VALUES = {
    "temperature_safe_min": 24.0,
    "temperature_safe_max": 27.0,
    "ph_safe_min": 7.8,
    "ph_safe_max": 8.5,
    "nh3_warning": 0.01,
    "nh3_safe_max": 0.02,
    "o2_safe_min": 6.5,
}
LEGACY_EXTRAS_ON = {
    "dashboard_gauges": "on",
    "dashboard_slide_countdown": "on",
    "dashboard_long_term_stats": "on",
    "dashboard_big_spectrum": "on",
}


def _device(name="Reef", **overrides):
    slug = name.lower().replace(" ", "_")
    device = {
        "name": name,
        "model": "Seneye Reef",
        "type_code": "3",
        "device_id": slug,
        "range_confirmed": True,
        "range_values": dict(RANGE_VALUES),
        "slide_days_left": 20,
        "entities": {
            key: f"sensor.{slug}_{key}" for key in REEF_KEYS
        },
    }
    device["entities"]["spectrum_curve"] = (
        f"image.{slug}_spectrum_curve"
    )
    device.update(overrides)
    return device


def _unused_device(name="Tropical", **overrides):
    device = _device(name)
    device.update({
        "slide_days_left": None,
        "slide_serial": None,
        "slide_expires": None,
        "has_last_reading": False,
        "has_spectrum_data": False,
        "reading_values": {
            "temperature": 20.0,
            "ph": 8.0,
            "nh3": 0.0,
            "nh4": 0.0,
            "o2": 0.0,
            "lux": 0.0,
            "par": 0.0,
            "kelvin": 0.0,
        },
    })
    device.update(overrides)
    return device


def _build(devices, form="card", **options):
    settings = dashboard_mod.DashboardSettings.from_options(
        options
    )
    return dashboard_mod.build_dashboard_config(
        form, "entry-1", devices, settings
    )


def _cards(view):
    """Top-level cards of a sections view."""
    return [
        card
        for section in view["sections"]
        for card in section["cards"]
    ]


def _all_cards(config):
    cards = []

    def walk(card):
        cards.append(card)
        for nested in card.get("cards") or []:
            walk(nested)

    for view in config["views"]:
        for card in _cards(view):
            walk(card)
    return cards


def _panel(view):
    return [
        card for card in _cards(view)
        if card["type"] == "custom:seneye-graph-card"
    ]


class MigrationTests(unittest.TestCase):
    def test_panel_replaces_old_extra_sections(self):
        # Stored toggles from before the panel (the form
        # wrote every toggle, stored pick wins over the
        # v0.5.20 opt-in defaults) must not keep the old
        # black built-in cards beside the v0.5.25 panel.
        for style in ("panel", "single"):
            config = _build(
                [_device()],
                dashboard_graph_style=style,
                **LEGACY_EXTRAS_ON,
            )
            text = json.dumps(config)
            self.assertNotIn("(30 days)", text, style)
            self.assertNotIn("(your limits)", text, style)
            self.assertNotIn("Slide countdown", text, style)
            self.assertNotIn("picture-entity", text, style)
            self.assertNotIn("RAW Spectrum RGB", text, style)
            self.assertNotIn(
                "No spectrum data yet", text, style
            )
            self.assertTrue(_panel(config["views"][0]), style)
            self.assertTrue(
                dashboard_mod._is_managed(config, "entry-1")
            )

    def test_old_generated_config_upgrades_edited_untouched(self):
        # Simulate the reporter's old generated dashboard:
        # panel plus every legacy extra, marker hash valid
        # (unedited). The new build from the same stored
        # options replaces the old sections; an edited
        # copy (hash mismatch) is not managed, so sync
        # leaves it alone exactly as before.
        old = _build(
            [_device()],
            dashboard_graph_style="off",
            **LEGACY_EXTRAS_ON,
        )
        old_text = json.dumps(old)
        self.assertIn("(30 days)", old_text)
        self.assertIn("(your limits)", old_text)
        # The old dashboard also gained the panel in
        # v0.5.25 without losing the extras: that mixed
        # config, re-hashed as generated, is managed.
        mixed = copy.deepcopy(old)
        panel = _panel(
            _build([_device()])["views"][0]
        )
        mixed["views"][0]["sections"][0]["cards"].extend(panel)
        mixed["seneye_managed"]["hash"] = (
            dashboard_mod._config_hash(mixed)
        )
        self.assertTrue(
            dashboard_mod._is_managed(mixed, "entry-1")
        )
        upgraded = _build([_device()], **LEGACY_EXTRAS_ON)
        self.assertTrue(_panel(upgraded["views"][0]))
        self.assertNotIn(
            "(30 days)", json.dumps(upgraded)
        )
        edited = copy.deepcopy(mixed)
        edited["title"] = "Mine now"
        self.assertFalse(
            dashboard_mod._is_managed(edited, "entry-1")
        )

    def test_extras_still_apply_graph_off_and_builtin(self):
        config = _build(
            [_device()],
            dashboard_graph_style="off",
            **LEGACY_EXTRAS_ON,
        )
        text = json.dumps(config)
        self.assertIn("(30 days)", text)
        self.assertIn("(your limits)", text)
        self.assertIn("picture-entity", text)
        for form in ("seneye", "compact", "grouped"):
            config = _build(
                [_device()], form=form, **LEGACY_EXTRAS_ON
            )
            text = json.dumps(config)
            self.assertIn("(30 days)", text, form)
            self.assertIn("picture-entity", text, form)

    def test_no_empty_spectrum_note_beside_real_data(self):
        # Stale point: entities/data exist, status is not
        # "ok". The note must not sit beside the picture
        # and RGB history saying there is no data.
        device = _device(
            spectrum_status=(
                "last spectrum point is stale or undated; "
                "waiting for a fresh seneye.me point"
            ),
            spectrum_source="par",
        )
        for form in ("seneye", "grouped"):
            config = _build(
                [device], form=form,
                dashboard_big_spectrum="on",
            )
            text = json.dumps(config)
            self.assertIn("picture-entity", text, form)
            self.assertIn("RAW Spectrum (PAR) RGB", text, form)
            self.assertNotIn(
                "No spectrum data yet", text, form
            )
        # No spectrum entities at all: honest note stays.
        plain = _device()
        for key in (
            "light_red", "light_green", "light_blue",
            "spectrum_curve",
        ):
            del plain["entities"][key]
        config = _build(
            [plain], form="seneye",
            dashboard_big_spectrum="on",
        )
        self.assertIn(
            "No spectrum data yet", json.dumps(config)
        )


class UnusedTankTests(unittest.TestCase):
    def test_unused_hidden_by_default_shown_marked(self):
        config = _build([_device(), _unused_device()])
        self.assertEqual(
            [v["title"] for v in config["views"]], ["Reef"]
        )
        config = _build(
            [_device(), _unused_device()],
            show_unused_tanks=True,
        )
        self.assertEqual(
            [v["title"] for v in config["views"]],
            ["Reef", "Tropical (unused)"],
        )
        tropical = _cards(config["views"][1])
        self.assertEqual(tropical[0]["type"], "markdown")
        self.assertIn("Unused tank", tropical[0]["content"])
        self.assertIn(
            "No entities or data are deleted",
            tropical[0]["content"],
        )
        # Stored string form also honoured.
        config = _build(
            [_device(), _unused_device()],
            show_unused_tanks="on",
        )
        self.assertEqual(len(config["views"]), 2)

    def test_single_used_unaffected_single_unused_kept(self):
        config = _build([_device()])
        self.assertEqual(
            [v["title"] for v in config["views"]], ["Reef"]
        )
        self.assertNotIn(
            "Unused tank", json.dumps(config)
        )
        # Only tank unused: kept (marked), never an
        # empty dashboard.
        config = _build([_unused_device()])
        self.assertEqual(
            [v["title"] for v in config["views"]],
            ["Tropical (unused)"],
        )
        self.assertIn(
            "only tank", json.dumps(config)
        )

    def test_tank_appears_when_it_gets_real_readings(self):
        tropical = _unused_device()
        tropical["reading_values"]["temperature"] = 25.4
        config = _build([_device(), tropical])
        self.assertEqual(
            [v["title"] for v in config["views"]],
            ["Reef", "Tropical"],
        )
        # A slide alone also makes it used.
        tropical = _unused_device(slide_serial="ABC123")
        config = _build([_device(), tropical])
        self.assertEqual(len(config["views"]), 2)

    def test_detection_is_conservative(self):
        is_unused = dashboard_mod._is_unused_tank
        # No evidence dict: never hidden.
        self.assertFalse(is_unused({"name": "X"}))
        self.assertFalse(is_unused(_device()))
        self.assertTrue(is_unused(_unused_device()))
        # Expired slide is still a used tank.
        self.assertFalse(is_unused(_unused_device(
            slide_serial="ABC123", slide_days_left=0,
        )))
        self.assertFalse(is_unused(_unused_device(
            slide_expires="2026-01-01T00:00:00+00:00",
        )))
        self.assertFalse(is_unused(_unused_device(
            slide_days_left=12,
        )))
        # Spectrum data means a real tank.
        self.assertFalse(is_unused(_unused_device(
            has_spectrum_data=True,
        )))
        # One real reading anywhere means used.
        device = _unused_device()
        device["reading_values"]["lux"] = 120.0
        self.assertFalse(is_unused(device))
        # Exactly 20/pH 8 with nothing else is not enough.
        device = _unused_device(reading_values={
            "temperature": 20.0, "ph": 8.0,
        })
        self.assertFalse(is_unused(device))
        # Never read + no slide + no last reading: unused.
        device = _unused_device(reading_values={
            "temperature": None, "ph": None,
        })
        self.assertTrue(is_unused(device))
        # Never read but a last-reading time exists: used.
        device = _unused_device(
            reading_values={"temperature": None},
            has_last_reading=True,
        )
        self.assertFalse(is_unused(device))

    def test_compare_never_carries_unused_placeholder(self):
        config = _build(
            [_device(), _device("Home"), _unused_device()],
            dashboard_tank_compare="on",
            show_unused_tanks=True,
        )
        compare = [
            v for v in config["views"]
            if v["title"] == "Compare"
        ]
        self.assertEqual(len(compare), 1)
        names = [
            entity["name"]
            for card in _cards(compare[0])
            for entity in card["entities"]
        ]
        self.assertEqual(
            sorted(set(names)), ["Home", "Reef"]
        )

    def test_signature_flips_when_tank_becomes_used(self):
        def coordinator(values, slide_serial=None):
            device = api.SeneyeDevice(
                device_id="1",
                description="Tropical",
                type_code="3",
                slide_serial=slide_serial,
                readings={
                    key: api.Reading(key, curr=value)
                    for key, value in values.items()
                },
            )
            return types.SimpleNamespace(
                data={"1": device}, spectrum={}
            )

        placeholder = {
            "temperature": 20.0, "ph": 8.0, "nh3": 0.0,
        }
        before = dashboard_mod._device_signature(
            coordinator(placeholder)
        )
        # Ordinary placeholder-to-placeholder poll: same.
        self.assertEqual(
            before,
            dashboard_mod._device_signature(
                coordinator(dict(placeholder))
            ),
        )
        real = dict(placeholder, temperature=25.4)
        self.assertNotEqual(
            before,
            dashboard_mod._device_signature(
                coordinator(real)
            ),
        )
        self.assertNotEqual(
            before,
            dashboard_mod._device_signature(
                coordinator(placeholder, slide_serial="ABC")
            ),
        )


class LayoutTests(unittest.TestCase):
    def test_sections_view_equal_panel_top_normal(self):
        config = _build([_device()])
        view = config["views"][0]
        self.assertEqual(view["type"], "sections")
        self.assertEqual(view["max_columns"], 3)  # v0.5.28 Auto cap
        self.assertNotIn("cards", view)
        self.assertEqual(len(view["sections"]), 1)
        section = view["sections"][0]
        self.assertEqual(section["type"], "grid")
        self.assertEqual(section["column_span"], 3)
        cards = _cards(view)
        # Top card: full width, auto height, normal size.
        self.assertEqual(cards[0]["type"], "custom:seneye-card")
        self.assertEqual(
            cards[0]["grid_options"], {"columns": "full"}
        )
        panel = _panel(view)
        self.assertEqual(panel[0]["reading"], "temperature")
        # Every panel graph identical size, temperature
        # included: no huge first graph.
        self.assertEqual(
            {json.dumps(c["grid_options"], sort_keys=True)
             for c in panel},
            # v0.5.28: section spans 3 view columns, so
            # its inner grid is 36 units; 12-unit graphs
            # sit exactly 3 across.
            # v0.5.42: no fixed rows — fixed height made
            # the next card row overlap the graph.
            {'{"columns": 12, "min_columns": 6}'},
        )

    def test_dashboard_columns_picks(self):
        # v0.5.28 span-scaled: inner grid is
        # 12*max_columns units, panel graph is
        # 12*max_columns/across = 12 units in every
        # pick, so exactly `across` sit side by side.
        expected = {
            "auto": (3, 12),
            "2": (2, 12),
            "3": (3, 12),
            "4": (4, 12),
            3: (3, 12),
            "bogus": (3, 12),
            None: (3, 12),
        }
        for pick, (max_columns, panel_columns) in (
            expected.items()
        ):
            config = _build(
                [_device()], dashboard_columns=pick
            )
            view = config["views"][0]
            self.assertEqual(
                view["max_columns"], max_columns, pick
            )
            self.assertEqual(
                view["sections"][0]["column_span"],
                max_columns,
                pick,
            )
            for card in _panel(view):
                self.assertEqual(
                    card["grid_options"],
                    {"columns": panel_columns,
                     "min_columns": 6},
                    pick,
                )
        validate = dashboard_mod.validate_dashboard_columns
        self.assertEqual(validate(" 3 "), "3")
        self.assertEqual(validate(4), "4")
        self.assertEqual(validate("5"), "auto")

    def test_builtin_forms_sections_auto_stacked(self):
        config = _build([_device()], form="seneye")
        view = config["views"][0]
        self.assertEqual(view["type"], "sections")
        stacks = [
            c for c in _cards(view)
            if c["type"] == "vertical-stack"
        ]
        self.assertTrue(stacks)
        # Auto built-in: stacked full width of the
        # 36-unit (span 3) inner grid.
        self.assertTrue(all(
            c["grid_options"]["columns"] == 36
            for c in stacks
        ))
        config = _build(
            [_device()], form="seneye",
            dashboard_columns="3",
        )
        stacks = [
            c for c in _cards(config["views"][0])
            if c["type"] == "vertical-stack"
        ]
        self.assertTrue(all(
            c["grid_options"] == {"columns": 12}
            for c in stacks
        ))

    def test_single_graph_full_width(self):
        config = _build(
            [_device()], dashboard_graph_style="single",
            dashboard_columns="4",
        )
        panel = _panel(config["views"][0])
        self.assertEqual(len(panel), 1)
        self.assertEqual(
            panel[0]["grid_options"],
            {"columns": "full"},
        )


class GraphStatsTests(unittest.TestCase):
    def test_show_stats_only_when_picked(self):
        config = _build([_device()])
        for card in _panel(config["views"][0]):
            self.assertNotIn("show_stats", card)
        for style in ("panel", "single"):
            config = _build(
                [_device()],
                dashboard_graph_style=style,
                dashboard_graph_stats=True,
            )
            panel = _panel(config["views"][0])
            self.assertTrue(panel, style)
            for card in panel:
                self.assertIs(card["show_stats"], True, style)
        config = _build(
            [_device()],
            dashboard_graph_style="off",
            dashboard_graph_stats=True,
        )
        self.assertNotIn("show_stats", json.dumps(config))


class ConfigureTests(unittest.TestCase):
    def _flow(self, options=None):
        return (
            config_flow.SeneyeConfigFlow
            .async_get_options_flow(
                FakeEntry(options=options or {})
            )
        )

    def test_dashboard_step_new_picks(self):
        created = asyncio.run(self._flow().async_step_dashboard({
            "show_unused_tanks": True,
            "dashboard_columns": "3",
        }))
        self.assertIs(created["data"]["show_unused_tanks"], True)
        self.assertEqual(
            created["data"]["dashboard_columns"], "3"
        )
        # Defaults: hidden unused, auto columns.
        created = asyncio.run(
            self._flow().async_step_dashboard({})
        )
        self.assertIs(
            created["data"]["show_unused_tanks"], False
        )
        self.assertEqual(
            created["data"]["dashboard_columns"], "auto"
        )
        # Stored picks survive a partial save.
        created = asyncio.run(
            self._flow({
                "show_unused_tanks": True,
                "dashboard_columns": "4",
            }).async_step_dashboard({})
        )
        self.assertIs(created["data"]["show_unused_tanks"], True)
        self.assertEqual(
            created["data"]["dashboard_columns"], "4"
        )
        # Invalid picks error, never silently save a default.
        result = asyncio.run(
            self._flow().async_step_dashboard({
                "dashboard_columns": "7",
            })
        )
        self.assertEqual(result["type"], "form")
        self.assertIn("dashboard_columns", result["errors"])
        result = asyncio.run(
            self._flow().async_step_dashboard({
                "show_unused_tanks": "yes",
            })
        )
        self.assertEqual(result["type"], "form")
        self.assertIn("show_unused_tanks", result["errors"])

    def test_graphs_step_graph_stats(self):
        created = asyncio.run(self._flow().async_step_graphs({
            "dashboard_graph_stats": True,
        }))
        self.assertIs(
            created["data"]["dashboard_graph_stats"], True
        )
        created = asyncio.run(self._flow().async_step_graphs({}))
        self.assertIs(
            created["data"]["dashboard_graph_stats"], False
        )
        result = asyncio.run(self._flow().async_step_graphs({
            "dashboard_graph_stats": "on",
        }))
        self.assertEqual(result["type"], "form")
        self.assertIn(
            "dashboard_graph_stats", result["errors"]
        )

    def test_settings_from_options(self):
        settings = dashboard_mod.DashboardSettings.from_options(
            {}
        )
        self.assertFalse(settings.show_unused_tanks)
        self.assertEqual(settings.dashboard_columns, "auto")
        self.assertFalse(settings.graph_stats)
        settings = dashboard_mod.DashboardSettings.from_options({
            "show_unused_tanks": True,
            "dashboard_columns": "2",
            "dashboard_graph_stats": True,
        })
        self.assertTrue(settings.show_unused_tanks)
        self.assertEqual(settings.dashboard_columns, "2")
        self.assertTrue(settings.graph_stats)
        # Corrupt stored values recover to defaults.
        settings = dashboard_mod.DashboardSettings.from_options({
            "show_unused_tanks": "junk",
            "dashboard_columns": "9",
            "dashboard_graph_stats": "junk",
        })
        self.assertFalse(settings.show_unused_tanks)
        self.assertEqual(settings.dashboard_columns, "auto")
        self.assertFalse(settings.graph_stats)

    def test_strings_labels_and_identical_files(self):
        texts = [
            (COMPONENT / name).read_text()
            for name in ("strings.json", "translations/en.json")
        ]
        self.assertEqual(texts[0], texts[1])
        steps = json.loads(texts[0])["options"]["step"]
        for step, field in (
            ("dashboard", "show_unused_tanks"),
            ("dashboard", "dashboard_columns"),
            ("graphs", "dashboard_graph_stats"),
        ):
            self.assertTrue(
                steps[step]["data"][field].strip(), field
            )
            self.assertTrue(
                steps[step]["data_description"][field].strip(),
                field,
            )


if __name__ == "__main__":
    unittest.main()
