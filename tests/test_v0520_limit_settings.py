"""v0.5.20 reporter limit settings (simulated, no HA install).

MankiniChykan, issue #2: "Need to shorten names a bit and
ad a few more settings. Also corresponding limit lines on
graphs" — NH4 max/warning, NH3 warning, PAR/Lux/Kelvin
min/max, short names that do not truncate on the device
page, warning zone amber, light limits never banner.
"""

import asyncio
import json
import os
import pathlib
import shutil
import subprocess
import types
import unittest
from datetime import datetime, timezone

import test_ha_wiring as wiring

view_cards = wiring.view_cards

api = wiring.api
const = wiring.const
dashboard_mod = wiring.dashboard_mod
number_mod = wiring.number_mod
sensor_mod = wiring.sensor_mod
FakeEntry = wiring.FakeEntry
FakeHass = wiring.FakeHass

ROOT = pathlib.Path(__file__).resolve().parent.parent
CARD_JS = (
    ROOT / "custom_components" / "seneye" / "frontend"
    / "seneye-card.js"
)


def _device(type_code="3", readings=None):
    keys = readings or (
        "temperature", "ph", "nh3", "nh4", "o2", "par", "lux",
        "kelvin",
    )
    return api.SeneyeDevice(
        device_id="1",
        description="Reef 6 Foot",
        type_code=type_code,
        last_experiment=datetime.now(timezone.utc),
        readings={key: api.Reading(key, curr=1.0) for key in keys},
    )


def _coordinator(device):
    return types.SimpleNamespace(
        data={"1": device},
        last_update_success=True,
        range_values={},
        async_add_listener=lambda callback: lambda: None,
        async_update_listeners=lambda: None,
    )


def _build(options, device=None):
    device = device or _device()
    entry = FakeEntry(options=options)
    coordinator = _coordinator(device)
    entry.runtime_data = coordinator
    sensors, numbers = [], []
    asyncio.run(sensor_mod.async_setup_entry(
        FakeHass([entry]), entry, sensors.extend))
    asyncio.run(number_mod.async_setup_entry(
        FakeHass([entry]), entry, numbers.extend))
    for entity in numbers:
        entity.async_write_ha_state = lambda: None
    lines = {
        entity.entity_description.key: entity
        for entity in sensors
        if isinstance(entity, sensor_mod.SeneyeRangeSensor)
    }
    settings = {entity._line_key: entity for entity in numbers}
    return coordinator, lines, settings


CONFIRMED_REEF = {
    "graph_ranges": "reef",
    "graph_ranges_confirmed": True,
}


class ShortNameTests(unittest.TestCase):
    def test_short_names_and_stable_unique_ids(self):
        _coordinator_, lines, settings = _build(CONFIRMED_REEF)
        expected = {
            "temperature_safe_min": "Temp min limit",
            "temperature_safe_max": "Temp max limit",
            "ph_safe_min": "pH min limit",
            "ph_safe_max": "pH max limit",
            "nh3_warning": "NH3 warning",
            "nh3_safe_max": "NH3 max limit",
            "nh4_warning": "NH4 warning",
            "nh4_safe_max": "NH4 max limit",
            "o2_safe_min": "O2 min limit",
            "par_safe_min": "PAR min limit",
            "par_safe_max": "PAR max limit",
            "lux_safe_min": "Lux min limit",
            "lux_safe_max": "Lux max limit",
            "kelvin_safe_min": "Kelvin min limit",
            "kelvin_safe_max": "Kelvin max limit",
        }
        self.assertEqual(set(lines), set(expected))
        self.assertEqual(set(settings), set(expected))
        for key, name in expected.items():
            self.assertEqual(lines[key].entity_description.name, name)
            self.assertEqual(settings[key]._attr_name, name)
            # Unique ids keep the line key: renaming the
            # display never orphans an existing entity.
            self.assertIn(key, lines[key]._attr_unique_id)
            self.assertIn(key + "_setting",
                          settings[key]._attr_unique_id)


