"""Device trigger tests using small HA stubs (no HA install)."""

import asyncio
import importlib
import importlib.util
import json
import pathlib
import sys
import types
import unittest
from dataclasses import dataclass

ROOT = pathlib.Path(__file__).resolve().parent.parent
COMPONENT = ROOT / "custom_components" / "seneye"


def _module(name, **attrs):
    module = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(module, key, value)
    sys.modules[name] = module
    return module


def _install_stubs():
    if "seneye_dt_pkg" in sys.modules:
        return sys.modules["seneye_dt_pkg"]

    vol = _module("voluptuous")

    class _Key:
        def __init__(self, key, default=None):
            self.key = key
            self.default = default

        def __hash__(self):
            return hash(self.key)

        def __eq__(self, other):
            return isinstance(other, _Key) and self.key == other.key

    class _Schema:
        def __init__(self, schema):
            self.schema = schema

        def extend(self, extra):
            return _Schema({**self.schema, **extra})

    vol.Schema = _Schema
    vol.Required = _Key
    vol.Optional = _Key
    vol.In = lambda values: ("in", tuple(values))

    ha = _module("homeassistant")
    ha.__path__ = []
    components = _module("homeassistant.components")
    components.__path__ = []
    helpers = _module("homeassistant.helpers")
    helpers.__path__ = []

    _module(
        "homeassistant.const",
        CONF_ABOVE="above",
        CONF_BELOW="below",
        CONF_DEVICE_ID="device_id",
        CONF_DOMAIN="domain",
        CONF_ENTITY_ID="entity_id",
        CONF_FOR="for",
        CONF_PLATFORM="platform",
        CONF_TYPE="type",
    )
    _module(
        "homeassistant.core",
        CALLBACK_TYPE=object,
        HomeAssistant=object,
    )
    _module(
        "homeassistant.helpers.config_validation",
        positive_time_period_dict=lambda value: value,
    )
    _module(
        "homeassistant.helpers.trigger",
        TriggerActionType=object,
        TriggerInfo=dict,
    )
    _module("homeassistant.helpers.typing", ConfigType=dict)

    @dataclass
    class RegistryEntry:
        entity_id: str
        unique_id: str
        platform: str = "seneye"
        device_id: str = "dev-1"

    class FakeRegistry:
        def __init__(self, entries):
            self.entries = entries

    registry_holder = {"registry": FakeRegistry([])}
    _module(
        "homeassistant.helpers.entity_registry",
        RegistryEntry=RegistryEntry,
        async_get=lambda hass: registry_holder["registry"],
        async_entries_for_device=lambda registry, device_id: [
            entry
            for entry in registry.entries
            if entry.device_id == device_id
        ],
    )

    class InvalidDeviceAutomationConfig(Exception):
        pass

    _module("homeassistant.components.device_automation", DEVICE_TRIGGER_BASE_SCHEMA=_Schema({}))
    sys.modules["homeassistant.components.device_automation"].__path__ = []
    _module(
        "homeassistant.components.device_automation.exceptions",
        InvalidDeviceAutomationConfig=InvalidDeviceAutomationConfig,
    )

    attached = []

    def _trigger_module(name, platform):
        async def async_attach_trigger(
            hass, config, action, automation_info, platform_type=None
        ):
            attached.append((platform, config, platform_type))
            return lambda: None

        return _module(
            name,
            CONF_PLATFORM="platform",
            CONF_ENTITY_ID="entity_id",
            CONF_ABOVE="above",
            CONF_BELOW="below",
            CONF_TO="to",
            TRIGGER_SCHEMA=lambda config: config,
            async_attach_trigger=async_attach_trigger,
        )

    homeassistant_pkg = _module("homeassistant.components.homeassistant")
    homeassistant_pkg.__path__ = []
    triggers_pkg = _module("homeassistant.components.homeassistant.triggers")
    triggers_pkg.__path__ = []
    triggers_pkg.state = _trigger_module(
        "homeassistant.components.homeassistant.triggers.state", "state"
    )
    triggers_pkg.numeric_state = _trigger_module(
        "homeassistant.components.homeassistant.triggers.numeric_state",
        "numeric_state",
    )

    package = types.ModuleType("seneye_dt_pkg")
    package.__path__ = [str(COMPONENT)]
    sys.modules["seneye_dt_pkg"] = package
    for name in ("const", "device_trigger"):
        spec = importlib.util.spec_from_file_location(
            f"seneye_dt_pkg.{name}", COMPONENT / f"{name}.py"
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules[f"seneye_dt_pkg.{name}"] = module
        spec.loader.exec_module(module)
        setattr(package, name, module)
    package._registry_holder = registry_holder
    package._attached = attached
    package._entry_cls = RegistryEntry
    package._invalid = InvalidDeviceAutomationConfig
    return package


pkg = _install_stubs()
device_trigger = pkg.device_trigger


def _entries(*keys, device_id="dev-1"):
    domains = {
        "disconnected": "binary_sensor",
        "out_of_water": "binary_sensor",
        "wrong_slide": "binary_sensor",
        "slide_expired": "binary_sensor",
        "stale_readings": "binary_sensor",
    }
    entries = []
    for key in keys:
        if key.endswith("_setting"):
            domain = "number"
        else:
            domain = domains.get(key, "sensor")
        entries.append(
            pkg._entry_cls(
                entity_id=f"{domain}.reef_{key}",
                unique_id=f"entry_tank1_{key}",
                device_id=device_id,
            )
        )
    return entries


FULL_KEYS = [
    "disconnected", "out_of_water", "wrong_slide", "slide_expired",
    "stale_readings", "slide_days_left",
    "temperature", "ph", "nh3", "o2",
    "temperature_safe_min_setting", "temperature_safe_max_setting",
    "ph_safe_min_setting", "ph_safe_max_setting",
    "nh3_safe_max_setting", "o2_safe_min_setting",
    # Decoys that must not satisfy a shorter key by suffix.
    "temperature_safe_min", "temperature_safe_max",
]


class _FakeStates:
    """hass.states stand-in: confirmed attribute per entity."""

    def __init__(self):
        self.confirmed = {}

    def get(self, entity_id):
        if entity_id not in self.confirmed:
            return None
        return types.SimpleNamespace(
            attributes={"confirmed": self.confirmed[entity_id]}
        )


class _FakeHass:
    def __init__(self):
        self.states = _FakeStates()


class DeviceTriggerTests(unittest.TestCase):
    def setUp(self):
        pkg._attached.clear()
        pkg._registry_holder["registry"].entries = _entries(*FULL_KEYS)
        # Confirmed user limits by default (Group 6): limit
        # triggers only exist for a confirmed preset.
        self.hass = _FakeHass()
        for key in FULL_KEYS:
            if key.endswith("_setting"):
                self.hass.states.confirmed[
                    f"number.reef_{key}"
                ] = True

    def _types(self, device_id="dev-1"):
        triggers = asyncio.run(
            device_trigger.async_get_triggers(self.hass, device_id)
        )
        for trigger in triggers:
            self.assertEqual(trigger["platform"], "device")
            self.assertEqual(trigger["domain"], "seneye")
            self.assertEqual(trigger["device_id"], device_id)
        return [trigger["type"] for trigger in triggers]

    def test_full_tank_lists_every_trigger(self):
        self.assertEqual(
            self._types(), list(device_trigger.TRIGGER_TYPES)
        )

    def test_ranges_off_hides_range_triggers_only(self):
        pkg._registry_holder["registry"].entries = _entries(
            *[k for k in FULL_KEYS if not k.endswith("_setting")]
        )
        types = self._types()
        self.assertIn("disconnected", types)
        self.assertIn("slide_days_low", types)
        self.assertFalse(
            [t for t in types if t.endswith("_crossed")], types
        )

    def test_unreported_reading_hides_its_range_triggers(self):
        pkg._registry_holder["registry"].entries = _entries(
            *[k for k in FULL_KEYS if k != "ph"]
        )
        types = self._types()
        self.assertNotIn("ph_safe_min_crossed", types)
        self.assertIn("temperature_safe_max_crossed", types)

    def test_other_device_and_platform_ignored(self):
        entries = _entries("disconnected", device_id="dev-2")
        entries += _entries("out_of_water")
        entries[-1].platform = "other"
        pkg._registry_holder["registry"].entries = entries
        self.assertEqual(self._types(), [])

    def _attach(self, trigger_type, **extra):
        config = {
            "platform": "device",
            "domain": "seneye",
            "device_id": "dev-1",
            "type": trigger_type,
            **extra,
        }
        asyncio.run(
            device_trigger.async_attach_trigger(
                self.hass, config, lambda *a: None, {}
            )
        )
        self.assertEqual(len(pkg._attached), 1)
        return pkg._attached[0]

    def test_problem_trigger_delegates_to_state_on(self):
        platform, config, platform_type = self._attach("out_of_water")
        self.assertEqual(platform, "state")
        self.assertEqual(platform_type, "device")
        self.assertEqual(
            config,
            {
                "platform": "state",
                "entity_id": "binary_sensor.reef_out_of_water",
                "to": "on",
            },
        )

    def test_slide_days_low_below_seven(self):
        platform, config, _ = self._attach("slide_days_low")
        self.assertEqual(platform, "numeric_state")
        self.assertEqual(config["entity_id"], "sensor.reef_slide_days_left")
        self.assertEqual(config["below"], 7)

    def test_range_trigger_uses_number_entity_threshold(self):
        _, config, _ = self._attach("temperature_safe_max_crossed")
        self.assertEqual(config["entity_id"], "sensor.reef_temperature")
        # Entity threshold, not a baked-in number: tweaking the
        # range number moves the trigger.
        self.assertEqual(
            config["above"], "number.reef_temperature_safe_max_setting"
        )
        pkg._attached.clear()
        _, config, _ = self._attach("o2_safe_min_crossed")
        self.assertEqual(config["entity_id"], "sensor.reef_o2")
        self.assertEqual(
            config["below"], "number.reef_o2_safe_min_setting"
        )

    def test_for_passes_through(self):
        _, config, _ = self._attach(
            "stale_readings", **{"for": {"minutes": 10}}
        )
        self.assertEqual(config["for"], {"minutes": 10})

    def test_missing_entity_fails_loudly(self):
        pkg._registry_holder["registry"].entries = _entries("temperature")
        with self.assertRaises(pkg._invalid):
            self._attach("temperature_safe_max_crossed")

    def test_unconfirmed_limits_hide_and_block_range_triggers(self):
        # Group 6: an unconfirmed suggestion never judges, so
        # its triggers are neither offered nor attachable;
        # problem/slide triggers are unaffected.
        for entity_id in list(self.hass.states.confirmed):
            self.hass.states.confirmed[entity_id] = False
        types = self._types()
        self.assertIn("disconnected", types)
        self.assertIn("slide_days_low", types)
        self.assertFalse(
            [t for t in types if t.endswith("_crossed")], types
        )
        with self.assertRaises(pkg._invalid):
            self._attach("temperature_safe_max_crossed")
        # Missing state entirely: also not offered/blocked.
        self.hass.states.confirmed.clear()
        self.assertFalse(
            [t for t in self._types() if t.endswith("_crossed")]
        )
        with self.assertRaises(pkg._invalid):
            self._attach("o2_safe_min_crossed")

    def test_strings_cover_every_trigger_type(self):
        for name in ("strings.json", "translations/en.json"):
            data = json.loads((COMPONENT / name).read_text())
            labels = data["device_automation"]["trigger_type"]
            self.assertEqual(
                set(labels), set(device_trigger.TRIGGER_TYPES), name
            )
            self.assertTrue(all(labels.values()), name)
        self.assertEqual(
            (COMPONENT / "strings.json").read_bytes(),
            (COMPONENT / "translations/en.json").read_bytes(),
        )


if __name__ == "__main__":
    unittest.main()