class DefaultValueTests(unittest.TestCase):
    def test_reef_defaults_are_reporter_setpoints(self):
        _c, lines, settings = _build(CONFIRMED_REEF)
        # NH4 displays ppb by default: 0.1/0.25 ppm shown
        # as 100/250 ppb, same unit as the NH4 sensor.
        self.assertEqual(settings["nh4_warning"].native_value, 100.0)
        self.assertEqual(settings["nh4_safe_max"].native_value, 250.0)
        self.assertEqual(
            settings["nh4_warning"]._attr_native_unit_of_measurement,
            "ppb",
        )
        self.assertEqual(lines["nh4_warning"].native_value, 100.0)
        self.assertEqual(lines["nh4_safe_max"].native_value, 250.0)
        self.assertEqual(settings["nh3_warning"].native_value, 0.02)
        self.assertEqual(settings["par_safe_min"].native_value, 30.0)
        self.assertEqual(settings["par_safe_max"].native_value, 50.0)
        self.assertEqual(settings["lux_safe_min"].native_value, 1200.0)
        self.assertEqual(settings["lux_safe_max"].native_value, 3000.0)
        self.assertEqual(
            settings["kelvin_safe_min"].native_value, 5000.0)
        self.assertEqual(
            settings["kelvin_safe_max"].native_value, 7500.0)
        self.assertEqual(
            settings["par_safe_min"]._attr_native_unit_of_measurement,
            "µmol/s·m²",
        )
        self.assertEqual(
            settings["lux_safe_min"]._attr_native_unit_of_measurement,
            "lx",
        )
        self.assertEqual(
            settings["kelvin_safe_min"]
            ._attr_native_unit_of_measurement,
            "K",
        )

    def test_freshwater_defaults(self):
        _c, _lines, settings = _build({
            "graph_ranges": "freshwater",
            "graph_ranges_confirmed": True,
        })
        self.assertEqual(settings["nh3_warning"].native_value, 0.01)
        self.assertEqual(settings["nh4_warning"].native_value, 50.0)
        self.assertEqual(settings["nh4_safe_max"].native_value, 250.0)
        self.assertEqual(settings["par_safe_min"].native_value, 20.0)
        self.assertEqual(settings["par_safe_max"].native_value, 60.0)
        self.assertEqual(settings["lux_safe_min"].native_value, 1000.0)
        self.assertEqual(settings["lux_safe_max"].native_value, 4000.0)
        self.assertEqual(
            settings["kelvin_safe_min"].native_value, 4500.0)
        self.assertEqual(
            settings["kelvin_safe_max"].native_value, 6500.0)

    def test_stored_original_six_never_overwritten(self):
        # Tweaks saved under the old six settings restore
        # exactly; the new settings take preset defaults.
        _c, lines, settings = _build(CONFIRMED_REEF)
        stored = {
            "temperature_safe_min": 27.4,
            "temperature_safe_max": 28.5,
            "ph_safe_min": 6.8,
            "ph_safe_max": 7.8,
            "nh3_safe_max": 0.04,
            "o2_safe_min": 6.0,
        }
        for key, value in stored.items():
            entity = settings[key]
            entity._last_state = types.SimpleNamespace(
                attributes={
                    "canonical_value": value,
                    "preset": "reef",
                }
            )
            asyncio.run(entity.async_added_to_hass())
        for key, value in stored.items():
            self.assertEqual(settings[key].native_value, value, key)
            self.assertEqual(lines[key].native_value, value, key)
        self.assertEqual(settings["nh3_warning"].native_value, 0.02)
        self.assertEqual(settings["nh4_safe_max"].native_value, 250.0)
        self.assertEqual(settings["par_safe_max"].native_value, 50.0)


class Nh4UnitTests(unittest.TestCase):
    def test_ppb_mode_set_and_line_agree(self):
        _c, lines, settings = _build(CONFIRMED_REEF)
        asyncio.run(settings["nh4_warning"].async_set_native_value(150))
        self.assertEqual(settings["nh4_warning"].native_value, 150.0)
        self.assertEqual(lines["nh4_warning"].native_value, 150.0)
        self.assertEqual(settings["nh4_warning"]._attr_native_step, 1.0)
        self.assertEqual(
            settings["nh4_warning"]._attr_native_max_value, 1000.0)

    def test_ppm_mode_set_and_line_agree(self):
        _c, lines, settings = _build({
            **CONFIRMED_REEF, "nh4_unit": "ppm",
        })
        self.assertEqual(settings["nh4_warning"].native_value, 0.1)
        self.assertEqual(settings["nh4_safe_max"].native_value, 0.25)
        self.assertEqual(
            settings["nh4_warning"]._attr_native_unit_of_measurement,
            "ppm",
        )
        asyncio.run(
            settings["nh4_warning"].async_set_native_value(0.15))
        self.assertAlmostEqual(
            settings["nh4_warning"].native_value, 0.15)
        self.assertAlmostEqual(lines["nh4_warning"].native_value, 0.15)
        self.assertEqual(
            lines["nh4_warning"]
            .entity_description.native_unit_of_measurement,
            "ppm",
        )

    def test_warning_pair_guard_allows_equal_not_crossed(self):
        _c, _lines, settings = _build(CONFIRMED_REEF)
        # Reef NH3 warning sits on the existing 0.02 max;
        # raising the max to the reporter's 0.04 then works.
        asyncio.run(settings["nh3_safe_max"].async_set_native_value(0.04))
        asyncio.run(settings["nh3_warning"].async_set_native_value(0.04))
        with self.assertRaises(Exception):
            asyncio.run(
                settings["nh3_warning"].async_set_native_value(0.05))
        with self.assertRaises(Exception):
            asyncio.run(
                settings["nh3_safe_max"].async_set_native_value(0.03))
        with self.assertRaises(Exception):
            asyncio.run(
                settings["par_safe_min"].async_set_native_value(60))


class ModelGateTests(unittest.TestCase):
    def test_home_pond_get_no_par_limits(self):
        device = _device(
            type_code="1",
            readings=(
                "temperature", "ph", "nh3", "nh4", "o2", "light",
                "lux", "kelvin",
            ),
        )
        _c, lines, settings = _build(CONFIRMED_REEF, device)
        self.assertNotIn("par_safe_min", lines)
        self.assertNotIn("par_safe_max", settings)
        self.assertIn("lux_safe_min", settings)
        self.assertIn("kelvin_safe_max", lines)
        self.assertIn("nh4_warning", settings)


class DashboardLimitTests(unittest.TestCase):
    def _devices(self):
        keys = (
            list(dashboard_mod.READING_TITLES)
            + list(const.RANGE_LINE_KEYS)
        )
        return [{
            "name": "Reef",
            "entities": {key: f"sensor.reef_{key}" for key in keys},
            "range_confirmed": True,
            "range_values": dict(const.RANGE_PRESET_VALUES["reef"]),
        }]

    def test_banner_water_max_only_never_light_or_warning(self):
        config = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1", self._devices())
        banner = view_cards(config["views"][0])[0]
        conditions = banner["conditions"][0]["conditions"]
        text = str(conditions)
        self.assertIn("sensor.reef_nh4_safe_max", text)
        for absent in ("warning", "par_safe", "lux_safe",
                       "kelvin_safe"):
            self.assertNotIn(absent, text)

    def test_builtin_graphs_carry_new_lines_amber_warning(self):
        config = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1", self._devices())
        graphs = {}
        for card in view_cards(config["views"][0]):
            stack = card.get("cards", [card])
            for sub in stack:
                if sub.get("type") == "history-graph":
                    graphs[sub["entities"][0]["name"]] = sub
        nh4 = graphs["Ammonium (NH4)"]["entities"]
        self.assertEqual(
            [e["name"] for e in nh4],
            ["Ammonium (NH4)", "Your warning", "Your limit max"],
        )
        self.assertEqual(
            nh4[1]["color"], dashboard_mod._RANGE_WARNING_COLOR)
        for title in ("PAR", "Lux", "Kelvin"):
            self.assertEqual(
                [e["name"] for e in graphs[title]["entities"]],
                [title, "Your limit min", "Your limit max"],
                title,
            )


    def test_card_forms_carry_limit_entities(self):
        config = dashboard_mod.build_dashboard_config(
            "card", "entry-1", self._devices())
        full = view_cards(config["views"][0])[0]["entities"]
        config = dashboard_mod.build_dashboard_config(
            "card_set", "entry-1", self._devices())
        cards = {
            card["type"]: card
            for card in view_cards(config["views"][0])
            if card["type"].startswith("custom:")
        }
        for key in const.RANGE_LINE_KEYS:
            self.assertIn(key, full)
        light = cards["custom:seneye-light-card"]["entities"]
        for key in ("par_safe_min", "par_safe_max", "lux_safe_min",
                    "lux_safe_max", "kelvin_safe_min",
                    "kelvin_safe_max"):
            self.assertIn(key, light)
        self.assertNotIn("temperature_safe_min", light)
        self.assertNotIn("nh4_warning", light)

    def test_editor_offers_new_limit_pickers(self):
        js = CARD_JS.read_text()
        for key in const.RANGE_LINE_KEYS:
            self.assertIn(f'["{key}",', js)
            self.assertIn(f'"{key}_setting"', js)


CARD_HARNESS = r"""
const fs = require("fs");
class FakeEl {
  constructor() { this._html = ""; }
  set innerHTML(html) { this._html = html; }
  get innerHTML() { return this._html; }
  querySelectorAll() { return []; }
  querySelector() { return null; }
  addEventListener() {}
}
class HTMLElement extends FakeEl {
  attachShadow() { this.shadowRoot = new FakeEl(); return this.shadowRoot; }
  dispatchEvent() { return true; }
}
global.HTMLElement = HTMLElement;
global.CustomEvent = class {
  constructor(type, init) { this.type = type; this.detail = init.detail; }
};
global.window = globalThis;
global.confirm = () => true;
const registry = new Map([["home-assistant", class {}],
  ["ha-entity-picker", class {}]]);
global.customElements = {
  get: (tag) => registry.get(tag),
  define: (tag, cls) => registry.set(tag, cls),
  whenDefined: () => Promise.resolve(),
};
global.document = { createElement: (tag) => new (registry.get(tag))() };
eval(fs.readFileSync(process.argv[1], "utf8"));

const st = (state, attributes = {}) =>
  ({ state: String(state), attributes });
const lim = (state) => st(state, { confirmed: true });
function card(entities, states, readings) {
  const c = document.createElement("seneye-card");
  c.setConfig({ type: "custom:seneye-card", entities, readings });
  c.hass = { language: "en", states };
  return c;
}
const out = {};
// NH4 in warning zone: amber tile, no alert strip.
out.nh4Warn = (() => {
  const c = card(
    { nh4: "sensor.nh4", nh4_warning: "sensor.nh4w",
      nh4_safe_max: "sensor.nh4m" },
    { "sensor.nh4": st(150, { unit_of_measurement: "ppb" }),
      "sensor.nh4w": lim(100), "sensor.nh4m": lim(250) },
    ["nh4"]);
  const html = c.shadowRoot.innerHTML;
  return { warn: html.includes('class="tile warn"'),
    alert: html.includes('class="alert"') };
})();
// NH4 above max: red tile and alert.
out.nh4Bad = (() => {
  const c = card(
    { nh4: "sensor.nh4", nh4_warning: "sensor.nh4w",
      nh4_safe_max: "sensor.nh4m" },
    { "sensor.nh4": st(300, { unit_of_measurement: "ppb" }),
      "sensor.nh4w": lim(100), "sensor.nh4m": lim(250) },
    ["nh4"]);
  const html = c.shadowRoot.innerHTML;
  return { bad: html.includes('class="tile bad"'),
    alert: html.includes("Outside your user limits") };
})();
// PAR 0 at night is darkness: neutral tile (v0.5.31),
// never an alert. Nonzero below-min still colours bad
// (covered in test_v0531_kelvin_dark.py).
out.parLow = (() => {
  const c = card(
    { par: "sensor.par", par_safe_min: "sensor.parmin",
      par_safe_max: "sensor.parmax" },
    { "sensor.par": st(0), "sensor.parmin": lim(30),
      "sensor.parmax": lim(50) },
    ["par"]);
  const html = c.shadowRoot.innerHTML;
  return { bad: html.includes('class="tile bad"'),
    alert: html.includes('class="alert"') };
})();
// Old hand-made card, no new limit entities: plain tile.
out.parPlain = (() => {
  const c = card({ par: "sensor.par" },
    { "sensor.par": st(40) }, ["par"]);
  const html = c.shadowRoot.innerHTML;
  return { unknown: html.includes('class="tile unknown"'),
    parNotChecked: /PAR[^<]*user limits not checked/.test(html) };
})();
// NH4 graph: warning + max lines labelled, amber gradient.
out.nh4Graph = (() => {
  const c = card(
    { nh4: "sensor.nh4", nh4_warning: "sensor.nh4w",
      nh4_safe_max: "sensor.nh4m" },
    { "sensor.nh4": st(150), "sensor.nh4w": lim(100),
      "sensor.nh4m": lim(250) },
    ["nh4"]);
  const now = Date.now();
  c._historyKey = "nh4";
  c._history = { points: [[now - 3600000, 50], [now, 150]],
    windowStart: now - 86400000, windowEnd: now };
  const html = c._historyPanel();
  return { warning: html.includes("Your warning 100"),
    max: html.includes("Your limit max 250"),
    amber: html.includes("#fb8c00") };
})();
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(
    shutil.which("node") or os.environ.get("SENEYE_REQUIRE_NODE"),
    "node absent",
)
class CardLimitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        proc = subprocess.run(
            ["node", "-e", CARD_HARNESS, str(CARD_JS)],
            capture_output=True, text=True, timeout=60,
        )
        assert proc.returncode == 0, proc.stderr
        cls.out = json.loads(proc.stdout.strip().splitlines()[-1])

    def test_nh4_warning_zone_amber_no_alert(self):
        self.assertTrue(self.out["nh4Warn"]["warn"])
        self.assertFalse(self.out["nh4Warn"]["alert"])

    def test_nh4_above_max_alerts(self):
        self.assertTrue(self.out["nh4Bad"]["bad"])
        self.assertTrue(self.out["nh4Bad"]["alert"])

    def test_light_below_min_never_alerts(self):
        # v0.5.31: PAR 0 is lights-off darkness, neutral.
        self.assertFalse(self.out["parLow"]["bad"])
        self.assertFalse(self.out["parLow"]["alert"])

    def test_old_card_without_new_limits_stays_plain(self):
        self.assertFalse(self.out["parPlain"]["unknown"])
        self.assertFalse(self.out["parPlain"]["parNotChecked"])

    def test_nh4_graph_warning_line(self):
        self.assertTrue(all(self.out["nh4Graph"].values()))


if __name__ == "__main__":
    unittest.main()
