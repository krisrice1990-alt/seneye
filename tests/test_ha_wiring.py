"""HA-shaped wiring tests using small stubs (no HA install needed)."""

import asyncio
import copy
import enum
import importlib
import importlib.util
import json
import pathlib
import sys
import types
import unittest
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
COMPONENT = ROOT / "custom_components" / "seneye"


def view_cards(view):
    """All top-level cards in a generated view, in order.

    Generated views are HA sections views
    (sections[].cards); flatten them. A plain cards
    view (hand-built fixture) passes through.
    """
    if "sections" in view:
        return [
            card
            for section in view["sections"]
            for card in section.get("cards") or []
        ]
    return list(view.get("cards") or [])


def _module(name, **attrs):
    module = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(module, key, value)
    sys.modules[name] = module
    return module


def _install_stubs():
    if "seneye_pkg" in sys.modules:
        return sys.modules["seneye_pkg"]

    # voluptuous stub: only Schema/Required/Optional shape matters.
    vol = _module("voluptuous")

    class _Key:
        def __init__(self, key, default=None, description=None):
            self.key = key
            self.default = default
            self.description = description

        def __hash__(self):
            return hash(self.key)

        def __eq__(self, other):
            return isinstance(other, _Key) and self.key == other.key

    vol.Schema = lambda schema: schema
    vol.Required = _Key
    vol.Optional = _Key

    ha = _module("homeassistant")
    ha.__path__ = []

    class ConfigEntryState(enum.Enum):
        LOADED = "loaded"
        SETUP_ERROR = "setup_error"

    class ConfigFlow:
        def __init_subclass__(cls, domain=None, **kwargs):
            super().__init_subclass__(**kwargs)
            cls._domain = domain

        async def async_set_unique_id(self, unique_id):
            self.unique_id = unique_id

        def _abort_if_unique_id_configured(self):
            return None

        def async_create_entry(self, title=None, data=None, options=None):
            return {
                "type": "create_entry",
                "title": title,
                "data": data,
                "options": options,
            }

        def async_show_form(self, step_id=None, data_schema=None, errors=None):
            return {
                "type": "form",
                "step_id": step_id,
                "data_schema": data_schema,
                "errors": errors or {},
            }

        def async_show_menu(self, step_id=None, menu_options=None):
            return {
                "type": "menu",
                "step_id": step_id,
                "menu_options": menu_options,
            }

        def async_abort(self, reason=None):
            return {"type": "abort", "reason": reason}

        def _get_reauth_entry(self):
            return self._reauth_entry

        def _get_reconfigure_entry(self):
            return self._reconfigure_entry

    class OptionsFlow:
        def async_create_entry(self, data=None):
            return {"type": "create_entry", "data": data}

        def async_show_form(self, step_id=None, data_schema=None, errors=None):
            return {
                "type": "form",
                "step_id": step_id,
                "data_schema": data_schema,
                "errors": errors or {},
            }

        def async_show_menu(self, step_id=None, menu_options=None):
            return {
                "type": "menu",
                "step_id": step_id,
                "menu_options": menu_options,
            }

    _module(
        "homeassistant.config_entries",
        ConfigEntry=object,
        ConfigEntryState=ConfigEntryState,
        ConfigFlow=ConfigFlow,
        ConfigFlowResult=dict,
        OptionsFlow=OptionsFlow,
    )

    class Platform(enum.Enum):
        SENSOR = "sensor"
        IMAGE = "image"
        BINARY_SENSOR = "binary_sensor"
        NUMBER = "number"
        SWITCH = "switch"
        TEXT = "text"

    class UnitOfTemperature(enum.Enum):
        CELSIUS = "°C"
        FAHRENHEIT = "°F"

    _module(
        "homeassistant.const",
        Platform=Platform,
        PERCENTAGE="%",
        UnitOfTemperature=UnitOfTemperature,
    )
    _module(
        "homeassistant.core",
        HomeAssistant=object,
        callback=lambda func: func,
    )

    class ConfigEntryAuthFailed(Exception):
        pass

    class ConfigEntryError(Exception):
        pass

    class HomeAssistantError(Exception):
        pass

    _module(
        "homeassistant.exceptions",
        ConfigEntryAuthFailed=ConfigEntryAuthFailed,
        ConfigEntryError=ConfigEntryError,
        HomeAssistantError=HomeAssistantError,
    )

    helpers = _module("homeassistant.helpers")
    helpers.__path__ = []
    config_validation = _module(
        "homeassistant.helpers.config_validation",
        config_entry_only_config_schema=(
            lambda domain: ("config_entry_only", domain)
        ),
    )
    helpers.config_validation = config_validation
    _module(
        "homeassistant.helpers.aiohttp_client",
        async_get_clientsession=lambda hass: object(),
        async_create_clientsession=lambda hass: object(),
    )

    class _Selector:
        selector_name = "selector"

        def __init__(self, config=None):
            self.config = config

    def _selector_class(name):
        return type(name, (_Selector,), {"selector_name": name})

    class _SelectorConfig:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

    class NumberSelectorMode(enum.Enum):
        BOX = "box"

    class SelectSelectorMode(enum.Enum):
        DROPDOWN = "dropdown"
        LIST = "list"

    class TextSelectorType(enum.Enum):
        EMAIL = "email"
        URL = "url"
        PASSWORD = "password"

    _module(
        "homeassistant.helpers.selector",
        BooleanSelector=_selector_class("BooleanSelector"),
        ColorRGBSelector=_selector_class("ColorRGBSelector"),
        EntitySelector=_selector_class("EntitySelector"),
        EntitySelectorConfig=_SelectorConfig,
        NumberSelector=_selector_class("NumberSelector"),
        NumberSelectorConfig=_SelectorConfig,
        NumberSelectorMode=NumberSelectorMode,
        SelectSelector=_selector_class("SelectSelector"),
        SelectSelectorConfig=_SelectorConfig,
        SelectSelectorMode=SelectSelectorMode,
        TextSelector=_selector_class("TextSelector"),
        TextSelectorConfig=_SelectorConfig,
        TextSelectorType=TextSelectorType,
    )

    class UpdateFailed(Exception):
        pass

    class DataUpdateCoordinator:
        def __class_getitem__(cls, item):
            return cls

        def __init__(
            self, hass, logger, name=None, config_entry=None,
            update_interval=None,
        ):
            self.hass = hass
            self.logger = logger
            self.name = name
            self.config_entry = config_entry
            self.update_interval = update_interval
            self.data = None
            self.last_update_success = True

        def async_add_listener(self, listener):
            return lambda: None

        def async_update_listeners(self):
            self.notified = getattr(self, "notified", 0) + 1

    class CoordinatorEntity:
        def __class_getitem__(cls, item):
            return cls

        def __init__(self, coordinator):
            self.coordinator = coordinator

        @property
        def unique_id(self):
            return getattr(self, "_attr_unique_id", None)

        @property
        def available(self):
            return self.coordinator.last_update_success

        async def async_added_to_hass(self):
            return None

    _module(
        "homeassistant.helpers.update_coordinator",
        DataUpdateCoordinator=DataUpdateCoordinator,
        CoordinatorEntity=CoordinatorEntity,
        UpdateFailed=UpdateFailed,
    )
    _module(
        "homeassistant.helpers.device_registry",
        DeviceInfo=lambda **kwargs: kwargs,
    )
    _module(
        "homeassistant.helpers.entity_platform",
        AddEntitiesCallback=object,
    )

    class EntityCategory(enum.Enum):
        DIAGNOSTIC = "diagnostic"
        CONFIG = "config"

    _module("homeassistant.helpers.entity", EntityCategory=EntityCategory)
    _module(
        "homeassistant.loader",
        async_get_integration=lambda hass, domain: None,
    )

    components = _module("homeassistant.components")
    components.__path__ = []

    class SensorDeviceClass(enum.Enum):
        TEMPERATURE = "temperature"
        PH = "ph"
        ILLUMINANCE = "illuminance"
        TIMESTAMP = "timestamp"

    class SensorStateClass(enum.Enum):
        MEASUREMENT = "measurement"

    @dataclass(frozen=True, kw_only=True)
    class SensorEntityDescription:
        key: str
        name: str | None = None
        device_class: object = None
        state_class: object = None
        native_unit_of_measurement: object = None
        suggested_unit_of_measurement: object = None
        suggested_display_precision: object = None
        entity_category: object = None
        icon: str | None = None

    _module(
        "homeassistant.components.sensor",
        SensorDeviceClass=SensorDeviceClass,
        SensorEntity=object,
        SensorEntityDescription=SensorEntityDescription,
        SensorStateClass=SensorStateClass,
    )

    class BinarySensorDeviceClass(enum.Enum):
        PROBLEM = "problem"

    @dataclass(frozen=True, kw_only=True)
    class BinarySensorEntityDescription:
        key: str
        name: str | None = None
        device_class: object = None
        entity_category: object = None

    _module(
        "homeassistant.components.binary_sensor",
        BinarySensorDeviceClass=BinarySensorDeviceClass,
        BinarySensorEntity=object,
        BinarySensorEntityDescription=BinarySensorEntityDescription,
    )

    _module(
        "homeassistant.components.switch",
        SwitchEntity=object,
    )

    class _EntityBase:
        pass

    class ImageEntity(_EntityBase):
        def __init__(self, hass, verify_ssl=False):
            self.hass = hass

    _module(
        "homeassistant.components.image",
        ImageEntity=ImageEntity,
    )

    @dataclass(frozen=True)
    class StaticPathConfig:
        url_path: str
        path: str
        cache_headers: bool = True

    _module(
        "homeassistant.components.http",
        StaticPathConfig=StaticPathConfig,
    )
    _module(
        "homeassistant.components.frontend",
        add_extra_js_url=lambda hass, url: hass.extra_js.append(url),
    )

    def _async_call_later(hass, delay, callback):
        hass.call_later.append((delay, callback))

    _module(
        "homeassistant.helpers.event",
        async_call_later=_async_call_later,
    )

    class NumberMode(enum.Enum):
        BOX = "box"
        SLIDER = "slider"

    class NumberEntity(_EntityBase):
        pass

    class NumberDeviceClass(enum.Enum):
        TEMPERATURE = "temperature"

    _module(
        "homeassistant.components.number",
        NumberDeviceClass=NumberDeviceClass,
        NumberEntity=NumberEntity,
        NumberMode=NumberMode,
    )

    class RestoreEntity(_EntityBase):
        _last_state = None

        async def async_get_last_state(self):
            return self._last_state

    _module(
        "homeassistant.helpers.restore_state",
        RestoreEntity=RestoreEntity,
    )

    class TextMode(enum.Enum):
        TEXT = "text"
        PASSWORD = "password"  # noqa: S105 - stub enum value

    _module(
        "homeassistant.components.text",
        TextEntity=object,
        TextMode=TextMode,
    )

    class _Store:
        """In-memory stand-in for HA storage, keyed on hass.data."""

        def __init__(self, hass, version, key):
            self._hass = hass
            self._key = key

        async def async_load(self):
            return copy.deepcopy(
                self._hass.data.get(f"_test_store_{self._key}")
            )

        async def async_save(self, data):
            self._hass.data[f"_test_store_{self._key}"] = copy.deepcopy(data)

        async def async_remove(self):
            self._hass.data.pop(f"_test_store_{self._key}", None)

    _module("homeassistant.helpers.storage", Store=_Store)

    spec = importlib.util.spec_from_file_location(
        "seneye_pkg",
        COMPONENT / "__init__.py",
        submodule_search_locations=[str(COMPONENT)],
    )
    package = importlib.util.module_from_spec(spec)
    sys.modules["seneye_pkg"] = package
    spec.loader.exec_module(package)
    return package


pkg = _install_stubs()
api = importlib.import_module("seneye_pkg.api")
config_flow = importlib.import_module("seneye_pkg.config_flow")
const = importlib.import_module("seneye_pkg.const")
coordinator_mod = importlib.import_module("seneye_pkg.coordinator")
dashboard_mod = importlib.import_module("seneye_pkg.dashboard")
frontend_mod = importlib.import_module("seneye_pkg.frontend")
number_mod = importlib.import_module("seneye_pkg.number")
image_mod = importlib.import_module("seneye_pkg.image")
web_mod = importlib.import_module("seneye_pkg.web")
sensor_mod = importlib.import_module("seneye_pkg.sensor")
binary_sensor_mod = importlib.import_module("seneye_pkg.binary_sensor")
switch_mod = importlib.import_module("seneye_pkg.switch")
text_mod = importlib.import_module("seneye_pkg.text")
ConfigEntryState = sys.modules["homeassistant.config_entries"].ConfigEntryState
UpdateFailed = sys.modules[
    "homeassistant.helpers.update_coordinator"
].UpdateFailed


class FakeEntry:
    def __init__(
        self, *, entry_id="entry-1", unique_id="stable-id",
        email="a@b.example", password="hunter2", options=None,
        state=ConfigEntryState.LOADED, title="Seneye",
    ):
        self.entry_id = entry_id
        self.unique_id = unique_id
        self.data = {"email": email, "password": password}
        self.options = options or {}
        self.state = state
        self.title = title
        self.runtime_data = None
        self.update_listener = None
        self.on_unload = []

    def add_update_listener(self, listener):
        self.update_listener = listener
        return lambda: None

    def async_on_unload(self, callback):
        self.on_unload.append(callback)


class FakeConfigEntries:
    def __init__(self, entries=None):
        self.entries = entries or []
        self.reloads = []
        self.listener_reloads = 0
        self.forwarded = None

    def async_entries(self, domain):
        return list(self.entries)

    def async_update_entry(self, entry, data=None, title=None):
        changed = False
        if data is not None and data != entry.data:
            entry.data = data
            changed = True
        if title is not None and title != entry.title:
            entry.title = title
            changed = True
        # Simulate HA: listeners fire only when something changed.
        # Drive the listener coroutine to completion when it
        # does not suspend (the real update listener awaits
        # only the fake reload), so a listener that fails to
        # reload cannot hide behind a closed coroutine.
        if changed and entry.update_listener:
            coroutine = entry.update_listener(None, entry)
            try:
                yielded = coroutine.send(None)
            except StopIteration:
                yielded = None
            else:
                if yielded is not None:
                    coroutine.close()
            self.listener_reloads += 1
        return changed

    async def async_reload(self, entry_id):
        self.reloads.append(entry_id)

    async def async_forward_entry_setups(self, entry, platforms):
        self.forwarded = (entry, platforms)

    async def async_unload_platforms(self, entry, platforms):
        return True


class FakeHass:
    def __init__(self, entries=None):
        self.config_entries = FakeConfigEntries(entries)
        self.data = {}
        self.call_later = []


class WiringTests(unittest.TestCase):
    def setUp(self):
        config_flow._ACCOUNT_RESERVATIONS.clear()
        self._validate = config_flow._async_validate

    def tearDown(self):
        config_flow._async_validate = self._validate
        config_flow._ACCOUNT_RESERVATIONS.clear()

    def test_duplicate_checked_before_validation(self):
        calls = []

        async def validate(hass, email, password):
            calls.append(email)
            return 1, None

        config_flow._async_validate = validate
        existing = FakeEntry(email="A@B.example")
        flow = config_flow.SeneyeConfigFlow()
        flow.hass = FakeHass([existing])
        result = asyncio.run(
            flow.async_step_user(
                {"email": "a@b.example", "password": "hunter2"}
            )
        )
        self.assertEqual(result["reason"], "already_configured")
        self.assertEqual(calls, [])

    def test_simultaneous_same_account_only_validates_once(self):
        calls = []
        release = asyncio.Event()

        async def validate(hass, email, password):
            calls.append(email)
            await release.wait()
            return 1, None

        config_flow._async_validate = validate

        async def run():
            first = config_flow.SeneyeConfigFlow()
            first.hass = FakeHass()
            second = config_flow.SeneyeConfigFlow()
            second.hass = FakeHass()
            task = asyncio.create_task(
                first.async_step_user(
                    {"email": "a@b.example", "password": "hunter2"}
                )
            )
            await asyncio.sleep(0)
            duplicate = await second.async_step_user(
                {"email": "A@B.example", "password": "hunter2"}
            )
            release.set()
            created = await task
            return duplicate, created

        duplicate, created = asyncio.run(run())
        self.assertEqual(duplicate["reason"], "already_configured")
        self.assertEqual(created["type"], "create_entry")
        self.assertEqual(created["title"], "Seneye (a***@b.example)")
        self.assertEqual(len(calls), 1)

    def test_reconfigure_preserves_identity_and_reloads_once(self):
        async def validate(hass, email, password):
            return 1, None

        config_flow._async_validate = validate
        entry = FakeEntry(unique_id="legacy-hash")
        entry.runtime_data = types.SimpleNamespace(
            options_snapshot=dict(entry.options),
            data_snapshot=dict(entry.data),
        )
        flow = config_flow.SeneyeConfigFlow()
        flow.hass = FakeHass([entry])
        # The real update listener, not a stub: a password/
        # email change on a loaded entry must reload it.
        entry.update_listener = (
            lambda hass, entry: pkg._async_update_listener(
                flow.hass, entry
            )
        )
        flow._reconfigure_entry = entry
        result = asyncio.run(
            flow.async_step_reconfigure(
                {"email": "new@example.com", "password": ""}
            )
        )
        self.assertEqual(result["reason"], "reconfigure_successful")
        self.assertEqual(entry.unique_id, "legacy-hash")
        self.assertEqual(entry.data["email"], "new@example.com")
        self.assertEqual(entry.data["password"], "hunter2")
        self.assertEqual(entry.title, "Seneye (n***@example.com)")
        self.assertEqual(flow.hass.config_entries.listener_reloads, 1)
        self.assertEqual(
            flow.hass.config_entries.reloads, ["entry-1"]
        )

    def test_reauth_reload_once_loaded_and_failed(self):
        async def validate(hass, email, password):
            return 1, None

        config_flow._async_validate = validate
        for state, listener_reloads, explicit in (
            (ConfigEntryState.LOADED, 1, ["entry-1"]),
            (ConfigEntryState.SETUP_ERROR, 0, ["entry-1"]),
        ):
            entry = FakeEntry(state=state)
            flow = config_flow.SeneyeConfigFlow()
            flow.hass = FakeHass([entry])
            if state is ConfigEntryState.LOADED:
                entry.runtime_data = types.SimpleNamespace(
                    options_snapshot=dict(entry.options),
                    data_snapshot=dict(entry.data),
                )
                # Real listener: the new password must take
                # effect via exactly one reload.
                entry.update_listener = (
                    lambda hass, entry: (
                        pkg._async_update_listener(
                            flow.hass, entry
                        )
                    )
                )
            flow._reauth_entry = entry
            result = asyncio.run(
                flow.async_step_reauth_confirm({"password": "newpass"})
            )
            self.assertEqual(result["reason"], "reauth_successful")
            self.assertEqual(
                flow.hass.config_entries.listener_reloads, listener_reloads
            )
            self.assertEqual(flow.hass.config_entries.reloads, explicit)

    def test_setup_uses_runtime_data_and_validates_poll_interval(self):
        captured = {}

        class FakeCoordinator:
            def __init__(self, hass, entry, client, poll_minutes, **kwargs):
                captured["entry"] = entry
                captured["poll_minutes"] = poll_minutes
                captured["spectrum_enabled"] = kwargs.get(
                    "spectrum_enabled"
                )

            async def async_config_entry_first_refresh(self):
                captured["refreshed"] = True

            async def async_close(self):
                pass

        original = pkg.SeneyeCoordinator
        pkg.SeneyeCoordinator = FakeCoordinator
        try:
            entry = FakeEntry(options={"poll_interval_minutes": "bad"})
            hass = FakeHass([entry])
        # A pre-v0.5.12 settings-backup copy in storage.
            hass.data["_test_store_seneye.settings_backup"] = {
                "snapshots": {"x": {"data": dict(entry.data)}}
            }
            self.assertTrue(asyncio.run(pkg.async_setup_entry(hass, entry)))
        finally:
            pkg.SeneyeCoordinator = original
        self.assertEqual(captured["poll_minutes"], 5)
        self.assertIsInstance(entry.runtime_data, FakeCoordinator)
        # Setup purged the legacy backup storage, password
        # copy and all; nothing is saved back.
        self.assertNotIn(
            "_test_store_seneye.settings_backup", hass.data
        )
        self.assertIsNotNone(entry.update_listener)
        self.assertEqual(const.validate_poll_interval(999), 30)
        self.assertEqual(const.validate_poll_interval(1), 3)
        self.assertEqual(const.validate_poll_interval(True), 5)
        self.assertEqual(const.validate_poll_interval(float("inf")), 5)
        self.assertEqual(const.validate_concentration_unit("ppm"), "ppm")
        self.assertEqual(const.validate_concentration_unit("mg/L"), "mg/L")
        self.assertEqual(const.validate_concentration_unit("bad"), "ppm")
        self.assertEqual(const.validate_concentration_unit(None), "ppm")
        self.assertEqual(const.validate_temperature_unit("°F"), "°F")
        self.assertEqual(const.validate_temperature_unit("bad"), "°C")
        self.assertEqual(const.validate_nh4_unit("ppb"), "ppb")
        self.assertEqual(const.validate_nh4_unit("ppm"), "ppm")
        self.assertEqual(const.validate_nh4_unit("bad"), "ppb")
        self.assertEqual(const.validate_nh4_unit(None), "ppb")

    def test_nh4_unit_option_ppb_raw_ppm_divides(self):
        # Seneye sends NH4 in ppb. Default ppb shows the raw number;
        # ppm divides by 1000 (curr and avg/max attributes), so NH4
        # reads 1:1 with NH3. NH3 itself must not move either way.
        device = api.SeneyeDevice(
            device_id="1",
            description="Tank",
            type_code="3",
            last_experiment=datetime.now(timezone.utc),
            readings={
                "nh3": api.Reading("nh3", curr=0.014, avg=0.015),
                "nh4": api.Reading(
                    "nh4", curr=14.49, avg=15.0, max_value=20.0
                ),
            },
        )

        def build(options):
            entry = FakeEntry(options=options)
            coordinator = types.SimpleNamespace(
                data={"1": device},
                last_update_success=True,
                async_add_listener=lambda callback: lambda: None,
            )
            entry.runtime_data = coordinator
            added = []
            asyncio.run(
                sensor_mod.async_setup_entry(
                    FakeHass([entry]), entry, added.extend
                )
            )
            return {
                entity.entity_description.key: entity
                for entity in added
                if isinstance(entity, sensor_mod.SeneyeReadingSensor)
            }

        # No option stored: ppb default, raw number, precision 2.
        sensors = build({})
        nh4 = sensors["nh4"]
        self.assertEqual(
            nh4.entity_description.native_unit_of_measurement, "ppb"
        )
        self.assertEqual(nh4._attr_suggested_display_precision, 2)
        self.assertEqual(nh4.native_value, 14.49)
        self.assertEqual(nh4.extra_state_attributes["avg"], 15.0)
        self.assertEqual(nh4.extra_state_attributes["max_value"], 20.0)
        nh3 = sensors["nh3"]
        self.assertEqual(
            nh3.entity_description.native_unit_of_measurement, "ppm"
        )
        self.assertEqual(nh3.native_value, 0.014)

        # ppm picked: value/1000 everywhere, precision 5, NH3 same.
        sensors = build({"nh4_unit": "ppm"})
        nh4 = sensors["nh4"]
        self.assertEqual(
            nh4.entity_description.native_unit_of_measurement, "ppm"
        )
        self.assertEqual(nh4._attr_suggested_display_precision, 5)
        self.assertAlmostEqual(nh4.native_value, 0.01449)
        self.assertAlmostEqual(
            nh4.extra_state_attributes["avg"], 0.015
        )
        self.assertAlmostEqual(
            nh4.extra_state_attributes["max_value"], 0.02
        )
        nh3 = sensors["nh3"]
        self.assertEqual(
            nh3.entity_description.native_unit_of_measurement, "ppm"
        )
        self.assertEqual(nh3.native_value, 0.014)
        self.assertEqual(nh3.extra_state_attributes["avg"], 0.015)

        # Bad stored option falls back to ppb, never crashes.
        sensors = build({"nh4_unit": "bad"})
        self.assertEqual(sensors["nh4"].native_value, 14.49)

        # Options flow saves the pick through the validator.
        entry = FakeEntry(options={"nh4_unit": "ppm"})
        flow = config_flow.SeneyeConfigFlow.async_get_options_flow(entry)
        created = asyncio.run(
            flow.async_step_readings({"nh4_unit": "ppm"})
        )
        self.assertEqual(created["data"]["nh4_unit"], "ppm")
        # Invalid pick surfaces an error, never a silent default.
        created = asyncio.run(
            flow.async_step_readings({"nh4_unit": "bad"})
        )
        self.assertEqual(created["type"], "form")
        self.assertIn("nh4_unit", created["errors"])

    def test_nh4_rounding_option_rounds_value_and_attributes(self):
        # Group 8B: rounding pick = display hint only; the
        # state and avg/max stay raw exactly as reported.
        # ppm mode adds three display places.
        self.assertEqual(const.validate_nh4_decimals(0), 0)
        self.assertEqual(const.validate_nh4_decimals("3"), 3)
        self.assertEqual(const.validate_nh4_decimals(9), 2)
        self.assertEqual(const.validate_nh4_decimals(True), 2)
        self.assertEqual(const.validate_nh4_decimals(None), 2)
        # Feed shortcut: only safe-service domains survive.
        for good in ("button.feeder", "switch.pump",
                     "input_boolean.feed", "script.feed",
                     "timer.feed"):
            self.assertEqual(
                const.validate_dashboard_feed_entity(good), good)
        for bad in ("lock.door", "alarm_control_panel.home",
                    "cover.blinds", "sensor.temp",
                    "climate.room", "not an entity", "", None):
            self.assertEqual(
                const.validate_dashboard_feed_entity(bad), "")

        device = api.SeneyeDevice(
            device_id="1",
            description="Tank",
            type_code="3",
            last_experiment=datetime.now(timezone.utc),
            readings={
                "nh4": api.Reading(
                    "nh4",
                    curr=52.123456,
                    avg=51.987654,
                    max_value=60.555555,
                ),
            },
        )

        def build(options):
            entry = FakeEntry(options=options)
            coordinator = types.SimpleNamespace(
                data={"1": device},
                last_update_success=True,
                async_add_listener=lambda callback: lambda: None,
            )
            entry.runtime_data = coordinator
            added = []
            asyncio.run(
                sensor_mod.async_setup_entry(
                    FakeHass([entry]), entry, added.extend
                )
            )
            return next(
                entity
                for entity in added
                if isinstance(entity, sensor_mod.SeneyeReadingSensor)
                and entity.entity_description.key == "nh4"
            )

        # Default: 2 display places, raw value/attributes.
        nh4 = build({})
        self.assertEqual(nh4._attr_suggested_display_precision, 2)
        self.assertEqual(nh4.native_value, 52.123456)
        self.assertEqual(nh4.extra_state_attributes["avg"], 51.987654)
        self.assertEqual(
            nh4.extra_state_attributes["max_value"], 60.555555)

        # Picked 0 places: display only, state still raw.
        nh4 = build({"nh4_decimals": 0})
        self.assertEqual(nh4._attr_suggested_display_precision, 0)
        self.assertEqual(nh4.native_value, 52.123456)

        # Picked 1 place in ppm mode: 1 + 3 = 4 display places.
        nh4 = build({"nh4_unit": "ppm", "nh4_decimals": 1})
        self.assertEqual(nh4._attr_suggested_display_precision, 4)
        self.assertEqual(nh4.native_value, 0.052123456)

        # Bad stored pick falls back to the default, never crashes.
        nh4 = build({"nh4_decimals": "bad"})
        self.assertEqual(nh4.native_value, 52.123456)

        # No Configure pick since v0.5.20: a stored value is
        # honoured silently and survives saving Readings;
        # submitting the removed key changes nothing.
        entry = FakeEntry(options={"nh4_decimals": 3})
        flow = config_flow.SeneyeConfigFlow.async_get_options_flow(entry)
        created = asyncio.run(flow.async_step_readings({}))
        self.assertEqual(created["data"]["nh4_decimals"], 3)
        created = asyncio.run(flow.async_step_readings({"nh4_decimals": "bad"}))
        self.assertEqual(created["type"], "create_entry")
        self.assertEqual(created["data"]["nh4_decimals"], 3)

    def test_options_labels_and_descriptions_present(self):
        # Sectioned HA-native options: menu + five sections,
        # every field labelled + described in both strings
        # files (identical), or HA shows the raw key.
        import json

        sections = {
            "dashboard": {
                "dashboard_form", "dashboard_cards",
                "dashboard_alert_banner", "dashboard_gauges",
                "dashboard_slide_countdown",
                "dashboard_long_term_stats", "dashboard_tank_compare",
                "dashboard_big_spectrum",
                "dashboard_spectrum_curve", "show_unused_tanks",
                "dashboard_columns",
            },
            "card_look": {
                "dashboard_card_set", "dashboard_accent_mode",
                "dashboard_accent", "dashboard_theme",
                "dashboard_preset", "dashboard_language",
                "dashboard_tile_size", "dashboard_layout",
                "dashboard_card_look",
                "dashboard_photo", "dashboard_buttons",
                "dashboard_feed_entity",
                "dashboard_heater_entity",
                "dashboard_heater_switch_entity",
                "dashboard_heater_probe_entity",
                "dashboard_heater_target_entity",
                "dashboard_heater_alarm_entity",
                "dashboard_photo_tank", "dashboard_feed_tank",
                "dashboard_heater_tank",
            },
            "readings": {
                "temperature_unit", "nh4_unit",
                "spectrum", "debug_logger",
                "dashboard_readings",
            },
            "graphs": {
                "dashboard_graph_style",
                "dashboard_range_lines",
                "dashboard_graph_stats",
            },
            "safety": {"graph_ranges"},
        }
        texts = []
        for name in ("strings.json", "translations/en.json"):
            text = (COMPONENT / name).read_text()
            texts.append(text)
            steps = json.loads(text)["options"]["step"]
            self.assertEqual(
                set(steps), {"init", *sections}, name
            )
            self.assertEqual(
                set(steps["init"]["menu_options"]),
                set(sections),
                name,
            )
            for step, fields in sections.items():
                self.assertTrue(steps[step]["title"].strip())
                self.assertTrue(steps[step]["description"].strip())
                self.assertEqual(
                    set(steps[step]["data"]), fields, (name, step)
                )
                self.assertEqual(
                    set(steps[step]["data_description"]),
                    fields,
                    (name, step),
                )
                for part in ("data", "data_description"):
                    for field, label in steps[step][part].items():
                        self.assertTrue(
                            label.strip(), (name, step, part, field)
                        )
                        self.assertNotEqual(
                            label, field, (name, step, part, field)
                        )
        self.assertEqual(texts[0], texts[1])

    def test_options_flow_sections_and_selectors(self):
        # Proper HA selectors per field, no hex/YAML typing
        # where HA has a picker: colour, dropdowns, toggles,
        # entity picker, URL text.
        entry = FakeEntry(options={})
        flow = config_flow.SeneyeConfigFlow.async_get_options_flow(entry)
        menu = asyncio.run(flow.async_step_init())
        self.assertEqual(menu["type"], "menu")
        self.assertEqual(
            menu["menu_options"],
            ["dashboard", "card_look", "readings", "graphs", "safety"],
        )
        expected = {
            "dashboard": {
                "dashboard_form": "SelectSelector",
                "dashboard_cards": "SelectSelector",
                "dashboard_gauges": "BooleanSelector",
            },
            "card_look": {
                "dashboard_card_set": "SelectSelector",
                "dashboard_accent": "ColorRGBSelector",
                "dashboard_theme": "SelectSelector",
                "dashboard_language": "SelectSelector",
                "dashboard_photo": "TextSelector",
                "dashboard_buttons": "BooleanSelector",
                "dashboard_feed_entity": "EntitySelector",
                "dashboard_heater_entity": "EntitySelector",
            },
            "readings": {
                "temperature_unit": "SelectSelector",
                "spectrum": "BooleanSelector",
                "debug_logger": "BooleanSelector",
                "dashboard_readings": "SelectSelector",
            },
            "graphs": {"dashboard_graph_style": "SelectSelector",
                       "dashboard_range_lines": "SelectSelector"},
            "safety": {"graph_ranges": "SelectSelector"},
        }
        for step, fields in expected.items():
            result = asyncio.run(getattr(flow, f"async_step_{step}")())
            self.assertEqual(result["type"], "form", step)
            self.assertEqual(result["step_id"], step)
            raw = result["data_schema"]
            raw = getattr(raw, "schema", raw)
            schema = {key.key: value for key, value in raw.items()}
            for field, selector in fields.items():
                self.assertEqual(
                    schema[field].selector_name, selector, (step, field)
                )
        # Saving one section keeps the other sections' options.
        entry = FakeEntry(options={"dashboard_theme": "light"})
        flow = config_flow.SeneyeConfigFlow.async_get_options_flow(entry)
        created = asyncio.run(
            flow.async_step_graphs({"dashboard_range_lines": "none"})
        )
        self.assertEqual(created["data"]["dashboard_theme"], "light")
        self.assertEqual(created["data"]["dashboard_range_lines"], "none")

    def test_options_flow_saves_card_look(self):
        entry = FakeEntry(options={})
        flow = config_flow.SeneyeConfigFlow.async_get_options_flow(entry)
        created = asyncio.run(flow.async_step_card_look({
            "dashboard_card_set": "set",
            "dashboard_accent_mode": "custom",
            "dashboard_accent": [255, 0, 128],
            "dashboard_theme": "light",
            "dashboard_preset": "pond",
            "dashboard_language": "fr",
            "dashboard_tile_size": "large",
            "dashboard_layout": "compact",
            "dashboard_card_look": "gauges",
            "dashboard_photo": "https://example.com/tank.jpg",
            "dashboard_buttons": False,
            "dashboard_feed_entity": "button.feeder",
        }))
        data = created["data"]
        self.assertEqual(data["dashboard_card_set"], "set")
        # Changing card set syncs the dashboard form.
        self.assertEqual(data["dashboard_form"], "card_set")
        self.assertEqual(data["dashboard_accent_mode"], "custom")
        self.assertEqual(data["dashboard_accent"], "#ff0080")
        self.assertEqual(data["dashboard_theme"], "light")
        self.assertEqual(data["dashboard_preset"], "pond")
        self.assertEqual(data["dashboard_language"], "fr")
        self.assertEqual(data["dashboard_tile_size"], "large")
        self.assertEqual(data["dashboard_layout"], "compact")
        self.assertEqual(data["dashboard_card_look"], "gauges")
        self.assertEqual(
            data["dashboard_photo"], "https://example.com/tank.jpg"
        )
        self.assertEqual(data["dashboard_buttons"], "off")
        self.assertEqual(data["dashboard_feed_entity"], "button.feeder")
        # Defaults clean: full card, English, dark, no preset
        # label (Group 6: no Reef default), medium, full layout.
        created = asyncio.run(flow.async_step_card_look({}))
        data = created["data"]
        self.assertEqual(data["dashboard_card_set"], "full")
        self.assertEqual(data["dashboard_accent_mode"], "auto")
        self.assertEqual(data["dashboard_accent"], "")
        self.assertEqual(data["dashboard_theme"], "dark")
        self.assertEqual(data["dashboard_preset"], "none")
        self.assertEqual(data["dashboard_language"], "en")
        self.assertEqual(data["dashboard_tile_size"], "medium")
        self.assertEqual(data["dashboard_layout"], "full")
        self.assertEqual(data["dashboard_card_look"], "tiles")
        self.assertEqual(data["dashboard_photo"], "")
        self.assertEqual(data["dashboard_buttons"], "on")
        self.assertEqual(data["dashboard_feed_entity"], "")
        # Invalid picks surface field errors, never silent
        # defaults (stored corrupt data still recovers).
        created = asyncio.run(flow.async_step_card_look({
            "dashboard_card_set": "everything",
            "dashboard_accent": "red-ish",
            "dashboard_theme": "neon",
            "dashboard_photo": "javascript:alert(1)",
            "dashboard_feed_entity": "not an entity",
        }))
        self.assertEqual(created["type"], "form")
        self.assertTrue({
            "dashboard_card_set", "dashboard_accent",
            "dashboard_theme", "dashboard_photo",
            "dashboard_feed_entity",
        } <= set(created["errors"]))

    def test_coordinator_no_devices_backs_off(self):
        class EmptyClient:
            connection_method = None
            auth_method = None
            endpoint = None

            async def async_fetch_devices(self):
                raise api.SeneyeNoDevicesError("no devices")

        entry = FakeEntry()
        coordinator = coordinator_mod.SeneyeCoordinator(
            FakeHass([entry]), entry, EmptyClient(), 5
        )
        self.assertIs(coordinator.config_entry, entry)
        with self.assertRaises(UpdateFailed):
            asyncio.run(coordinator._async_update_data())
        # Sane backoff: first failure retries at the normal
        # interval, then it doubles.
        self.assertEqual(
            coordinator.update_interval, timedelta(minutes=5))
        self.assertEqual(coordinator.consecutive_failures, 1)
        with self.assertRaises(UpdateFailed):
            asyncio.run(coordinator._async_update_data())
        self.assertGreater(
            coordinator.update_interval, timedelta(minutes=5))

    def test_expired_slide_stale_experiment_keeps_non_slide_readings(self):
        # Issue #1 regression (simulated): the slide expired and
        # last_experiment stopped 3 hours ago, but the successful
        # poll still carries current curr values. Temperature and
        # the other non-slide readings stay available with the
        # real experiment age disclosed; pH/NH3 go unavailable.
        now = datetime.now(timezone.utc)
        last_experiment = now - timedelta(hours=3)
        # Model-consistent shape: this Reef carries
        # PAR/Lux/Kelvin and no Light (Light is Home/Pond,
        # covered on the Home device below).
        curr = {
            "temperature": 25.0, "ph": 8.0, "nh3": 0.001,
            "nh4": 14.49, "o2": 8.2,
            "lux": 130.0, "par": 40.0, "kelvin": 6500.0,
        }
        device = api.SeneyeDevice(
            device_id="1",
            description="Tank",
            type_code="3",
            disconnected=False,
            out_of_water=False,
            wrong_slide=False,
            slide_days_left_reported=0,
            last_experiment=last_experiment,
            readings={
                key: api.Reading(key, curr=value)
                for key, value in curr.items()
            },
        )
        entry = FakeEntry()

        def entity_for(dev, key, success=True):
            coordinator = types.SimpleNamespace(
                data={dev.device_id: dev},
                last_update_success=success,
            )
            description = next(
                item
                for item in sensor_mod.READING_DESCRIPTIONS
                if item.key == key
            )
            return sensor_mod.SeneyeReadingSensor(
                coordinator, entry, dev.device_id, description
            )

        for key in (
            "temperature", "lux", "par", "kelvin",
            "nh4", "o2",
        ):
            entity = entity_for(device, key)
            self.assertTrue(entity.available, key)
            self.assertEqual(entity.native_value, curr[key], key)
        for key in ("ph", "nh3"):
            self.assertFalse(entity_for(device, key).available, key)
        # Light is the Home/Pond non-slide reading: same
        # stale experiment, still available there.
        home = api.SeneyeDevice(
            device_id="4",
            description="Home Tank",
            type_code="1",
            disconnected=False,
            out_of_water=False,
            wrong_slide=False,
            slide_days_left_reported=0,
            last_experiment=last_experiment,
            readings={
                "light": api.Reading("light", curr=12.0),
            },
        )
        self.assertTrue(entity_for(home, "light").available)
        self.assertEqual(
            entity_for(home, "light").native_value, 12.0)

        temperature = entity_for(device, "temperature")
        attributes = temperature.extra_state_attributes
        self.assertEqual(
            attributes["last_experiment"],
            last_experiment.isoformat(),
        )
        self.assertEqual(attributes["reading_age_minutes"], 180)
        self.assertIs(attributes["stale"], True)
        # NH4/O2: reported values kept, source labelled as
        # calculated by Seneye (README); no slide derivation is
        # documented in the repo, so they are not slide-gated.
        for key in ("nh4", "o2"):
            self.assertEqual(
                entity_for(device, key).extra_state_attributes["source"],
                "calculated by Seneye",
                key,
            )

        # A stale slide experiment alone (slide itself known fine)
        # still gates pH/NH3, never temperature.
        stale_slide = api.SeneyeDevice(
            device_id="2",
            description="Tank",
            type_code="1",
            disconnected=False,
            out_of_water=False,
            wrong_slide=False,
            slide_expires=now + timedelta(days=10),
            last_experiment=last_experiment,
            readings={
                "temperature": api.Reading("temperature", curr=25.0),
                "ph": api.Reading("ph", curr=8.0),
                "nh3": api.Reading("nh3", curr=0.001),
            },
        )
        self.assertTrue(entity_for(stale_slide, "temperature").available)
        self.assertFalse(entity_for(stale_slide, "ph").available)
        self.assertFalse(entity_for(stale_slide, "nh3").available)

        # Known disconnected / out of water still hides every
        # reading, and a failed poll hides them too: an old
        # payload must not look live.
        for flag in ("disconnected", "out_of_water"):
            offline = api.SeneyeDevice(
                device_id="3",
                description="Tank",
                type_code="1",
                last_experiment=now,
                readings={
                    "temperature": api.Reading(
                        "temperature", curr=25.0
                    )
                },
                **{flag: True},
            )
            self.assertFalse(
                entity_for(offline, "temperature").available, flag
            )
        self.assertFalse(
            entity_for(device, "temperature", success=False).available
        )

        # No curr is unavailable, and an unreported experiment
        # time is unknown age, never invented freshness.
        unknown_age = api.SeneyeDevice(
            device_id="4",
            description="Tank",
            type_code="1",
            readings={
                "temperature": api.Reading("temperature", curr=25.0),
                "light": api.Reading("light", curr=None),
            },
        )
        temperature = entity_for(unknown_age, "temperature")
        self.assertTrue(temperature.available)
        attributes = temperature.extra_state_attributes
        self.assertIsNone(attributes["last_experiment"])
        self.assertIsNone(attributes["reading_age_minutes"])
        self.assertIsNone(attributes["stale"])
        self.assertFalse(entity_for(unknown_age, "light").available)

    def test_reading_entities_follow_reported_keys_per_model(self):
        # Reef reports PAR/Lux/Kelvin and no Light %; Home/Pond
        # report Light % and no PAR. Entities follow the reported
        # readings, so neither gains the other's sensors.
        now = datetime.now(timezone.utc)

        def reading_keys(type_code, keys):
            device = api.SeneyeDevice(
                device_id="1",
                description="Tank",
                type_code=type_code,
                last_experiment=now,
                readings={
                    key: api.Reading(key, curr=1.0) for key in keys
                },
            )
            entry = FakeEntry(options={})
            coordinator = types.SimpleNamespace(
                data={"1": device},
                last_update_success=True,
                async_add_listener=lambda callback: lambda: None,
            )
            entry.runtime_data = coordinator
            added = []
            asyncio.run(
                sensor_mod.async_setup_entry(
                    FakeHass([entry]), entry, added.extend
                )
            )
            return {
                entity.entity_description.key
                for entity in added
                if isinstance(entity, sensor_mod.SeneyeReadingSensor)
            }

        reef = reading_keys(
            "3", ("temperature", "ph", "nh3", "nh4", "o2",
                  "lux", "par", "kelvin")
        )
        self.assertTrue({"par", "lux", "kelvin"} <= reef)
        self.assertNotIn("light", reef)
        for type_code in ("1", "2"):
            home_pond = reading_keys(
                type_code, ("temperature", "ph", "nh3", "light")
            )
            self.assertIn("light", home_pond)
            # Group 8B standard set: Lux/Kelvin exist hidden
            # up front; PAR never exists on Home/Pond.
            self.assertNotIn("par", home_pond)
            self.assertTrue({"lux", "kelvin"} <= home_pond)

    def test_unknown_flags_render_unknown_not_off(self):
        # Audit group 1: unreported flags are unknown on every
        # entity/attribute, never Connected/off/fresh/slide-fine.
        # The reported reading itself is still real data.
        device = api.SeneyeDevice(
            device_id="1",
            description="Tank",
            type_code="1",
            readings={
                "temperature": api.Reading("temperature", curr=25.0)
            },
        )
        entry = FakeEntry()
        coordinator = types.SimpleNamespace(
            data={"1": device},
            last_update_success=True,
        )
        for description in binary_sensor_mod.PROBLEM_DESCRIPTIONS:
            entity = binary_sensor_mod.SeneyeProblemSensor(
                coordinator, entry, "1", description
            )
            self.assertIsNone(entity.is_on, description.key)
        maintenance = binary_sensor_mod.SeneyeProblemSensor(
            coordinator,
            entry,
            "1",
            binary_sensor_mod.MAINTENANCE_DESCRIPTION,
        )
        self.assertIsNone(maintenance.is_on)
        status = sensor_mod.SeneyeStatusSensor(coordinator, entry, "1")
        self.assertIsNone(status.native_value)
        attributes = status.extra_state_attributes
        for key in (
            "disconnected", "stale", "out_of_water", "wrong_slide",
            "maintenance_active",
        ):
            self.assertIsNone(attributes[key], key)
        snapshot = coordinator_mod._device_snapshot(device)
        self.assertIsNone(snapshot["status"])
        self.assertIsNone(snapshot["disconnected"])
        self.assertIsNone(snapshot["stale"])
        self.assertIsNone(snapshot["slide_expired"])
        description = next(
            item
            for item in sensor_mod.READING_DESCRIPTIONS
            if item.key == "temperature"
        )
        reading = sensor_mod.SeneyeReadingSensor(
            coordinator, entry, "1", description
        )
        self.assertTrue(reading.available)
        device.disconnected = True
        self.assertFalse(reading.available)

    def test_reauth_same_password_still_reloads_once(self):
        async def validate(hass, email, password):
            return 1, None

        config_flow._async_validate = validate
        entry = FakeEntry()
        entry.runtime_data = object()
        entry.update_listener = lambda hass, entry: asyncio.sleep(0)
        flow = config_flow.SeneyeConfigFlow()
        flow.hass = FakeHass([entry])
        flow._reauth_entry = entry
        result = asyncio.run(
            flow.async_step_reauth_confirm({"password": "hunter2"})
        )
        self.assertEqual(result["reason"], "reauth_successful")
        self.assertEqual(flow.hass.config_entries.listener_reloads, 0)
        self.assertEqual(flow.hass.config_entries.reloads, ["entry-1"])

    def test_options_flow_uses_stored_entry(self):
        entry = FakeEntry(options={"poll_interval_minutes": 999})
        flow = config_flow.SeneyeConfigFlow.async_get_options_flow(entry)
        result = asyncio.run(flow.async_step_init())
        self.assertEqual(result["type"], "menu")
        self.assertEqual(
            result["menu_options"],
            ["dashboard", "card_look", "readings", "graphs", "safety"],
        )
        # No poll pick since v0.5.20: submitting the removed
        # key is ignored, the stored value survives merged
        # (setup clamps it), and saving never errors on it.
        created = asyncio.run(
            flow.async_step_readings({"poll_interval_minutes": 999})
        )
        self.assertEqual(created["type"], "create_entry")
        self.assertEqual(created["data"]["poll_interval_minutes"], 999)

    def test_reservation_owner_only_release(self):
        token = config_flow._reserve_account("a@b.example")
        self.assertIsNotNone(token)
        self.assertIsNone(config_flow._reserve_account("A@B.example"))
        config_flow._release_account("a@b.example", "wrong-token")
        self.assertIsNone(config_flow._reserve_account("a@b.example"))
        config_flow._release_account("a@b.example", token)
        self.assertIsNotNone(config_flow._reserve_account("a@b.example"))


    def test_forward_failure_clears_runtime_data(self):
        class FakeCoordinator:
            def __init__(self, hass, entry, client, poll_minutes, **kwargs):
                pass

            async def async_config_entry_first_refresh(self):
                pass

            async def async_close(self):
                pass

        original = pkg.SeneyeCoordinator
        pkg.SeneyeCoordinator = FakeCoordinator
        try:
            entry = FakeEntry()
            hass = FakeHass([entry])

            async def fail_forward(entry, platforms):
                raise RuntimeError("platform boom")

            hass.config_entries.async_forward_entry_setups = fail_forward
            with self.assertRaises(RuntimeError):
                asyncio.run(pkg.async_setup_entry(hass, entry))
            # HA runs async_on_unload callbacks on setup failure.
            for callback in entry.on_unload:
                callback()
        finally:
            pkg.SeneyeCoordinator = original
        self.assertIsNone(entry.runtime_data)

    def test_legacy_entry_reconfigured_away_frees_old_account(self):
        entry = FakeEntry(
            unique_id=config_flow.account_unique_id("old@example.com"),
            email="new@example.com",
        )
        flow = config_flow.SeneyeConfigFlow()
        flow.hass = FakeHass([entry])
        self.assertIsNone(flow._duplicate_entry("old@example.com"))
        self.assertIs(flow._duplicate_entry("new@example.com"), entry)


class WriteWiringTests(unittest.TestCase):
    """Maintenance switch + slide activation wiring."""

    def make(self, maintenance_active=False, refresh_ok=None):
        calls = []

        class FakeClient:
            async def async_toggle_maintenance(self, device_id):
                calls.append(("toggle", device_id))
                return api.MaintenanceState(active=True, ends=None)

            async def async_activate_slide(self, device_id, code):
                calls.append(("slide", device_id, code))
                return api.SlideActivation(
                    slide_serial="newserial", slide_expires=None
                )

        entry = FakeEntry()
        coordinator = coordinator_mod.SeneyeCoordinator(
            FakeHass([entry]), entry, FakeClient(), 5
        )
        device = api.SeneyeDevice(
            device_id="555",
            description="Reef Tank",
            type_code="3",
            wrong_slide=True,
            maintenance_active=maintenance_active,
        )
        coordinator.data = {"555": device}
        if refresh_ok is not None:
            async def refresh():
                coordinator.last_update_success = refresh_ok

            coordinator.async_request_refresh = refresh
        return coordinator, entry, device, calls

    def test_maintenance_no_post_when_already_desired(self):
        # Refresh proves the cached state is current: the
        # no-op is verified, no toggle post.
        coordinator, _entry, _device, calls = self.make(
            True, refresh_ok=True
        )
        result = asyncio.run(coordinator.async_set_maintenance("555", True))
        self.assertTrue(result.active)
        self.assertEqual(calls, [])

    def test_maintenance_unverified_noop_is_error_not_success(self):
        # Re-audit B3: pre-refresh fails and the cached state
        # already matches — that is unverified, never a
        # verified-looking success, and no toggle flips it
        # the wrong way.
        coordinator, _entry, _device, calls = self.make(
            True, refresh_ok=False
        )
        with self.assertRaises(api.SeneyeWriteError) as caught:
            asyncio.run(
                coordinator.async_set_maintenance("555", True)
            )
        self.assertIn("unverified", str(caught.exception))
        self.assertEqual(calls, [])

    def test_maintenance_toggle_updates_device(self):
        # Pre-refresh succeeds (simulated): cached off is
        # current, so one toggle lands on desired.
        coordinator, _entry, device, calls = self.make(
            False, refresh_ok=True
        )
        result = asyncio.run(coordinator.async_set_maintenance("555", True))
        self.assertTrue(result.active)
        self.assertTrue(device.maintenance_active)
        self.assertEqual(calls, [("toggle", "555")])

    def test_maintenance_unknown_state_learns_from_toggle(self):
        # Tester 2026-12-22: no maintenance switch entity to
        # add (payload carried no state). Switch is always
        # exposed now; from unknown, the toggle answer is the
        # truth and one correction lands on the desired state.
        coordinator, _entry, device, calls = self.make(
            None, refresh_ok=True
        )
        result = asyncio.run(
            coordinator.async_set_maintenance("555", True)
        )
        self.assertTrue(result.active)
        self.assertTrue(device.maintenance_active)
        self.assertEqual(calls, [("toggle", "555")])

    def test_maintenance_unknown_wrong_way_corrects(self):
        coordinator, _entry, device, calls = self.make(
            None, refresh_ok=True
        )
        answers = iter([False, True])

        async def toggle(device_id):
            calls.append(("toggle", device_id))
            return api.MaintenanceState(
                active=next(answers), ends=None
            )

        coordinator.client.async_toggle_maintenance = toggle
        result = asyncio.run(
            coordinator.async_set_maintenance("555", True)
        )
        self.assertTrue(result.active)
        self.assertTrue(device.maintenance_active)
        self.assertEqual(len(calls), 2)

    def _maintenance_refresh_steps(self, coordinator, device, steps):
        """Refresh stub (simulated): (success, state-or-"keep")."""
        remaining = list(steps)
        calls = []

        async def refresh():
            calls.append(True)
            success, state = (
                remaining.pop(0) if remaining else (True, "keep")
            )
            coordinator.last_update_success = success
            if state != "keep":
                device.maintenance_active = state

        coordinator.async_request_refresh = refresh
        return calls

    def test_maintenance_pre_refresh_fail_no_blind_toggle(self):
        # Re-audit2 1 (simulated): pre-refresh fails and the
        # cached state differs from desired (known or unknown).
        # The server may already be at desired, so toggling
        # blind could flip it the wrong way: unverified error,
        # nothing changed, no POST.
        for cached in (False, None):
            coordinator, _entry, device, calls = self.make(
                cached, refresh_ok=False
            )
            with self.assertRaises(api.SeneyeWriteError) as caught:
                asyncio.run(
                    coordinator.async_set_maintenance("555", True)
                )
            self.assertIn("unverified", str(caught.exception))
            self.assertIn(
                "nothing was changed", str(caught.exception)
            )
            self.assertEqual(calls, [])
            self.assertIs(device.maintenance_active, cached)

    def test_maintenance_accepted_no_state_recovers_by_poll(self):
        # Re-audit2 1 (simulated): toggle accepted (HTTP 200)
        # but the answer carries no state. It may have landed,
        # so recovery-refresh and report the polled truth.
        coordinator, _entry, device, calls = self.make(
            False, refresh_ok=True
        )
        refresh_calls = self._maintenance_refresh_steps(
            coordinator, device,
            [(True, False), (True, True), (True, True)],
        )

        async def toggle(device_id):
            calls.append(("toggle", device_id))
            raise api.SeneyeWriteError(
                "Seneye answered the maintenance change without "
                "the new state; check the next poll",
                status=200,
            )

        coordinator.client.async_toggle_maintenance = toggle
        result = asyncio.run(
            coordinator.async_set_maintenance("555", True)
        )
        self.assertTrue(result.active)
        self.assertTrue(device.maintenance_active)
        self.assertEqual(calls, [("toggle", "555")])
        # Pre-refresh + recovery refresh (+ verify poll).
        self.assertGreaterEqual(len(refresh_calls), 2)

    def test_maintenance_connection_error_unverified_unknown(self):
        # Re-audit2 1 (simulated): connection error after the
        # POST may mean it landed. Recovery refresh fails, so
        # the old known state must not be kept: unknown.
        coordinator, _entry, device, calls = self.make(
            False, refresh_ok=True
        )
        device.maintenance_ends = datetime.now(timezone.utc)
        self._maintenance_refresh_steps(
            coordinator, device, [(True, False), (False, "keep")]
        )

        async def toggle(device_id):
            calls.append(("toggle", device_id))
            raise api.SeneyeConnectionError("connection dropped")

        coordinator.client.async_toggle_maintenance = toggle
        with self.assertRaises(api.SeneyeWriteError) as caught:
            asyncio.run(
                coordinator.async_set_maintenance("555", True)
            )
        self.assertIn("unverified", str(caught.exception))
        self.assertIsNone(device.maintenance_active)
        self.assertIsNone(device.maintenance_ends)

    def test_maintenance_connection_error_poll_no_state_unknown(self):
        # Recovery poll succeeds but its payload reports no
        # maintenance state: still unverified, still unknown,
        # never the old known state.
        coordinator, _entry, device, _calls = self.make(
            False, refresh_ok=True
        )
        device.maintenance_ends = datetime.now(timezone.utc)
        self._maintenance_refresh_steps(
            coordinator, device, [(True, False), (True, None)]
        )

        async def toggle(device_id):
            raise api.SeneyeConnectionError("connection dropped")

        coordinator.client.async_toggle_maintenance = toggle
        with self.assertRaises(api.SeneyeWriteError) as caught:
            asyncio.run(
                coordinator.async_set_maintenance("555", True)
            )
        self.assertIn("unverified", str(caught.exception))
        self.assertIsNone(device.maintenance_active)
        self.assertIsNone(device.maintenance_ends)

    def test_maintenance_connection_error_poll_shows_truth(self):
        # Recovery poll reports a known opposite state: that
        # truth is reported and kept, not hidden as unknown.
        coordinator, _entry, device, _calls = self.make(
            False, refresh_ok=True
        )
        self._maintenance_refresh_steps(
            coordinator, device,
            [(True, False), (True, False)],
        )

        async def toggle(device_id):
            raise api.SeneyeConnectionError("connection dropped")

        coordinator.client.async_toggle_maintenance = toggle
        with self.assertRaises(api.SeneyeWriteError) as caught:
            asyncio.run(
                coordinator.async_set_maintenance("555", True)
            )
        self.assertIn("now off", str(caught.exception))
        self.assertIs(device.maintenance_active, False)

    def test_maintenance_correcting_toggle_error_unknown(self):
        # Unknown start, first toggle lands wrong way (known
        # False), correcting toggle drops the connection and
        # recovery fails: the first known state is stale now,
        # so it becomes unknown, never kept.
        coordinator, _entry, device, calls = self.make(
            None, refresh_ok=True
        )
        self._maintenance_refresh_steps(
            coordinator, device, [(True, None), (False, "keep")]
        )
        answers = iter(["state", "drop"])

        async def toggle(device_id):
            calls.append(("toggle", device_id))
            if next(answers) == "state":
                return api.MaintenanceState(active=False, ends=None)
            raise api.SeneyeConnectionError("connection dropped")

        coordinator.client.async_toggle_maintenance = toggle
        with self.assertRaises(api.SeneyeWriteError) as caught:
            asyncio.run(
                coordinator.async_set_maintenance("555", True)
            )
        self.assertIn("unverified", str(caught.exception))
        self.assertIsNone(device.maintenance_active)
        self.assertEqual(len(calls), 2)

    def test_maintenance_state_shapes(self):
        base = {"id": "555", "description": "Reef", "type": 3,
                "status": {}, "exps": {}}
        shapes = [
            ({**base, "maintenance": {"is_active": True}}, True),
            ({**base, "Maintenance": {"a": 1, "e": 1893456000}}, True),
            ({**base, "maintenance": False}, False),
            ({**base, "status": {"maintenance": {"active": "1"}}}, True),
            ({**base, "maintenance_active": 0}, False),
            (base, None),  # v1 shape: unknown, never guessed
        ]
        for payload, expected in shapes:
            device = api.parse_devices([payload])[0]
            self.assertEqual(device.maintenance_active, expected)

    def test_switch_exposed_without_known_state(self):
        coordinator, entry, _device, _calls = self.make(None)
        switch = switch_mod.SeneyeMaintenanceSwitch(
            coordinator, entry, "555"
        )
        self.assertIsNone(switch.is_on)

    def test_slide_activation_updates_device(self):
        coordinator, _entry, device, calls = self.make(False)
        result = asyncio.run(
            coordinator.async_activate_slide("555", "CODE123"))
        self.assertEqual(device.slide_serial, "newserial")
        # Group 8B: wrong_slide is not faked false and the
        # activation is unconfirmed until a poll shows it.
        self.assertTrue(device.wrong_slide)
        self.assertIsNone(result.confirmed)
        self.assertEqual(calls, [("slide", "555", "CODE123")])

    def _slide_poll(self, coordinator, device, serial):
        """Refresh stub: poll shows a good slide with serial."""
        device.wrong_slide = False
        device.slide_expires = (
            datetime.now(timezone.utc) + timedelta(days=20)
        )

        async def refresh():
            coordinator.last_update_success = True
            device.slide_serial = serial

        coordinator.async_request_refresh = refresh

    def test_slide_406_old_good_slide_not_confirmed(self):
        # Re-audit B4: 406 + any wrong_slide=False/unexpired
        # slide used to confirm even when its serial was the
        # old slide, not the submitted code.
        coordinator, _entry, device, _calls = self.make(False)
        self._slide_poll(coordinator, device, "OLDSERIAL")

        async def activate(device_id, code):
            raise api.SeneyeWriteError(
                "already registered", status=406
            )

        coordinator.client.async_activate_slide = activate
        with self.assertRaises(api.SeneyeWriteError) as caught:
            asyncio.run(
                coordinator.async_activate_slide("555", "CODE123")
            )
        self.assertEqual(caught.exception.status, 406)

    def test_slide_406_serial_match_confirmed(self):
        coordinator, _entry, device, _calls = self.make(False)
        self._slide_poll(coordinator, device, "CODE123")

        async def activate(device_id, code):
            raise api.SeneyeWriteError(
                "already registered", status=406
            )

        coordinator.client.async_activate_slide = activate
        result = asyncio.run(
            coordinator.async_activate_slide("555", "CODE123")
        )
        self.assertTrue(result.confirmed)
        self.assertEqual(result.slide_serial, "CODE123")

    def test_slide_accepted_no_serial_good_slide_unconfirmed(self):
        # Accepted with no server serial + a good slide on
        # the poll confirms nothing (may be the old slide):
        # confirmed stays None and the text entity surfaces
        # accepted-but-unconfirmed instead of fake success.
        coordinator, entry, device, _calls = self.make(False)
        self._slide_poll(coordinator, device, "OLDSERIAL")

        async def activate(device_id, code):
            return api.SlideActivation(
                slide_serial=None, slide_expires=None
            )

        coordinator.client.async_activate_slide = activate
        result = asyncio.run(
            coordinator.async_activate_slide("555", "CODE123")
        )
        self.assertIsNone(result.confirmed)
        text = text_mod.SeneyeSlideCodeText(
            coordinator, entry, "555"
        )
        text.async_write_ha_state = lambda: None
        with self.assertRaises(Exception) as caught:
            asyncio.run(text.async_set_value("CODE123"))
        self.assertIn(
            "accepted the slide activation",
            str(caught.exception),
        )
        self.assertIn("not confirmed", str(caught.exception))

    def test_slide_server_serial_match_confirmed(self):
        # Poll serial matching the server-returned serial
        # (not the typed code) is confirmation.
        coordinator, _entry, device, _calls = self.make(False)
        self._slide_poll(coordinator, device, "newserial")
        result = asyncio.run(
            coordinator.async_activate_slide("555", "CODE123")
        )
        self.assertTrue(result.confirmed)
        self.assertEqual(result.slide_serial, "newserial")

    def test_switch_and_text_entities(self):
        # Pre-refresh succeeds (simulated) for the switch write.
        coordinator, entry, device, calls = self.make(
            False, refresh_ok=True
        )
        switch = switch_mod.SeneyeMaintenanceSwitch(coordinator, entry, "555")
        switch.async_write_ha_state = lambda: None
        self.assertFalse(switch.is_on)
        asyncio.run(switch.async_turn_on())
        self.assertTrue(switch.is_on)

        # Poll shows the server-returned serial: confirmed,
        # so the text set succeeds.
        self._slide_poll(coordinator, device, "newserial")
        text = text_mod.SeneyeSlideCodeText(coordinator, entry, "555")
        text.async_write_ha_state = lambda: None
        self.assertIsNone(text.native_value)
        asyncio.run(text.async_set_value("CODE123"))
        self.assertIn(("slide", "555", "CODE123"), calls)


class ConfigNotFound(Exception):
    """Stand-in for HA Lovelace's ConfigNotFound (same class name)."""


class _FakeDashboard:
    def __init__(self, config=None, missing_config=False):
        self.config = config
        self.missing_config = missing_config
        self.saves = []

    async def async_load(self, force):
        # HA's real signature requires force; HA calls async_load(False).
        if force is not False:
            raise AssertionError(f"async_load force={force!r}, want False")
        if self.missing_config:
            raise ConfigNotFound("no config saved yet")
        return copy.deepcopy(self.config)

    async def async_save(self, config):
        self.config = copy.deepcopy(config)
        self.missing_config = False
        self.saves.append(copy.deepcopy(config))


class _FakeCollection:
    loaded = True

    def __init__(self, dashboards, fail=False):
        self.dashboards = dashboards
        self.items = []
        self.created = []
        self.deleted = []
        self.fail = fail

    async def async_create_item(self, data):
        if self.fail:
            raise RuntimeError("lovelace boom")
        self.created.append(data)
        item = {"id": "dash-1", **data}
        self.items.append(item)
        self.dashboards[data["url_path"]] = _FakeDashboard()
        return item

    def async_items(self):
        return list(self.items)

    async def async_delete_item(self, item_id):
        self.deleted.append(item_id)
        self.items = [i for i in self.items if i["id"] != item_id]
        self.dashboards.pop("seneye-entry-1", None)


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self._entity_id = dashboard_mod._entity_id
        dashboard_mod._entity_id = (
            lambda hass, domain, unique_id: self._fake_entity_id(
                domain, unique_id
            )
        )

    def tearDown(self):
        dashboard_mod._entity_id = self._entity_id

    @staticmethod
    def _fake_entity_id(domain, unique_id):
        for key in sorted(
            list(dashboard_mod.READING_TITLES)
            + list(dashboard_mod.STATUS_KEYS)
            + list(dashboard_mod.PROBLEM_KEYS)
            + list(const.RANGE_LINE_KEYS),
            key=len, reverse=True,
        ):
            if unique_id.endswith("_" + key):
                return f"{domain}.reef_6_foot_{key}"
        return None

    def _coordinator(self):
        device = api.SeneyeDevice(
            device_id="1",
            description="Reef 6 Foot",
            type_code="3",
            last_experiment=datetime.now(timezone.utc),
            readings={
                key: api.Reading(key, curr=1.0)
                for key in dashboard_mod.READING_TITLES
            },
        )
        return types.SimpleNamespace(
            data={"1": device}, last_update_success=True
        )

    def _hass_with_lovelace(self, dashboards, collection):
        hass = FakeHass()
        lovelace = types.SimpleNamespace(dashboards=dashboards)

        class _WS:
            storage_collection = collection

            def create(self):
                pass

        hass.data = {
            "lovelace": lovelace,
            "websocket_api": {
                "handlers": {
                    "lovelace/dashboards/create": (_WS().create, None)
                }
            },
        }
        return hass

    def test_builders_three_forms(self):
        devices = [{
            "name": "Reef 6 Foot",
            "entities": {
                key: f"sensor.reef_6_foot_{key}"
                for key in dashboard_mod.READING_TITLES
            },
        }]
        seneye = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1", devices
        )
        cards = view_cards(seneye["views"][0])
        # 9 readings + the honest spectrum note card (no
        # spectrum entities in this device dict: the section
        # says why instead of silently vanishing).
        self.assertEqual(len(cards), 10)
        notes = [c for c in cards if c["type"] == "markdown"]
        self.assertEqual(len(notes), 1)
        self.assertIn("No spectrum data yet", notes[0]["content"])
        cards = [c for c in cards if c["type"] != "markdown"]
        # Each reading: header tile (current value) + 24h graph.
        for card in cards:
            self.assertEqual(card["type"], "vertical-stack")
            tile, graph = card["cards"]
            self.assertEqual(tile["type"], "tile")
            self.assertEqual(graph["type"], "history-graph")
            self.assertEqual(graph["hours_to_show"], 24)
            self.assertNotIn("title", graph)
            self.assertEqual(
                tile["entity"], graph["entities"][0]["entity"]
            )
        self.assertTrue(dashboard_mod._is_managed(seneye, "entry-1"))
        edited = copy.deepcopy(seneye)
        edited["title"] = "Mine now"
        self.assertFalse(dashboard_mod._is_managed(edited, "entry-1"))

        compact = dashboard_mod.build_dashboard_config(
            "compact", "entry-1", devices
        )
        grid = view_cards(compact["views"][0])[0]
        self.assertEqual(grid["type"], "grid")
        self.assertEqual(len(grid["cards"]), 9)
        self.assertTrue(all(c["type"] == "tile" for c in grid["cards"]))

        grouped = dashboard_mod.build_dashboard_config(
            "grouped", "entry-1", devices
        )
        self.assertEqual(
            [v["title"] for v in grouped["views"]],
            ["Reef 6 Foot water", "Reef 6 Foot light"],
        )
        types_seen = {
            c["type"] for v in grouped["views"] for c in view_cards(v)
        }
        self.assertEqual(
            types_seen,
            {"vertical-stack", "statistics-graph", "markdown"},
        )

    def test_card_form_custom_card_plus_history(self):
        devices = self._full_devices()[:1]
        devices[0]["entities"]["maintenance_switch"] = (
            "switch.reef_maintenance"
        )
        devices[0]["entities"]["activate_slide"] = (
            "text.reef_activate_slide"
        )
        config = dashboard_mod.build_dashboard_config(
            "card", "entry-1", devices,
            dashboard_mod.DashboardSettings.from_options({
                "dashboard_form": "card",
                "dashboard_gauges": "off",
                "dashboard_slide_countdown": "off",
                "dashboard_big_spectrum": "off",
            }),
        )
        cards = view_cards(config["views"][0])
        card = cards[0]
        self.assertEqual(card["type"], "custom:seneye-card")
        self.assertEqual(card["name"], "Reef 6 Foot")
        self.assertEqual(card["language"], "en")
        self.assertTrue(card["show_alert"])
        entities = card["entities"]
        for key in (
            "temperature", "ph", "nh3", "nh4", "o2", "par", "lux",
            "kelvin", "status", "slide_days_left", "disconnected",
            "temperature_safe_min", "nh3_safe_max",
            "light_red", "light_green", "light_blue",
            "maintenance_switch", "activate_slide",
        ):
            self.assertIn(key, entities)
        self.assertNotIn("spectrum_curve", entities)
        # Big spectrum off: no duplicate picture below.
        # Graphs panel below (v0.5.25 default): one graph
        # card per shown reading plus RGB/RAW, chip row,
        # header and top border hidden.
        graphs = cards[1:]
        self.assertTrue(all(
            c["type"] == "custom:seneye-graph-card"
            for c in graphs
        ))
        self.assertEqual(
            [c["reading"] for c in graphs],
            # No model on this fixture device, so Light
            # shows too (model filtering has its own test).
            ["temperature", "ph", "nh3", "nh4", "o2",
             "light", "lux", "par", "kelvin", "rgb", "raw"],
        )
        self.assertTrue(all(
            c["hide_chip_row"] and c["hide_header"]
            and c["hide_top_border"] for c in graphs
        ))
        self.assertTrue(dashboard_mod._is_managed(config, "entry-1"))

    def test_card_form_respects_settings(self):
        devices = self._full_devices()[:1]
        settings = dashboard_mod.DashboardSettings.from_options({
            "dashboard_form": "card",
            "dashboard_cards": ["temperature", "ph"],
            "dashboard_alert_banner": "off",
            "dashboard_range_lines": "none",
            "dashboard_graph_hours": 48,
            "dashboard_gauges": "off",
            "dashboard_slide_countdown": "off",
            "dashboard_big_spectrum": "off",
        })
        config = dashboard_mod.build_dashboard_config(
            "card", "entry-1", devices, settings
        )
        cards = view_cards(config["views"][0])
        card = cards[0]
        self.assertFalse(card["show_alert"])
        self.assertEqual(
            set(card["entities"]), {"temperature", "ph"}
        )
        # Group 5: hidden readings/status are explicit in
        # the config, so the card keeps them hidden instead
        # of placeholdering them as not set up.
        self.assertEqual(card["readings"],
                         ["temperature", "ph"])
        self.assertFalse(card["show_status"])
        self.assertFalse(card["show_spectrum"])
        graphs = cards[1:]
        self.assertEqual(
            [c["reading"] for c in graphs],
            ["temperature", "ph"],
        )
        # No range lines when overlay is none; spectrum
        # unticked, so no RGB/RAW panel cards either.
        self.assertTrue(all(
            c["show_range_lines"] is False
            and "temperature_safe_min" not in c["entities"]
            for c in graphs
        ))

    def test_card_form_appearance_settings(self):
        # Every card-look setting in Configure reaches the
        # generated card config; defaults English/dark and no
        # preset label (Group 6: never a Reef default).
        devices = self._full_devices()[:1]
        config = dashboard_mod.build_dashboard_config(
            "card", "entry-1", devices,
            dashboard_mod.DashboardSettings.from_options({
                "dashboard_gauges": "off",
                "dashboard_slide_countdown": "off",
                "dashboard_big_spectrum": "off",
            }),
        )
        card = view_cards(config["views"][0])[0]
        self.assertEqual(card["language"], "en")
        self.assertEqual(card["theme"], "dark")
        self.assertNotIn("preset", card)
        # Group 8A: accent auto = omitted, so the preset
        # colour (or neutral teal) applies instead of a
        # pinned teal killing the preset colour.
        self.assertNotIn("accent", card)
        self.assertEqual(card["tile_size"], "medium")
        self.assertEqual(card["layout"], "full")
        self.assertTrue(card["show_buttons"])
        self.assertNotIn("readings", card)
        self.assertNotIn("photo", card)
        self.assertNotIn("feed_entity", card)
        # Tiles look is the default: no look key at all, so
        # existing dashboards rebuild byte-identical.
        self.assertNotIn("look", card)

        config = dashboard_mod.build_dashboard_config(
            "card", "entry-1", devices,
            dashboard_mod.DashboardSettings.from_options({
                "dashboard_accent_mode": "custom",
                "dashboard_accent": [255, 0, 128],
                "dashboard_theme": "light",
                "dashboard_preset": "pond",
                "dashboard_language": "auto",
                "dashboard_tile_size": "small",
                "dashboard_layout": "compact",
                "dashboard_photo": "https://example.com/tank.jpg",
                "dashboard_buttons": "off",
                "dashboard_feed_entity": "button.feeder",
                "dashboard_readings": ["o2", "temperature", "par"],
                "dashboard_card_look": "rings",
                "dashboard_gauges": "off",
                "dashboard_slide_countdown": "off",
                "dashboard_big_spectrum": "off",
            }),
        )
        card = view_cards(config["views"][0])[0]
        self.assertEqual(card["accent"], "#ff0080")
        self.assertEqual(card["theme"], "light")
        self.assertEqual(card["preset"], "pond")
        self.assertEqual(card["language"], "auto")
        self.assertEqual(card["tile_size"], "small")
        self.assertEqual(card["layout"], "compact")
        self.assertEqual(card["photo"], "https://example.com/tank.jpg")
        self.assertFalse(card["show_buttons"])
        self.assertEqual(card["feed_entity"], "button.feeder")
        # Picked order kept exactly.
        self.assertEqual(
            card["readings"], ["o2", "temperature", "par"]
        )
        self.assertEqual(card["look"], "rings")
        # Unticked-everything readings = no tiles, honoured.
        config = dashboard_mod.build_dashboard_config(
            "card", "entry-1", devices,
            dashboard_mod.DashboardSettings.from_options({
                "dashboard_readings": [],
                "dashboard_gauges": "off",
                "dashboard_slide_countdown": "off",
                "dashboard_big_spectrum": "off",
            }),
        )
        self.assertEqual(
            view_cards(config["views"][0])[0]["readings"], []
        )
        # Corrupt appearance options fall back to defaults.
        settings = dashboard_mod.DashboardSettings.from_options({
            "dashboard_accent": "red-ish",
            "dashboard_theme": "neon",
            "dashboard_language": "xx",
            "dashboard_readings": "everything",
            "dashboard_card_look": "neon",
        })
        self.assertEqual(settings.accent, "")
        self.assertEqual(settings.accent_mode, "auto")
        self.assertEqual(settings.theme, "dark")
        self.assertEqual(settings.language, "en")
        self.assertEqual(
            settings.readings, const.DEFAULT_DASHBOARD_READINGS
        )
        self.assertEqual(settings.card_look, "tiles")

    def test_card_set_pick_builds_chosen_cards(self):
        # Card set pick: full (default) / set / compact.
        devices = self._full_devices()[:1]
        devices[0]["entities"]["maintenance_switch"] = (
            "switch.reef_maintenance"
        )
        devices[0]["entities"]["activate_slide"] = (
            "text.reef_activate_slide"
        )

        def top_types(options, form="card"):
            config = dashboard_mod.build_dashboard_config(
                form, "entry-1", devices,
                dashboard_mod.DashboardSettings.from_options(options),
            )
            cards = view_cards(config["views"][0])
            custom = [
                c for c in cards if c["type"].startswith("custom:")
            ]
            return config, cards, custom

        # Default stays the one full card on top (graphs
        # panel below it since v0.5.25).
        _, _, custom = top_types({})
        self.assertEqual(custom[0]["type"], "custom:seneye-card")
        self.assertTrue(all(
            c["type"] == "custom:seneye-graph-card"
            for c in custom[1:]
        ))
        # Card set form stacks readings/light/status,
        # shared look. The Card look pick alone does it too
        # when no form overrides it (checked below).
        _, cards, custom = top_types({
            "dashboard_language": "fr",
            "dashboard_accent_mode": "custom",
            "dashboard_accent": [255, 0, 128],
        }, form="card_set")
        self.assertEqual(
            [c["type"] for c in custom[:3]],
            [
                "custom:seneye-readings-card",
                "custom:seneye-light-card",
                "custom:seneye-status-card",
            ],
        )
        readings, light, status = custom[:3]
        graph = custom[3]
        self.assertEqual(
            readings["readings"],
            ["temperature", "ph", "nh3", "nh4", "o2"],
        )
        self.assertEqual(
            light["readings"], ["par", "lux", "kelvin", "light"]
        )
        self.assertFalse(light["show_alert"])
        # Group 5: status card never duplicates the alert
        # strip, and its entity map holds only what it
        # renders (no readings/ranges/spectrum).
        self.assertFalse(status["show_alert"])
        self.assertIn("maintenance_switch", status["entities"])
        self.assertNotIn("temperature", status["entities"])
        self.assertNotIn("temperature_safe_min",
                         status["entities"])
        self.assertNotIn("light_red", status["entities"])
        self.assertNotIn("status", readings["entities"])
        self.assertNotIn("maintenance_switch",
                         readings["entities"])
        self.assertNotIn("temperature", light["entities"])
        self.assertEqual(graph["reading"], "temperature")
        for card in custom:
            self.assertEqual(card["language"], "fr")
            self.assertEqual(card["accent"], "#ff0080")
            self.assertEqual(card["theme"], "dark")
            self.assertNotIn("preset", card)
        # Graphs panel below the set, no history graphs.
        self.assertFalse(
            any(c["type"] == "history-graph" for c in cards)
        )
        self.assertTrue(all(
            c["type"] == "custom:seneye-graph-card"
            for c in custom[3:]
        ))
        # Group 8A: an explicit card-set pick is never
        # overridden by a stale Full card form value (the
        # options flow keeps the two in sync on save).
        _, _, custom = top_types({"dashboard_card_set": "set"})
        self.assertEqual(
            [c["type"] for c in custom[:3]],
            [
                "custom:seneye-readings-card",
                "custom:seneye-light-card",
                "custom:seneye-status-card",
            ],
        )
        _, _, custom = top_types({"dashboard_card_set": "compact"})
        self.assertEqual(
            custom[0]["type"], "custom:seneye-compact-card"
        )
        self.assertEqual(custom[0]["layout"], "compact")
        # Corrupt pick falls back to full.
        settings = dashboard_mod.DashboardSettings.from_options(
            {"dashboard_card_set": "everything"}
        )
        self.assertEqual(settings.card_set, "full")
        # Set respects shown cards: no status tick + buttons
        # off drops the status card; graph follows readings.
        _, _, custom = top_types({
            "dashboard_cards": ["temperature", "ph"],
            "dashboard_buttons": "off",
            "dashboard_readings": ["ph", "temperature"],
        }, form="card_set")
        self.assertEqual(
            [c["type"] for c in custom],
            [
                "custom:seneye-readings-card",
                "custom:seneye-graph-card",
                "custom:seneye-graph-card",
            ],
        )
        self.assertEqual(custom[0]["readings"], ["ph", "temperature"])
        # Panel follows the shown readings, seneye.me order.
        self.assertEqual(
            [c["reading"] for c in custom[1:]],
            ["temperature", "ph"],
        )

    def test_dashboard_model_metric_sets(self):
        # Reef: PAR/Lux/Kelvin, no Light. Home: Light, no
        # PAR; lux/kelvin only when that tank reports them.
        # Ticked unsupported metrics never reach the card,
        # compact strip, or graphs panel.
        def device(name, slug, model, type_code, keys):
            return {
                "name": name,
                "model": model,
                "type_code": type_code,
                "entities": {
                    key: f"sensor.{slug}_{key}" for key in keys
                },
            }

        all_keys = list(dashboard_mod.READING_TITLES) + list(
            dashboard_mod.STATUS_KEYS
        )
        settings = dashboard_mod.DashboardSettings.from_options({
            "dashboard_form": "card",
            "dashboard_readings": [
                "temperature", "light", "par", "lux", "kelvin",
            ],
            "dashboard_gauges": "off",
            "dashboard_slide_countdown": "off",
            "dashboard_big_spectrum": "off",
        })
        reef = device(
            "Reef", "reef", "Seneye Reef", "3", all_keys)
        config = dashboard_mod.build_dashboard_config(
            "card", "entry-1", [reef], settings)
        card = view_cards(config["views"][0])[0]
        self.assertEqual(card["model"], "reef")
        self.assertNotIn("light", card["entities"])
        self.assertIn("par", card["entities"])
        self.assertEqual(
            card["readings"],
            ["temperature", "par", "lux", "kelvin"])
        panel = [
            c.get("reading")
            for c in view_cards(config["views"][0])[1:]
        ]
        self.assertNotIn("light", panel)
        self.assertIn("par", panel)

        home = device(
            "Home", "home", "Seneye Home", "1", all_keys)
        config = dashboard_mod.build_dashboard_config(
            "card", "entry-1", [home], settings)
        card = view_cards(config["views"][0])[0]
        self.assertEqual(card["model"], "home")
        self.assertNotIn("par", card["entities"])
        self.assertIn("light", card["entities"])
        # Lux/Kelvin entities present = reported, kept.
        self.assertEqual(
            card["readings"],
            ["temperature", "light", "lux", "kelvin"])
        panel = [
            c.get("reading")
            for c in view_cards(config["views"][0])[1:]
        ]
        self.assertNotIn("par", panel)
        self.assertIn("light", panel)

        # Home without lux/kelvin entities: ticked lux/kelvin
        # are not offered to the compact strip either.
        bare_home = device(
            "Home", "home", "Seneye Home", "1",
            ["temperature", "ph", "nh3", "light", "status"])
        compact_settings = (
            dashboard_mod.DashboardSettings.from_options({
                "dashboard_form": "card",
                "dashboard_card_set": "compact",
                "dashboard_readings": [
                    "temperature", "light", "par", "lux",
                    "kelvin",
                ],
            })
        )
        config = dashboard_mod.build_dashboard_config(
            "card", "entry-1", [bare_home], compact_settings)
        card = view_cards(config["views"][0])[0]
        self.assertEqual(card["type"], "custom:seneye-compact-card")
        self.assertEqual(
            card["readings"], ["temperature", "light"])
        self.assertNotIn("par", card["entities"])
        self.assertNotIn("lux", card["entities"])

    def test_hassfest_manifest_and_config_schema(self):
        # hassfest: components imported/used (http static paths,
        # frontend extra JS, lovelace dashboard) must be declared,
        # and async_setup needs a CONFIG_SCHEMA.
        manifest = json.loads((COMPONENT / "manifest.json").read_text())
        # frontend/http are hard dependencies so both are set
        # up before Seneye registers its card JS; lovelace is
        # after-only (resource registration retries if absent).
        self.assertEqual(
            manifest["dependencies"], ["frontend", "http"]
        )
        self.assertEqual(manifest["after_dependencies"], ["lovelace"])
        self.assertEqual(manifest["version"], "0.5.43")
        self.assertEqual(const.VERSION, "0.5.43")
        # hassfest manifest key order: domain, name, then sorted.
        keys = list(manifest)
        self.assertEqual(keys[:2], ["domain", "name"])
        self.assertEqual(keys[2:], sorted(keys[2:]))
        self.assertTrue(manifest["config_flow"])
        self.assertEqual(
            pkg.CONFIG_SCHEMA, ("config_entry_only", "seneye")
        )

    def test_card_js_file_and_serving(self):
        self.assertTrue(frontend_mod.CARD_FILE.is_file())
        js = frontend_mod.CARD_FILE.read_text()
        for tag in (
            "seneye-card", "seneye-readings-card",
            "seneye-light-card", "seneye-status-card",
            "seneye-compact-card", "seneye-graph-card",
        ):
            self.assertIn(f'"{tag}"', js)
        # Each card registers a kind-matched editor element.
        self.assertIn("`${tag}-editor`", js)
        self.assertIn("seneyeEditorClass(kind)", js)
        self.assertIn("SENEYE_CARDS", js)
        self.assertIn("window.customCards", js)
        self.assertIn("getStubConfig", js)
        for token in (
            "readings", "tile_size", "accent", "theme", "preset",
            "freshwater", "pond", "photo", "layout", "compact",
            "history/period/", "maintenance_switch",
            "activate_slide", "feed_entity", "window.confirm",
            "language", "freshwater", "I18N",
            'language: "en"', 'c.language || "en"',
            '["auto", "Auto (Home Assistant language)"]',
        ):
            self.assertIn(token, js)
        self.assertNotIn('language: "auto"', js)
        self.assertNotIn('c.language || "auto"', js)
        # HA 2026.8+ scoped registry: defining must wait for
        # <home-assistant>, not run at module load.
        self.assertIn("defineSeneyeCards", js)
        self.assertIn(
            'customElements.whenDefined("home-assistant")', js
        )
        self.assertIn('customElements.get("home-assistant")', js)
        self.assertEqual(
            frontend_mod.card_js_url(),
            "/seneye-card/seneye-card.js?v=0.5.43",
        )

        registered = []

        class _Http:
            async def async_register_static_paths(self, configs):
                registered.extend(configs)

        class _Resources:
            loaded = True

            def __init__(self, items=None):
                self.items = list(items or [])
                self.created = []
                self.updated = []
                self.deleted = []

            def async_items(self):
                return list(self.items)

            async def async_create_item(self, data):
                self.created.append(data)
                item = {"id": "new", **data}
                self.items.append(item)
                return item

            async def async_update_item(self, item_id, data):
                self.updated.append((item_id, data))

            async def async_delete_item(self, item_id):
                self.deleted.append(item_id)

        class _Lovelace:
            mode = "storage"

            def __init__(self, resources):
                self.resources = resources

        hass = FakeHass()
        hass.http = _Http()
        hass.extra_js = []
        resources = _Resources()
        hass.data["lovelace"] = _Lovelace(resources)
        self.assertTrue(
            asyncio.run(frontend_mod.async_register_card(hass))
        )
        # Static path serves the card FOLDER at the URL prefix
        # (documented shape), not a single file.
        self.assertEqual(len(registered), 1)
        self.assertEqual(registered[0].url_path, "/seneye-card")
        self.assertTrue(registered[0].path.endswith("frontend"))
        self.assertEqual(
            hass.extra_js, ["/seneye-card/seneye-card.js?v=0.5.43"]
        )
        # Lovelace module resource created for dashboards.
        self.assertEqual(
            resources.created,
            [{"res_type": "module",
              "url": "/seneye-card/seneye-card.js?v=0.5.43"}],
        )
        # Second call: static path once per run, no duplicate
        # resource (extra-JS stub appends; real HA dedupes).
        self.assertTrue(
            asyncio.run(frontend_mod.async_register_card(hass))
        )
        self.assertEqual(len(registered), 1)
        self.assertEqual(len(resources.created), 1)

        # Every module resource for our card file is ours,
        # whatever ?v= it carries: keep the current one,
        # delete older/duplicate ones (issue #2: an old file
        # left beside the new one defines the old editor
        # first). Other paths / types are never touched.
        hass2 = FakeHass()
        hass2.http = _Http()
        hass2.extra_js = []
        stale = _Resources([
            {"id": "a", "res_type": "module",
             "url": "/seneye-card/seneye-card.js?v=0.5.1"},
            {"id": "b", "res_type": "module",
             "url": "/seneye-card/seneye-card.js?v=0.5.0"},
            {"id": "c", "res_type": "module",
             "url": "/hacsfiles/other/other.js"},
            {"id": "d", "res_type": "module",
             "url": "/seneye-card/seneye-card.js?v=0.5.43"},
            {"id": "e", "res_type": "module",
             "url": "/seneye-card/seneye-card.js?v=0.5.43"},
            {"id": "f", "res_type": "css",
             "url": "/seneye-card/seneye-card.js?v=0.5.43"},
            {"id": "g", "res_type": "module",
             "url": "/seneye-card/seneye-card.js?v=custom"},
        ])
        hass2.data["lovelace"] = _Lovelace(stale)
        self.assertTrue(
            asyncio.run(frontend_mod.async_register_card(hass2))
        )
        self.assertEqual(stale.updated, [])
        self.assertEqual(sorted(stale.deleted),
                         ["a", "b", "e", "g"])
        self.assertEqual(stale.created, [])

        # No current resource yet: update our stale one in
        # place to the current URL instead of adding another
        # copy beside it; the css resource is untouched.
        hass2b = FakeHass()
        hass2b.http = _Http()
        hass2b.extra_js = []
        different = _Resources([
            {"id": "a", "res_type": "module",
             "url": "/seneye-card/seneye-card.js?v=0.5.1"},
            {"id": "f", "res_type": "css",
             "url": "/seneye-card/seneye-card.js?v=0.5.43"},
        ])
        hass2b.data["lovelace"] = _Lovelace(different)
        self.assertTrue(
            asyncio.run(frontend_mod.async_register_card(hass2b))
        )
        self.assertEqual(different.created, [])
        self.assertEqual(
            different.updated,
            [("a", {"res_type": "module",
                    "url": "/seneye-card/seneye-card.js?v=0.5.43"})],
        )
        self.assertEqual(different.deleted, [])

        # Extra-JS failure must not block resource registration.
        frontend_stub = sys.modules[
            "homeassistant.components.frontend"]
        original_extra_js = frontend_stub.add_extra_js_url

        def _boom(hass, url):
            raise RuntimeError("extra js exploded")

        frontend_stub.add_extra_js_url = _boom
        try:
            hass2c = FakeHass()
            hass2c.http = _Http()
            hass2c.extra_js = []
            rescued = _Resources()
            hass2c.data["lovelace"] = _Lovelace(rescued)
            self.assertTrue(
                asyncio.run(
                    frontend_mod.async_register_card(hass2c))
            )
            self.assertEqual(len(rescued.created), 1)
        finally:
            frontend_stub.add_extra_js_url = original_extra_js

        # Static-path failure is guarded too: the other paths
        # are still attempted and setup never raises.
        class _BrokenHttp:
            async def async_register_static_paths(self, configs):
                raise ValueError("static exploded")

        hass2d = FakeHass()
        hass2d.http = _BrokenHttp()
        hass2d.extra_js = []
        orphaned = _Resources()
        hass2d.data["lovelace"] = _Lovelace(orphaned)
        self.assertFalse(
            asyncio.run(frontend_mod.async_register_card(hass2d))
        )
        self.assertEqual(len(hass2d.extra_js), 1)
        self.assertEqual(len(orphaned.created), 1)

        # Lovelace not ready yet: extra-JS still registered and
        # a resource retry is scheduled, never raises.
        hass3 = FakeHass()
        hass3.http = _Http()
        hass3.extra_js = []
        self.assertTrue(
            asyncio.run(frontend_mod.async_register_card(hass3))
        )
        self.assertEqual(len(hass3.extra_js), 1)
        self.assertEqual(len(hass3.call_later), 1)
        self.assertEqual(hass3.call_later[0][0], 5)
        # Retry once Lovelace appears registers the resource.
        late = _Resources()
        hass3.data["lovelace"] = _Lovelace(late)
        asyncio.run(hass3.call_later[0][1]())
        self.assertEqual(len(late.created), 1)

        # YAML resource mode: no write attempted, no retry.
        hass4 = FakeHass()
        hass4.http = _Http()
        hass4.extra_js = []
        # YAML mode collection is not writable in real HA.
        lovelace_yaml = _Lovelace(object())
        lovelace_yaml.mode = "yaml"
        hass4.data["lovelace"] = lovelace_yaml
        self.assertTrue(
            asyncio.run(frontend_mod.async_register_card(hass4))
        )
        self.assertEqual(hass4.call_later, [])

        # No http component: guarded False, never raises.
        bare = FakeHass()
        self.assertFalse(
            asyncio.run(frontend_mod.async_register_card(bare))
        )

    def test_options_flow_saves_dashboard_form(self):
        entry = FakeEntry(options={})
        flow = config_flow.SeneyeConfigFlow.async_get_options_flow(entry)
        created = asyncio.run(
            flow.async_step_dashboard({"dashboard_form": "compact"})
        )
        self.assertEqual(created["data"]["dashboard_form"], "compact")
        created = asyncio.run(
            flow.async_step_dashboard({"dashboard_form": "bad"})
        )
        self.assertEqual(created["type"], "form")
        self.assertIn("dashboard_form", created["errors"])
        self.assertEqual(const.validate_dashboard_form(None), "card")
        self.assertEqual(const.validate_dashboard_form("seneye"), "seneye")
        # Every form stays available: full card, card set,
        # Seneye style, HA built-in compact/grouped, none.
        self.assertEqual(
            const.DASHBOARD_FORMS,
            ("card", "card_set", "seneye", "compact",
             "grouped", "none"),
        )
        for form in const.DASHBOARD_FORMS:
            self.assertEqual(
                const.validate_dashboard_form(form), form
            )
            self.assertTrue(const.DASHBOARD_FORM_LABELS[form])
        self.assertEqual(const.validate_dashboard_form("none"), "none")

    def _full_devices(self):
        keys = (
            list(dashboard_mod.READING_TITLES)
            + list(dashboard_mod.STATUS_KEYS)
            + list(dashboard_mod.PROBLEM_KEYS)
            + list(dashboard_mod.SPECTRUM_KEYS)
            + ["spectrum_curve"]
            + list(const.RANGE_LINE_KEYS)
        )
        # Confirmed user limits with supplied values, as the
        # sync hands over after the user confirms a preset in
        # Safety ranges (Group 6). Unconfirmed behaviour has
        # its own tests below.
        return [
            {
                "name": name,
                "entities": {
                    key: f"sensor.{slug}_{key}" for key in keys
                },
                "range_confirmed": True,
                "range_values": dict(
                    const.RANGE_PRESET_VALUES["reef"]
                ),
                "slide_days_left": 23,
            }
            for name, slug in (("Reef 6 Foot", "reef"), ("Home", "home"))
        ]

    def _settings(self, **options):
        # Feature tests configure the extra presentations
        # explicitly: gauges/slide countdown/big spectrum
        # default OFF since v0.5.20, and this helper pins
        # them off unless a test asks for them, keeping
        # each test about the feature it names. The
        # defaults themselves are covered by
        # test_dashboard_settings_defaults_identical.
        for key in (
            "dashboard_gauges",
            "dashboard_slide_countdown",
            "dashboard_big_spectrum",
        ):
            options.setdefault(key, "off")
        return dashboard_mod.DashboardSettings.from_options(options)

    def test_dashboard_settings_defaults_identical(self):
        # No settings, empty options, and explicit defaults
        # all build the same config (confirmed limits).
        devices = self._full_devices()
        explicit = self._settings(
            dashboard_graph_hours=24,
            dashboard_cards=list(const.DASHBOARD_CARD_KEYS),
            dashboard_card_order="status",
            dashboard_header="on",
            dashboard_range_lines="all",
            dashboard_alert_banner="on",
            dashboard_gauges="off",
            dashboard_slide_countdown="off",
            dashboard_long_term_stats="off",
            dashboard_tank_compare="off",
            dashboard_big_spectrum="off",
        )
        for form in ("seneye", "compact", "grouped"):
            plain = dashboard_mod.build_dashboard_config(
                form, "entry-1", devices
            )
            self.assertEqual(
                plain,
                dashboard_mod.build_dashboard_config(
                    form, "entry-1", devices,
                    dashboard_mod.DashboardSettings.from_options({}),
                ),
                form,
            )
            self.assertEqual(
                plain,
                dashboard_mod.build_dashboard_config(
                    form, "entry-1", devices, explicit
                ),
                form,
            )
        # Corrupt stored options fall back to the defaults.
        corrupt = dashboard_mod.DashboardSettings.from_options(dict(
            dashboard_graph_hours="soon",
            dashboard_cards="everything",
            dashboard_card_order="sideways",
            dashboard_header="maybe",
            dashboard_range_lines="some",
            dashboard_alert_banner="loud",
            dashboard_gauges="yes",
            dashboard_slide_countdown=1,
            dashboard_long_term_stats=None,
            dashboard_tank_compare="both",
            dashboard_big_spectrum="huge",
        ))
        self.assertEqual(corrupt, dashboard_mod.DashboardSettings())
        # Turning the banner off removes exactly the
        # conditional cards, nothing else.
        for form in ("seneye", "compact", "grouped"):
            default = dashboard_mod.build_dashboard_config(
                form, "entry-1", devices
            )
            conditionals = [
                card
                for view in default["views"]
                for card in view_cards(view)
                if card["type"] == "conditional"
            ]
            self.assertEqual(len(conditionals), 2, form)
            no_banner = dashboard_mod.build_dashboard_config(
                form, "entry-1", devices,
                self._settings(dashboard_alert_banner="off"),
            )
            self.assertNotIn("conditional", str(no_banner), form)

    def test_dashboard_graph_hours(self):
        devices = self._full_devices()
        for hours in (12, 48, 72):
            config = dashboard_mod.build_dashboard_config(
                "seneye", "entry-1", devices,
                self._settings(dashboard_graph_hours=str(hours)),
            )
            graphs = [
                card
                for view in config["views"]
                for card in view_cards(view)
                for card in (
                    card["cards"]
                    if card["type"] == "vertical-stack"
                    else [card]
                )
                if card["type"] == "history-graph"
            ]
            self.assertTrue(graphs)
            self.assertTrue(
                all(g["hours_to_show"] == hours for g in graphs)
            )
        # Grouped statistics graphs keep 7 days whatever hours says.
        grouped = dashboard_mod.build_dashboard_config(
            "grouped", "entry-1", devices,
            self._settings(dashboard_graph_hours=72),
        )
        stats = [
            card
            for view in grouped["views"]
            for card in view_cards(view)
            if card["type"] == "statistics-graph"
        ]
        self.assertTrue(all(c["days_to_show"] == 7 for c in stats))

    def test_dashboard_cards_show_hide(self):
        devices = self._full_devices()
        shown = [
            key for key in const.DASHBOARD_CARD_KEYS
            if key not in ("status", "spectrum", "par", "kelvin")
        ]
        for form in ("seneye", "compact", "grouped"):
            config = dashboard_mod.build_dashboard_config(
                form, "entry-1", devices,
                self._settings(dashboard_cards=shown),
            )
            text = str(config)
            self.assertNotIn("status", text.replace(
                "seneye_managed", ""), form)
            self.assertNotIn("_par", text, form)
            self.assertNotIn("_kelvin", text, form)
            self.assertNotIn("spectrum_curve", text, form)
            self.assertIn("_temperature", text, form)
        # Empty tick list honoured: no ticked cards, views still
        # per tank. The banner is its own pick and still shows;
        # banner off too means truly empty views.
        config = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1", devices,
            self._settings(dashboard_cards=[]),
        )
        self.assertEqual(
            [len(view_cards(v)) for v in config["views"]], [1, 1]
        )
        self.assertTrue(all(
            view_cards(v)[0]["type"] == "conditional"
            for v in config["views"]
        ))
        config = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1", devices,
            self._settings(
                dashboard_cards=[], dashboard_alert_banner="off"
            ),
        )
        self.assertEqual(
            [len(view_cards(v)) for v in config["views"]], [0, 0]
        )
        self.assertEqual(const.validate_dashboard_cards([]), ())
        self.assertEqual(
            const.validate_dashboard_cards(["ph", "bogus", "status"]),
            ("status", "ph"),
        )

    def test_dashboard_card_order(self):
        devices = self._full_devices()
        water = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1", devices,
            self._settings(dashboard_card_order="water"),
        )
        # Banner always on top; the ordered blocks follow it.
        self.assertEqual(
            view_cards(water["views"][0])[0]["type"], "conditional"
        )
        first = view_cards(water["views"][0])[1]
        self.assertIn(
            "reef_temperature", str(first)
        )
        light = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1", devices,
            self._settings(dashboard_card_order="light"),
        )
        self.assertEqual(
            view_cards(light["views"][0])[0]["type"], "conditional"
        )
        self.assertEqual(
            view_cards(light["views"][0])[1]["type"], "picture-entity"
        )
        grouped = dashboard_mod.build_dashboard_config(
            "grouped", "entry-1", devices,
            self._settings(dashboard_card_order="light"),
        )
        self.assertEqual(grouped["views"][0]["title"], "Reef 6 Foot light")
        compact = dashboard_mod.build_dashboard_config(
            "compact", "entry-1", devices,
            self._settings(dashboard_card_order="light"),
        )
        self.assertEqual(
            view_cards(compact["views"][0])[0]["type"], "conditional"
        )
        grid = view_cards(compact["views"][0])[1]
        self.assertEqual(grid["title"], "Light")
        self.assertTrue(
            all("lux" in c["entity"] or "par" in c["entity"]
                or "kelvin" in c["entity"] or "light" in c["entity"]
                for c in grid["cards"])
        )

    def test_dashboard_header_off(self):
        devices = self._full_devices()
        for form in ("seneye", "grouped", "compact"):
            config = dashboard_mod.build_dashboard_config(
                form, "entry-1", devices,
                self._settings(dashboard_header="off"),
            )
            graphs = [
                card
                for view in config["views"]
                for card in view_cards(view)
                if card["type"] == "history-graph"
            ]
            self.assertTrue(graphs, form)
            self.assertTrue(all("title" in g for g in graphs), form)
            stacks = [
                card
                for view in config["views"]
                for card in view_cards(view)
                if card["type"] == "vertical-stack"
            ]
            self.assertEqual(stacks, [], form)

    def test_dashboard_range_lines_overlay(self):
        devices = self._full_devices()
        none = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1", devices,
            self._settings(dashboard_range_lines="none"),
        )
        # Overlay lines gone from graphs. The banner still
        # references the line entities as thresholds: hiding
        # graph lines never hides the warning.
        self.assertNotIn("Your limit min", str(none))
        graphs = [
            card
            for view in none["views"]
            for card in view_cards(view)
            for card in (
                card["cards"]
                if card["type"] == "vertical-stack"
                else [card]
            )
            if card["type"] == "history-graph"
            and card.get("title") != "RAW Spectrum RGB"
        ]
        self.assertTrue(all(
            len(g["entities"]) == 1 for g in graphs
        ))
        self.assertIn("reef_temperature_safe_min", str(none))
        for pick in ("all", "water"):
            config = dashboard_mod.build_dashboard_config(
                "seneye", "entry-1", devices,
                self._settings(dashboard_range_lines=pick),
            )
            self.assertIn("reef_temperature_safe_min", str(config))

    def test_options_flow_saves_dashboard_settings(self):
        # Card order / header / graph hours have no pick
        # since v0.5.20: values stored by older versions
        # survive saving either section (honoured silently),
        # and a fresh entry stores none of them (defaults:
        # status first, header on, 24h).
        entry = FakeEntry(options={
            "dashboard_card_order": "water",
            "dashboard_header": "off",
            "dashboard_graph_hours": 48,
        })
        flow = config_flow.SeneyeConfigFlow.async_get_options_flow(entry)
        created = asyncio.run(flow.async_step_dashboard({
            "dashboard_cards": ["status", "temperature"],
        }))
        data = created["data"]
        created = asyncio.run(flow.async_step_graphs({
            "dashboard_range_lines": "none",
        }))
        data = {**data, **created["data"]}
        self.assertEqual(data["dashboard_graph_hours"], 48)
        self.assertEqual(
            data["dashboard_cards"], ["status", "temperature"]
        )
        self.assertEqual(data["dashboard_card_order"], "water")
        self.assertEqual(data["dashboard_header"], "off")
        self.assertEqual(data["dashboard_range_lines"], "none")
        entry = FakeEntry(options={})
        flow = config_flow.SeneyeConfigFlow.async_get_options_flow(entry)
        created = asyncio.run(flow.async_step_dashboard({}))
        data = created["data"]
        created = asyncio.run(flow.async_step_graphs({}))
        data = {**data, **created["data"]}
        for key in ("dashboard_graph_hours", "dashboard_card_order",
                    "dashboard_header"):
            self.assertNotIn(key, data)
        self.assertEqual(
            data["dashboard_cards"], list(const.DASHBOARD_CARD_KEYS)
        )
        self.assertEqual(data["dashboard_range_lines"], "all")

    def _cards(self, config, view=0):
        return view_cards(config["views"][view])

    def test_dashboard_alert_banner(self):
        devices = self._full_devices()
        for form in ("seneye", "compact", "grouped"):
            config = dashboard_mod.build_dashboard_config(
                form, "entry-1", devices
            )
            banner = self._cards(config)[0]
            self.assertEqual(banner["type"], "conditional", form)
            conditions = banner["conditions"][0]["conditions"]
            self.assertEqual(banner["conditions"][0]["condition"], "or")
            # Live thresholds: reading vs its user-limit entity.
            self.assertIn(
                {
                    "condition": "numeric_state",
                    "entity_id": "sensor.reef_temperature",
                    "below": "sensor.reef_temperature_safe_min",
                },
                conditions,
            )
            self.assertIn(
                {
                    "condition": "numeric_state",
                    "entity_id": "sensor.reef_nh3",
                    "above": "sensor.reef_nh3_safe_max",
                },
                conditions,
            )
            # Temp/pH min+max, NH3/NH4 max, O2 min. Warning
            # lines and light limits never banner.
            self.assertEqual(len(conditions), 7, form)
            self.assertIn(
                {
                    "condition": "numeric_state",
                    "entity_id": "sensor.reef_nh4",
                    "above": "sensor.reef_nh4_safe_max",
                },
                conditions,
            )
            self.assertFalse(any(
                "warning" in str(c) or "_par_" in str(c)
                or "_lux_" in str(c) or "_kelvin_" in str(c)
                for c in conditions
            ), form)
            content = banner["card"]["content"]
            self.assertIn("outside your user limits", content)
            self.assertIn("Temperature low", content)
            self.assertIn("Oxygen (O2) low", content)
        # Off: no conditional anywhere.
        config = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1", devices,
            self._settings(dashboard_alert_banner="off"),
        )
        self.assertNotIn("conditional", str(config))
        # No line entities (Graph ranges Off): no banner, rest
        # of the dashboard intact.
        plain = [{
            "name": "Reef",
            "entities": {
                key: f"sensor.reef_{key}"
                for key in dashboard_mod.READING_TITLES
            },
        }]
        config = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1", plain
        )
        self.assertNotIn("conditional", str(config))
        # 9 readings + spectrum note card.
        self.assertEqual(len(self._cards(config)), 10)

    def test_dashboard_gauges_and_countdown(self):
        devices = self._full_devices()
        config = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1", devices,
            self._settings(
                dashboard_gauges="on",
                dashboard_slide_countdown="on",
            ),
        )
        gauges = [
            c for c in self._cards(config) if c["type"] == "gauge"
        ]
        self.assertEqual(
            [g["name"] for g in gauges],
            ["Temperature (your limits)", "pH (your limits)",
             "Ammonia (NH3) (your limits)",
             "Oxygen (O2) (your limits)",
             "Slide countdown (assumed 30-day life)"],
        )
        temp = gauges[0]
        # Supplied confirmed values: red/green/red at 24/27,
        # no invented yellow warn segment.
        self.assertEqual(
            [(seg["from"], seg["color"]) for seg in temp["segments"]
             if seg["color"] == dashboard_mod._GAUGE_GREEN],
            [(24.0, dashboard_mod._GAUGE_GREEN)],
        )
        self.assertEqual(temp["segments"][2]["from"], 27.0)
        self.assertEqual(
            {seg["color"] for seg in temp["segments"]},
            {dashboard_mod._GAUGE_RED, dashboard_mod._GAUGE_GREEN},
        )
        countdown = gauges[-1]
        self.assertEqual(countdown["entity"], "sensor.reef_slide_days_left")
        self.assertEqual(
            [seg["from"] for seg in countdown["segments"]], [0, 1, 8]
        )
        self.assertEqual(
            countdown["segments"][0]["color"],
            dashboard_mod._GAUGE_RED,
        )
        # Tweaked range values move the segments.
        devices[0]["range_values"] = {
            "temperature_safe_min": 25.0,
            "temperature_safe_max": 26.0,
            "ph_safe_min": 7.8,
            "ph_safe_max": 8.5,
            "nh3_warning": 0.01,
            "nh3_safe_max": 0.02,
            "o2_safe_min": 6.5,
        }
        config = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1", devices,
            self._settings(dashboard_gauges="on"),
        )
        temp = [
            c for c in self._cards(config)
            if c["type"] == "gauge"
            and c["name"] == "Temperature (your limits)"
        ][0]
        self.assertEqual(temp["segments"][1]["from"], 25.0)
        self.assertEqual(temp["segments"][2]["from"], 26.0)
        # Hidden reading: no gauge for it. No line entities
        # (ranges Off): no gauges at all.
        shown = [
            key for key in const.DASHBOARD_CARD_KEYS if key != "ph"
        ]
        config = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1", devices,
            self._settings(
                dashboard_gauges="on", dashboard_cards=shown
            ),
        )
        names = [
            c["name"] for c in self._cards(config)
            if c["type"] == "gauge"
        ]
        self.assertNotIn("pH (your limits)", names)
        plain = [{
            "name": "Reef",
            "entities": {
                key: f"sensor.reef_{key}"
                for key in dashboard_mod.READING_TITLES
            },
        }]
        config = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1", plain,
            self._settings(
                dashboard_gauges="on",
                dashboard_slide_countdown="on",
            ),
        )
        self.assertNotIn("gauge", str(config))

    def test_dashboard_gauges_zero_range_not_degenerate(self):
        # Range numbers tweaked to 0 (or min == max) must not
        # build a gauge with min == max, which HA cannot draw.
        devices = self._full_devices()
        devices[0]["range_values"] = {
            "temperature_safe_min": 25.0,
            "temperature_safe_max": 25.0,
            "ph_safe_min": 8.0,
            "ph_safe_max": 8.0,
            "nh3_warning": 0.0,
            "nh3_safe_max": 0.0,
            "o2_safe_min": 0.0,
        }
        config = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1", devices,
            self._settings(dashboard_gauges="on"),
        )
        gauges = [
            c for c in self._cards(config) if c["type"] == "gauge"
        ]
        self.assertEqual(len(gauges), 4)
        for gauge in gauges:
            self.assertGreater(
                gauge["max"], gauge["min"], gauge["name"]
            )
        by_name = {g["name"]: g for g in gauges}
        self.assertGreater(
            by_name["Ammonia (NH3) (your limits)"]["max"], 0
        )
        self.assertGreater(
            by_name["Oxygen (O2) (your limits)"]["max"], 0
        )

    def test_dashboard_unconfirmed_limits_do_not_judge(self):
        # Group 6: unconfirmed suggestion = plain note, grey
        # lines, no conditional banner, no limit gauges. The
        # slide countdown (real reported days) still shows.
        devices = self._full_devices()[:1]
        devices[0]["range_confirmed"] = False
        config = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1", devices,
            self._settings(
                dashboard_gauges="on",
                dashboard_slide_countdown="on",
            ),
        )
        text = str(config)
        self.assertNotIn("conditional", text)
        self.assertIn("unconfirmed", text)
        self.assertIn("not judged", text)
        self.assertIn(
            "Unconfirmed limit min (not judging)", text
        )
        gauges = [
            c for c in self._cards(config) if c["type"] == "gauge"
        ]
        self.assertEqual(
            [g["name"] for g in gauges],
            ["Slide countdown (assumed 30-day life)"],
        )
        # Banner pick off removes the note too.
        config = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1", devices,
            self._settings(dashboard_alert_banner="off"),
        )
        self.assertNotIn("not judged", str(config))
        # Confirmed but no values supplied: no Reef fallback
        # gauges are invented.
        devices[0]["range_confirmed"] = True
        del devices[0]["range_values"]
        config = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1", devices,
            self._settings(dashboard_gauges="on"),
        )
        self.assertNotIn("gauge", str(config))
        # Slide axis widens past the assumed 30 when Seneye
        # reports more days; one colour scheme: red 0,
        # yellow 1-7, green 8+.
        devices[0]["slide_days_left"] = 45
        config = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1", devices,
            self._settings(dashboard_slide_countdown="on"),
        )
        countdown = [
            c for c in self._cards(config) if c["type"] == "gauge"
        ][0]
        self.assertEqual(countdown["max"], 45)
        self.assertEqual(
            [(seg["from"], seg["color"])
             for seg in countdown["segments"]],
            [(0, dashboard_mod._GAUGE_RED),
             (1, dashboard_mod._GAUGE_YELLOW),
             (8, dashboard_mod._GAUGE_GREEN)],
        )

    def test_dashboard_long_term_stats(self):
        devices = self._full_devices()
        config = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1", devices,
            self._settings(dashboard_long_term_stats="on"),
        )
        stats = [
            c for c in self._cards(config)
            if c["type"] == "statistics-graph"
        ]
        self.assertEqual(len(stats), 9)
        self.assertTrue(all(c["days_to_show"] == 30 for c in stats))
        self.assertTrue(all(c["period"] == "day" for c in stats))
        self.assertTrue(all(
            c["stat_types"] == ["mean", "min", "max"] for c in stats
        ))
        # Under the readings: stats come after the last graph.
        types = [c["type"] for c in self._cards(config)]
        self.assertEqual(types[-9:], ["statistics-graph"] * 9)
        # Grouped: 30-day replaces 7-day, no duplicates.
        grouped = dashboard_mod.build_dashboard_config(
            "grouped", "entry-1", devices,
            self._settings(dashboard_long_term_stats="on"),
        )
        stats = [
            c
            for view in grouped["views"][:2]
            for c in view_cards(view)
            if c["type"] == "statistics-graph"
        ]
        self.assertTrue(stats)
        self.assertTrue(all(c["days_to_show"] == 30 for c in stats))
        # Default off: no 30-day cards in seneye form.
        config = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1", devices
        )
        self.assertNotIn("30 days", str(config))

    def test_dashboard_tank_compare(self):
        devices = self._full_devices()
        config = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1", devices,
            self._settings(dashboard_tank_compare="on"),
        )
        self.assertEqual(
            [v["title"] for v in config["views"]],
            ["Reef 6 Foot", "Home", "Compare"],
        )
        compare = config["views"][-1]
        self.assertEqual(
            [c["title"] for c in view_cards(compare)],
            ["Temperature compare", "pH compare"],
        )
        self.assertEqual(
            [e["name"] for e in view_cards(compare)[0]["entities"]],
            ["Reef 6 Foot", "Home"],
        )
        # Single tank: no-op. Default off: no compare view.
        single = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1", devices[:1],
            self._settings(dashboard_tank_compare="on"),
        )
        self.assertEqual(len(single["views"]), 1)
        config = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1", devices
        )
        self.assertNotIn("Compare", str(config["views"][-1]["title"]))

    def test_dashboard_big_spectrum(self):
        devices = self._full_devices()
        for form in ("seneye", "compact", "grouped"):
            config = dashboard_mod.build_dashboard_config(
                form, "entry-1", devices,
                self._settings(dashboard_big_spectrum="on"),
            )
            text = str(config)
            self.assertIn("spectrum_curve", text, form)
            self.assertIn("light_red", text, form)
            stacks = [
                c
                for view in config["views"]
                for c in view_cards(view)
                if c["type"] == "vertical-stack"
                and any(
                    sub["type"] == "horizontal-stack"
                    for sub in c["cards"]
                )
            ]
            self.assertTrue(stacks, form)
            tiles = stacks[0]["cards"][1]["cards"]
            self.assertEqual(
                [t["name"] for t in tiles], ["Blue", "Green", "Red"]
            )
        # Compact with big spectrum off: no spectrum cards.
        config = dashboard_mod.build_dashboard_config(
            "compact", "entry-1", devices,
            self._settings(dashboard_big_spectrum="off"),
        )
        self.assertNotIn("spectrum_curve", str(config))
        # No spectrum entities: big pick adds no fake curve,
        # only the honest note card with the reason.
        plain = [{
            "name": "Reef",
            "entities": {
                key: f"sensor.reef_{key}"
                for key in dashboard_mod.READING_TITLES
            },
        }]
        config = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1", plain,
            self._settings(dashboard_big_spectrum="on"),
        )
        self.assertEqual(len(self._cards(config)), 10)
        self.assertIn(
            "No spectrum data yet", str(self._cards(config))
        )

    def test_dashboard_card_form_spectrum_graphs(self):
        # Group 8A: spectrum once by default. Card forms draw
        # bars in-card; no duplicate picture or RGB history
        # below. Big spectrum opts into the extra picture +
        # RGB history presentation, one spectrum only (PAR
        # preferred; the Lux copy is not drawn again) — but
        # only with the graph style off: the panel/single
        # graph cards replace that extra on shipped-card
        # forms (v0.5.26), even with the toggle on.
        devices = self._full_devices()[:1]
        entities = devices[0]["entities"]
        for key in dashboard_mod.LUX_SPECTRUM_KEYS:
            entities[key] = f"sensor.reef_{key}"
        entities["lux_spectrum_curve"] = "image.reef_lux_spectrum_curve"
        entities["spectrum_curve"] = "image.reef_spectrum_curve"
        for form in ("card", "card_set"):
            config = dashboard_mod.build_dashboard_config(
                form, "entry-1", devices,
                self._settings(dashboard_form=form),
            )
            cards = view_cards(config["views"][0])
            self.assertEqual(
                [c for c in cards
                 if c["type"] == "picture-entity"], [], form)
            titles = [
                c.get("title") for c in cards
                if c["type"] == "history-graph"
            ]
            self.assertNotIn("RAW Spectrum RGB", titles)
            self.assertNotIn("RAW Spectrum (Lux) RGB", titles)
            # In-card bars carry both widgets' entities.
            custom = [c for c in cards
                      if c["type"].startswith("custom:")]
            self.assertTrue(any(
                "light_red" in c["entities"]
                and "lux_light_red" in c["entities"]
                for c in custom), form)
            # Big spectrum on beside the default panel: the
            # panel replaces the extra, so no picture card
            # and no RGB history title beside it.
            config = dashboard_mod.build_dashboard_config(
                form, "entry-1", devices,
                self._settings(
                    dashboard_form=form,
                    dashboard_big_spectrum="on"),
            )
            cards = view_cards(config["views"][0])
            self.assertEqual(
                [c for c in cards
                 if c["type"] == "picture-entity"], [], form)
            self.assertNotIn(
                "image.reef_spectrum_curve", str(cards), form)
            self.assertNotIn("RAW Spectrum RGB", str(cards), form)
            # Graph style off brings the extra back: extra
            # presentation once, for the primary spectrum
            # only — no duplicate Lux graph.
            config = dashboard_mod.build_dashboard_config(
                form, "entry-1", devices,
                self._settings(
                    dashboard_form=form,
                    dashboard_graph_style="off",
                    dashboard_big_spectrum="on"),
            )
            cards = view_cards(config["views"][0])
            text = str(cards)
            self.assertEqual(
                text.count("image.reef_spectrum_curve"), 1)
            self.assertEqual(
                text.count("image.reef_lux_spectrum_curve"), 0)
            titles = [
                c.get("title") for c in cards
                if c["type"] == "history-graph"
            ]
            self.assertEqual(titles.count("RAW Spectrum RGB"), 1)
            self.assertEqual(titles.count("RAW Spectrum (Lux) RGB"), 0)
            # Sensors/entities unchanged: the Lux set is
            # still there for hand-made dashboards.
            self.assertIn("lux_spectrum_curve", entities)
            for key in dashboard_mod.LUX_SPECTRUM_KEYS:
                self.assertIn(key, entities)
        # Spectrum unticked: no in-card bars, no extra, even
        # with Big spectrum on.
        shown = [
            key for key in const.DASHBOARD_CARD_KEYS
            if key != "spectrum"
        ]
        config = dashboard_mod.build_dashboard_config(
            "card", "entry-1", devices,
            self._settings(
                dashboard_form="card", dashboard_cards=shown,
                dashboard_big_spectrum="on"),
        )
        text = str(config)
        self.assertNotIn("spectrum_curve", text)
        self.assertNotIn("light_red", text)
        self.assertNotIn("RAW Spectrum RGB", text)

    def test_options_flow_saves_dashboard_toggles(self):
        entry = FakeEntry(options={})
        flow = config_flow.SeneyeConfigFlow.async_get_options_flow(entry)
        created = asyncio.run(flow.async_step_dashboard({
            "dashboard_alert_banner": False,
            "dashboard_gauges": True,
            "dashboard_slide_countdown": True,
            "dashboard_long_term_stats": True,
            "dashboard_tank_compare": True,
            "dashboard_big_spectrum": True,
        }))
        data = created["data"]
        self.assertEqual(data["dashboard_alert_banner"], "off")
        for key in (
            "dashboard_gauges",
            "dashboard_slide_countdown",
            "dashboard_long_term_stats",
            "dashboard_tank_compare",
            "dashboard_big_spectrum",
        ):
            self.assertEqual(data[key], "on", key)
        created = asyncio.run(flow.async_step_dashboard({}))
        data = created["data"]
        self.assertEqual(data["dashboard_alert_banner"], "on")
        # Extra presentations all opt-in since v0.5.20.
        for key in (
            "dashboard_gauges",
            "dashboard_slide_countdown",
            "dashboard_big_spectrum",
            "dashboard_long_term_stats",
            "dashboard_tank_compare",
        ):
            self.assertEqual(data[key], "off", key)
        self.assertEqual(
            const.validate_dashboard_toggle(
                "dashboard_alert_banner", "junk"
            ),
            "on",
        )
        self.assertEqual(
            const.validate_dashboard_toggle("dashboard_gauges", "junk"),
            "off",
        )
        self.assertEqual(
            const.validate_dashboard_toggle(
                "dashboard_tank_compare", "junk"
            ),
            "off",
        )

    def test_sync_gauges_use_tweaked_range_values(self):
        # Graph style off: on the default card form the
        # panel replaces the gauge extra (v0.5.26), so the
        # gauges themselves are exercised graph-off.
        dashboards = {}
        collection = _FakeCollection(dashboards)
        hass = self._hass_with_lovelace(dashboards, collection)
        entry = FakeEntry(options={
            "dashboard_gauges": "on",
            "dashboard_graph_style": "off",
            "graph_ranges": "reef",
            "graph_ranges_confirmed": True,
        })
        coordinator = self._coordinator()
        coordinator.range_values = {("1", "temperature_safe_min"): 25.5}
        self.assertTrue(asyncio.run(dashboard_mod.async_sync_dashboard(
            hass, entry, coordinator
        )))
        saved = dashboards["seneye-entry-1"].config
        gauges = [
            c for c in view_cards(saved["views"][0])
            if c["type"] == "gauge"
            and "Slide countdown" not in str(c.get("name"))
        ]
        self.assertEqual(len(gauges), 4)
        temp = gauges[0]
        self.assertEqual(temp["segments"][1]["from"], 25.5)
        # A range tweak changes the sync signature, so the
        # dashboard rebuilds and gauge colours follow.
        before = dashboard_mod._device_signature(coordinator)
        coordinator.range_values[("1", "temperature_safe_min")] = 26.0
        self.assertNotEqual(
            before, dashboard_mod._device_signature(coordinator)
        )

    def test_sync_creates_then_updates_managed(self):
        dashboards = {}
        collection = _FakeCollection(dashboards)
        hass = self._hass_with_lovelace(dashboards, collection)
        entry = FakeEntry(options={"dashboard_form": "compact"})
        self.assertTrue(asyncio.run(dashboard_mod.async_sync_dashboard(
            hass, entry, self._coordinator()
        )))
        self.assertEqual(collection.created[0]["url_path"], "seneye-entry-1")
        self.assertTrue(collection.created[0]["show_in_sidebar"])
        saved = dashboards["seneye-entry-1"].config
        self.assertEqual(saved["seneye_managed"]["form"], "compact")
        entity_ids = str(saved)
        self.assertIn("sensor.reef_6_foot_temperature", entity_ids)
        self.assertIn("binary_sensor.reef_6_foot_slide_expired", entity_ids)
        # Unconfirmed suggestion lines still resolve from the
        # registry and are referenced (grey, not judging).
        self.assertIn(
            "sensor.reef_6_foot_temperature_safe_min", entity_ids
        )

        # Ranges off: rebuilt dashboard references no line
        # entities, even though they exist in the registry.
        entry.options = {
            "dashboard_form": "compact", "graph_ranges": "off"
        }
        self.assertTrue(asyncio.run(dashboard_mod.async_sync_dashboard(
            hass, entry, self._coordinator()
        )))
        self.assertNotIn(
            "safe_min", str(dashboards["seneye-entry-1"].config)
        )

        # Form change rebuilds the managed dashboard in place.
        entry.options = {"dashboard_form": "grouped"}
        self.assertTrue(asyncio.run(dashboard_mod.async_sync_dashboard(
            hass, entry, self._coordinator()
        )))
        saved = dashboards["seneye-entry-1"].config
        self.assertEqual(saved["seneye_managed"]["form"], "grouped")
        self.assertEqual(len(collection.created), 1)

        # User edits it: never overwritten, never deleted by "none".
        dashboards["seneye-entry-1"].config["title"] = "Mine"
        entry.options = {"dashboard_form": "seneye"}
        self.assertTrue(asyncio.run(dashboard_mod.async_sync_dashboard(
            hass, entry, self._coordinator()
        )))
        self.assertEqual(
            dashboards["seneye-entry-1"].config["title"], "Mine"
        )
        entry.options = {"dashboard_form": "none"}
        self.assertTrue(asyncio.run(dashboard_mod.async_sync_dashboard(
            hass, entry, self._coordinator()
        )))
        self.assertEqual(collection.deleted, [])
        self.assertIn("seneye-entry-1", dashboards)

    def test_sync_retries_until_spectrum_entities_registered(self):
        # Spectrum data landed but its entities are not in the
        # registry yet (fake returns None for them): sync must
        # report retry, not save a dashboard without the
        # spectrum cards.
        dashboards = {}
        collection = _FakeCollection(dashboards)
        hass = self._hass_with_lovelace(dashboards, collection)
        entry = FakeEntry(options={"dashboard_form": "seneye"})
        coordinator = self._coordinator()
        coordinator.spectrum = {
            "1": web_mod.SpectrumReading(
                red=50, green=85, blue=100, source="par",
                measured_at=datetime.now(timezone.utc),
            )
        }
        self.assertFalse(asyncio.run(
            dashboard_mod.async_sync_dashboard(
                hass, entry, coordinator
            )
        ))
        self.assertEqual(collection.created, [])
        # No spectrum data yet: dashboard syncs without waiting
        # on the website.
        coordinator.spectrum = {}
        self.assertTrue(asyncio.run(
            dashboard_mod.async_sync_dashboard(
                hass, entry, coordinator
            )
        ))

    def test_none_deletes_untouched_managed(self):
        dashboards = {}
        collection = _FakeCollection(dashboards)
        hass = self._hass_with_lovelace(dashboards, collection)
        entry = FakeEntry(options={"dashboard_form": "seneye"})
        self.assertTrue(asyncio.run(dashboard_mod.async_sync_dashboard(
            hass, entry, self._coordinator()
        )))
        entry.options = {"dashboard_form": "none"}
        self.assertTrue(asyncio.run(dashboard_mod.async_sync_dashboard(
            hass, entry, self._coordinator()
        )))
        self.assertEqual(collection.deleted, ["dash-1"])
        self.assertNotIn("seneye-entry-1", dashboards)
        # None again with nothing there is a quiet success.
        self.assertTrue(asyncio.run(dashboard_mod.async_sync_dashboard(
            hass, entry, self._coordinator()
        )))

    def test_missing_config_repaired_and_none_deletes_it(self):
        # Re-audit B13: an empty dashboard (ConfigNotFound)
        # at the first-8 url_path proves nothing — it may be
        # the user's own. Unproven: never overwritten or
        # deleted, conflict surfaced (sync safely left alone).
        for form in ("compact", "none"):
            dashboards = {
                "seneye-entry-1": _FakeDashboard(
                    missing_config=True
                )
            }
            collection = _FakeCollection(dashboards)
            collection.items = [
                {"id": "dash-1", "url_path": "seneye-entry-1"}
            ]
            hass = self._hass_with_lovelace(dashboards, collection)
            entry = FakeEntry(options={"dashboard_form": form})
            self.assertTrue(asyncio.run(
                dashboard_mod.async_sync_dashboard(
                    hass, entry, self._coordinator()
                )
            ))
            self.assertTrue(
                dashboards["seneye-entry-1"].missing_config
            )
            self.assertEqual(
                dashboards["seneye-entry-1"].saves, []
            )
            self.assertEqual(collection.deleted, [])
            self.assertIn("seneye-entry-1", dashboards)

        # Proven ours (creation-ownership record ties this
        # exact item id to the full entry id — interrupted
        # first save): sync repairs it instead of stuck.
        dashboards = {
            "seneye-entry-1": _FakeDashboard(missing_config=True)
        }
        collection = _FakeCollection(dashboards)
        collection.items = [
            {"id": "dash-1", "url_path": "seneye-entry-1"}
        ]
        hass = self._hass_with_lovelace(dashboards, collection)
        entry = FakeEntry(options={"dashboard_form": "compact"})
        asyncio.run(dashboard_mod._async_record_ownership(
            hass, entry, "seneye-entry-1", "dash-1"
        ))
        self.assertTrue(asyncio.run(dashboard_mod.async_sync_dashboard(
            hass, entry, self._coordinator()
        )))
        saved = dashboards["seneye-entry-1"].config
        self.assertEqual(saved["seneye_managed"]["form"], "compact")
        self.assertEqual(collection.created, [])

        # Proven empty dashboard with form "none": deleted.
        dashboards = {
            "seneye-entry-1": _FakeDashboard(missing_config=True)
        }
        collection = _FakeCollection(dashboards)
        collection.items = [
            {"id": "dash-1", "url_path": "seneye-entry-1"}
        ]
        hass = self._hass_with_lovelace(dashboards, collection)
        entry = FakeEntry(options={"dashboard_form": "none"})
        asyncio.run(dashboard_mod._async_record_ownership(
            hass, entry, "seneye-entry-1", "dash-1"
        ))
        self.assertTrue(asyncio.run(dashboard_mod.async_sync_dashboard(
            hass, entry, self._coordinator()
        )))
        self.assertEqual(collection.deleted, ["dash-1"])
        self.assertNotIn("seneye-entry-1", dashboards)

        # Ownership for a different item id (user deleted
        # ours and made their own empty dashboard at the
        # same path) or a different entry: unproven again.
        for record_entry, record_item in (
            ("entry-1", "dash-other"),
            ("entry-99999999", "dash-1"),
        ):
            dashboards = {
                "seneye-entry-1": _FakeDashboard(
                    missing_config=True
                )
            }
            collection = _FakeCollection(dashboards)
            collection.items = [
                {"id": "dash-1", "url_path": "seneye-entry-1"}
            ]
            hass = self._hass_with_lovelace(dashboards, collection)
            entry = FakeEntry(
                options={"dashboard_form": "compact"}
            )
            asyncio.run(dashboard_mod._async_record_ownership(
                hass,
                FakeEntry(entry_id=record_entry),
                "seneye-entry-1",
                record_item,
            ))
            self.assertTrue(asyncio.run(
                dashboard_mod.async_sync_dashboard(
                    hass, entry, self._coordinator()
                )
            ))
            self.assertEqual(
                dashboards["seneye-entry-1"].saves, []
            )
            self.assertEqual(collection.deleted, [])

    def test_dashboard_creation_records_ownership(self):
        # Creation records ownership before the config save,
        # so losing the config afterwards still proves the
        # empty dashboard is ours and it repairs in place.
        dashboards = {}
        collection = _FakeCollection(dashboards)
        hass = self._hass_with_lovelace(dashboards, collection)
        entry = FakeEntry(options={"dashboard_form": "compact"})
        self.assertTrue(asyncio.run(dashboard_mod.async_sync_dashboard(
            hass, entry, self._coordinator()
        )))
        records = asyncio.run(
            dashboard_mod._async_load_ownership(hass)
        )
        self.assertEqual(
            records["seneye-entry-1"],
            {"entry_id": "entry-1", "item_id": "dash-1"},
        )
        dashboards["seneye-entry-1"].config = None
        dashboards["seneye-entry-1"].missing_config = True
        self.assertTrue(asyncio.run(dashboard_mod.async_sync_dashboard(
            hass, entry, self._coordinator()
        )))
        self.assertEqual(
            dashboards["seneye-entry-1"]
            .config["seneye_managed"]["form"],
            "compact",
        )
        self.assertEqual(len(collection.created), 1)
        # Collection unavailable while no dashboard object
        # is visible: retry, and the ownership record that
        # proves the item is ours is not cleared on a guess.
        dashboards.pop("seneye-entry-1")
        hass.data.pop("websocket_api", None)
        entry.options = {"dashboard_form": "none"}
        self.assertFalse(asyncio.run(dashboard_mod.async_sync_dashboard(
            hass, entry, self._coordinator()
        )))
        records = asyncio.run(
            dashboard_mod._async_load_ownership(hass)
        )
        self.assertIn("seneye-entry-1", records)
        self.assertEqual(collection.deleted, [])

    def test_dashboard_failure_never_breaks_setup(self):
        dashboards = {}
        collection = _FakeCollection(dashboards, fail=True)
        hass = self._hass_with_lovelace(dashboards, collection)
        entry = FakeEntry(options={"dashboard_form": "seneye"})
        # Sync itself reports failure instead of raising.
        self.assertFalse(asyncio.run(dashboard_mod.async_sync_dashboard(
            hass, entry, self._coordinator()
        )))
        # No Lovelace at all: also a quiet no.
        self.assertFalse(asyncio.run(dashboard_mod.async_sync_dashboard(
            FakeHass(), entry, self._coordinator()
        )))
        # Scheduling with no task runner must not raise either.
        dashboard_mod.async_schedule_dashboard_sync(
            hass, entry, self._coordinator()
        )


    # ---- Group 8A: dashboard toggles + frontend (simulated) ----

    def _8a_devices(self, count=1):
        devices = copy.deepcopy(self._full_devices()[:count])
        for device in devices:
            slug = "reef" if device["name"].startswith("Reef") else "home"
            for key in dashboard_mod.LUX_SPECTRUM_KEYS:
                device["entities"][key] = f"sensor.{slug}_{key}"
            device["entities"]["lux_spectrum_curve"] = (
                f"image.{slug}_lux_spectrum_curve"
            )
            device["entities"]["maintenance_switch"] = (
                f"switch.{slug}_maintenance"
            )
            device["entities"]["activate_slide"] = (
                f"text.{slug}_activate_slide"
            )
        return devices

    @staticmethod
    def _all_cards(config):
        cards = []

        def walk(card):
            cards.append(card)
            for nested in card.get("cards") or []:
                walk(nested)

        for view in config["views"]:
            for card in view_cards(view):
                walk(card)
        return cards

    def test_8a_warning_independent_of_cards_tick_and_once(self):
        devices = self._8a_devices()
        shown = [
            key for key in const.DASHBOARD_CARD_KEYS
            if key != "temperature"
        ]
        for form in ("card", "card_set"):
            config = dashboard_mod.build_dashboard_config(
                form, "entry-1", devices,
                self._settings(
                    dashboard_form=form, dashboard_cards=shown),
            )
            cards = self._all_cards(config)
            custom = [
                c for c in cards if c["type"].startswith("custom:")
            ]
            # Unticked temperature still reaches the alert
            # strip's entity map with both limit entities.
            self.assertTrue(any(
                "temperature" in c["entities"]
                and "temperature_safe_min" in c["entities"]
                and "temperature_safe_max" in c["entities"]
                for c in custom), form)
            # ...but its tile is not shown.
            for card in custom:
                self.assertNotIn(
                    "temperature", card.get("readings") or [], form)
            # Alert strip is the one presentation: no banner.
            self.assertEqual(
                [c for c in cards if c["type"] == "conditional"],
                [], form)
        # Compact strip: same warning independence.
        config = dashboard_mod.build_dashboard_config(
            "card", "entry-1", devices,
            self._settings(
                dashboard_form="card",
                dashboard_card_set="compact",
                dashboard_cards=shown),
        )
        compact = [
            c for c in self._all_cards(config)
            if c["type"] == "custom:seneye-compact-card"
        ]
        self.assertEqual(len(compact), 1)
        self.assertIn("temperature", compact[0]["entities"])
        self.assertEqual(
            [c for c in self._all_cards(config)
             if c["type"] == "conditional"], [])
        # Built-in form: exactly one conditional banner, and
        # no temperature graph/tile.
        config = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1", devices,
            self._settings(
                dashboard_form="seneye", dashboard_cards=shown),
        )
        cards = self._all_cards(config)
        banners = [c for c in cards if c["type"] == "conditional"]
        self.assertEqual(len(banners), 1)
        self.assertIn(
            "sensor.reef_temperature", str(banners[0]))
        self.assertNotIn(
            '"title": "Temperature"', str(cards).replace("'", '"'))
        # Card set with no alert-bearing card (light/status/
        # graph only): banner is the one presentation.
        config = dashboard_mod.build_dashboard_config(
            "card_set", "entry-1", devices,
            self._settings(
                dashboard_form="card_set",
                dashboard_cards=["status", "spectrum", "par"]),
        )
        banners = [
            c for c in self._all_cards(config)
            if c["type"] == "conditional"
        ]
        self.assertEqual(len(banners), 1)
        self.assertIn("sensor.reef_temperature", str(banners[0]))
        # Warning off + temperature unticked: no warning
        # entities are handed over at all.
        config = dashboard_mod.build_dashboard_config(
            "card", "entry-1", devices,
            self._settings(
                dashboard_form="card", dashboard_cards=shown,
                dashboard_alert_banner="off"),
        )
        custom = [
            c for c in self._all_cards(config)
            if c["type"].startswith("custom:")
        ][0]
        self.assertNotIn("temperature", custom["entities"])
        self.assertNotIn(
            "temperature_safe_min", custom["entities"])

    def test_8a_master_tick_extras_and_cards_none(self):
        devices = self._8a_devices(count=2)
        extras = {
            "dashboard_gauges": "on",
            "dashboard_slide_countdown": "on",
            "dashboard_long_term_stats": "on",
            "dashboard_tank_compare": "on",
            "dashboard_big_spectrum": "on",
        }
        # Cards none: no shell, gauge, compare, countdown,
        # trend or spectrum -- only the warning banner (and
        # the photo, an explicit separate pick).
        for form in ("card", "card_set", "seneye", "compact",
                     "grouped"):
            config = dashboard_mod.build_dashboard_config(
                form, "entry-1", devices[:1],
                self._settings(
                    dashboard_form=form, dashboard_cards=[],
                    **extras),
            )
            cards = self._all_cards(config)
            self.assertEqual(
                [c["type"] for c in cards], ["conditional"], form)
            self.assertEqual(
                [v["title"] for v in config["views"]
                 if v["title"] == "Compare"], [], form)
        config = dashboard_mod.build_dashboard_config(
            "card", "entry-1", devices[:1],
            self._settings(
                dashboard_form="card", dashboard_cards=[],
                dashboard_photo="https://example.com/tank.jpg",
                **extras),
        )
        self.assertEqual(
            sorted(c["type"] for c in self._all_cards(config)),
            ["conditional", "picture"],
        )
        # Gauges only for ticked readings.
        config = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1", devices[:1],
            self._settings(
                dashboard_form="seneye",
                dashboard_cards=["status", "ph"],
                dashboard_gauges="on"),
        )
        gauges = [
            c for c in self._all_cards(config)
            if c["type"] == "gauge"
        ]
        self.assertEqual(
            [c["entity"] for c in gauges], ["sensor.reef_ph"])
        # Compare only for ticked temperature/pH.
        config = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1", devices,
            self._settings(
                dashboard_form="seneye",
                dashboard_cards=["status", "ph"],
                dashboard_tank_compare="on"),
        )
        compare = [
            v for v in config["views"] if v["title"] == "Compare"
        ]
        self.assertEqual(len(compare), 1)
        self.assertEqual(
            [c["title"] for c in view_cards(compare[0])],
            ["pH compare"])
        config = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1", devices,
            self._settings(
                dashboard_form="seneye",
                dashboard_cards=["status"],
                dashboard_tank_compare="on"),
        )
        self.assertEqual(
            [v for v in config["views"]
             if v["title"] == "Compare"], [])
        # Slide countdown follows the Status tick; trends
        # follow the reading tick.
        config = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1", devices[:1],
            self._settings(
                dashboard_form="seneye",
                dashboard_cards=["ph"],
                dashboard_slide_countdown="on",
                dashboard_long_term_stats="on"),
        )
        cards = self._all_cards(config)
        self.assertNotIn("Slide countdown", str(cards))
        self.assertEqual(
            [c["title"] for c in cards
             if c["type"] == "statistics-graph"],
            ["pH (30 days)"])
        config = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1", devices[:1],
            self._settings(
                dashboard_form="seneye",
                dashboard_cards=["status", "ph"],
                dashboard_slide_countdown="on"),
        )
        self.assertIn(
            "Slide countdown", str(self._all_cards(config)))

    def test_8a_status_buttons_host_compact_photo_accent_lines(self):
        devices = self._8a_devices()
        shown = [
            key for key in const.DASHBOARD_CARD_KEYS
            if key != "status"
        ]
        # Status unticked + buttons on: buttons host only.
        config = dashboard_mod.build_dashboard_config(
            "card_set", "entry-1", devices,
            self._settings(
                dashboard_form="card_set", dashboard_cards=shown,
                dashboard_buttons="on"),
        )
        status = [
            c for c in self._all_cards(config)
            if c["type"] == "custom:seneye-status-card"
        ]
        self.assertEqual(len(status), 1)
        self.assertIs(status[0]["show_status"], False)
        for key in (
            list(dashboard_mod.STATUS_KEYS)
            + list(dashboard_mod.PROBLEM_KEYS)
        ):
            self.assertNotIn(key, status[0]["entities"])
        self.assertIn("maintenance_switch", status[0]["entities"])
        # Buttons off too: no status card at all.
        config = dashboard_mod.build_dashboard_config(
            "card_set", "entry-1", devices,
            self._settings(
                dashboard_form="card_set", dashboard_cards=shown,
                dashboard_buttons="off"),
        )
        self.assertEqual(
            [c for c in self._all_cards(config)
             if c["type"] == "custom:seneye-status-card"], [])
        # Compact strip: no spectrum/slide/problem entities.
        config = dashboard_mod.build_dashboard_config(
            "card", "entry-1", devices,
            self._settings(
                dashboard_form="card",
                dashboard_card_set="compact"),
        )
        compact = [
            c for c in self._all_cards(config)
            if c["type"] == "custom:seneye-compact-card"
        ][0]
        for key in (
            list(dashboard_mod.SPECTRUM_KEYS)
            + list(dashboard_mod.LUX_SPECTRUM_KEYS)
            + list(dashboard_mod.PROBLEM_KEYS)
            + ["slide_days_left", "slide_expires",
               "spectrum_curve", "lux_spectrum_curve"]
        ):
            self.assertNotIn(key, compact["entities"])
        # Compact layout full card: no spectrum in-card or
        # below by default; Big spectrum opts back in only
        # with the graph style off — the default panel
        # replaces that extra (v0.5.26).
        config = dashboard_mod.build_dashboard_config(
            "card", "entry-1", devices,
            self._settings(
                dashboard_form="card",
                dashboard_layout="compact"),
        )
        cards = self._all_cards(config)
        full = [
            c for c in cards if c["type"] == "custom:seneye-card"
        ][0]
        self.assertIs(full["show_spectrum"], False)
        self.assertNotIn("light_red", full["entities"])
        self.assertEqual(
            [c for c in cards if c["type"] == "picture-entity"],
            [])
        self.assertNotIn("RAW Spectrum RGB", str(cards))
        config = dashboard_mod.build_dashboard_config(
            "card", "entry-1", devices,
            self._settings(
                dashboard_form="card",
                dashboard_layout="compact",
                dashboard_big_spectrum="on"),
        )
        # Panel present: big-spectrum extra suppressed.
        self.assertNotIn(
            "RAW Spectrum RGB", str(self._all_cards(config)))
        config = dashboard_mod.build_dashboard_config(
            "card", "entry-1", devices,
            self._settings(
                dashboard_form="card",
                dashboard_layout="compact",
                dashboard_graph_style="off",
                dashboard_big_spectrum="on"),
        )
        self.assertIn(
            "RAW Spectrum RGB", str(self._all_cards(config)))
        # Photo: first set card only; built-in picture card;
        # grouped once (water view), never repeated.
        photo = "https://example.com/tank.jpg"
        config = dashboard_mod.build_dashboard_config(
            "card_set", "entry-1", devices,
            self._settings(
                dashboard_form="card_set",
                dashboard_photo=photo),
        )
        custom = [
            c for c in self._all_cards(config)
            if c["type"].startswith("custom:")
        ]
        self.assertEqual(
            [c.get("photo") for c in custom].count(photo), 1)
        self.assertEqual(custom[0].get("photo"), photo)
        for form in ("seneye", "compact", "grouped"):
            config = dashboard_mod.build_dashboard_config(
                form, "entry-1", devices,
                self._settings(
                    dashboard_form=form, dashboard_photo=photo),
            )
            pictures = [
                c for c in self._all_cards(config)
                if c["type"] == "picture"
                and c.get("image") == photo
            ]
            self.assertEqual(len(pictures), 1, form)
        # Preset colour lives: auto omits accent; custom wins;
        # legacy non-teal migrates to custom, pinned teal to
        # auto.
        def full_card(**options):
            config = dashboard_mod.build_dashboard_config(
                "card", "entry-1", devices,
                self._settings(dashboard_form="card", **options),
            )
            return [
                c for c in self._all_cards(config)
                if c["type"] == "custom:seneye-card"
            ][0]

        card = full_card(dashboard_preset="reef")
        self.assertEqual(card["preset"], "reef")
        self.assertNotIn("accent", card)
        card = full_card(
            dashboard_preset="reef",
            dashboard_accent_mode="custom",
            dashboard_accent=[255, 0, 128],
        )
        self.assertEqual(card["accent"], "#ff0080")
        card = full_card(dashboard_accent="#ff0080")
        self.assertEqual(card["accent"], "#ff0080")
        card = full_card(dashboard_accent="#26a69a")
        self.assertNotIn("accent", card)
        # Range lines none: lines only. Built-in graphs drop
        # limit entities, card graph lines off, warning
        # entities still handed over.
        config = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1", devices,
            self._settings(
                dashboard_form="seneye",
                dashboard_range_lines="none"),
        )
        graphs = [
            c for c in self._all_cards(config)
            if c["type"] == "history-graph"
        ]
        self.assertTrue(graphs)
        for graph in graphs:
            self.assertNotIn("safe_", str(graph["entities"]))
        card = full_card(dashboard_range_lines="none")
        self.assertIs(card["show_range_lines"], False)
        self.assertIn("temperature_safe_min", card["entities"])
        card = full_card(dashboard_range_lines="all")
        self.assertNotIn("show_range_lines", card)

    def test_8a_generic_readings_included(self):
        devices = self._8a_devices()
        devices[0]["entities"]["co2_level"] = "sensor.reef_co2_level"
        # Built-in forms: graph + tile, plain title, no unit.
        for form in ("seneye", "compact", "grouped"):
            config = dashboard_mod.build_dashboard_config(
                form, "entry-1", devices,
                self._settings(dashboard_form=form),
            )
            self.assertIn(
                "sensor.reef_co2_level", str(config), form)
            self.assertIn("Co2 Level", str(config), form)
        # Shipped cards: entity + tile pick.
        for form in ("card", "card_set"):
            config = dashboard_mod.build_dashboard_config(
                form, "entry-1", devices,
                self._settings(dashboard_form=form),
            )
            custom = [
                c for c in self._all_cards(config)
                if c["type"].startswith("custom:")
            ]
            self.assertTrue(any(
                c["entities"].get("co2_level")
                == "sensor.reef_co2_level"
                and "co2_level" in (c.get("readings") or [])
                for c in custom), form)
        # 30-day trend includes it.
        config = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1", devices,
            self._settings(
                dashboard_form="seneye",
                dashboard_long_term_stats="on"),
        )
        self.assertIn(
            "Co2 Level (30 days)", str(self._all_cards(config)))
        # Compact strip: an unticked water reading stays
        # unticked even when a generic tile makes the strip
        # four long again.
        config = dashboard_mod.build_dashboard_config(
            "card", "entry-1", devices,
            self._settings(
                dashboard_form="card",
                dashboard_card_set="compact",
                dashboard_cards=[
                    "status", "temperature", "ph", "nh3"]),
        )
        compact = [
            c for c in self._all_cards(config)
            if c["type"] == "custom:seneye-compact-card"
        ][0]
        self.assertEqual(
            compact["readings"],
            ["temperature", "ph", "nh3", "co2_level"])
        # Empty tile pick hides generic tiles too.
        config = dashboard_mod.build_dashboard_config(
            "card", "entry-1", devices,
            self._settings(
                dashboard_form="card", dashboard_readings=[]),
        )
        full = [
            c for c in self._all_cards(config)
            if c["type"] == "custom:seneye-card"
        ][0]
        self.assertEqual(full["readings"], [])
        # Everything unticked hides generic readings.
        config = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1", devices,
            self._settings(
                dashboard_form="seneye", dashboard_cards=[]),
        )
        self.assertNotIn("co2_level", str(config))

    def test_8a_form_card_set_one_source_of_truth(self):
        # Explicit card-set pick wins over a stale form value;
        # without one, the form decides.
        self.assertEqual(
            const.effective_dashboard_form(
                {"dashboard_form": "card",
                 "dashboard_card_set": "set"}),
            "card_set")
        # A built-in form stands as picked; the stored
        # card-set pick is dormant until a shipped form is
        # picked again.
        self.assertEqual(
            const.effective_dashboard_form(
                {"dashboard_form": "seneye",
                 "dashboard_card_set": "compact"}),
            "seneye")
        self.assertEqual(
            const.effective_dashboard_form(
                {"dashboard_form": "seneye"}), "seneye")
        self.assertEqual(
            const.effective_dashboard_card_set(
                {"dashboard_form": "card_set"}), "set")

        def dashboard_step(options, user_input):
            flow = config_flow.SeneyeConfigFlow.async_get_options_flow(
                FakeEntry(options=options))
            return asyncio.run(
                flow.async_step_dashboard(user_input))["data"]

        def card_look_step(options, user_input):
            flow = config_flow.SeneyeConfigFlow.async_get_options_flow(
                FakeEntry(options=options))
            return asyncio.run(
                flow.async_step_card_look(user_input))["data"]

        # Changing the form syncs the card set.
        data = dashboard_step(
            {"dashboard_form": "card"},
            {"dashboard_form": "card_set"})
        self.assertEqual(data["dashboard_card_set"], "set")
        # Legacy disagreement heals on an unchanged save.
        data = dashboard_step(
            {"dashboard_form": "card",
             "dashboard_card_set": "set"},
            {"dashboard_form": "card_set"})
        self.assertEqual(data["dashboard_form"], "card_set")
        self.assertEqual(data["dashboard_card_set"], "set")
        # Built-in form leaves the stored card set alone.
        data = dashboard_step(
            {"dashboard_form": "card",
             "dashboard_card_set": "set"},
            {"dashboard_form": "seneye"})
        self.assertEqual(data["dashboard_form"], "seneye")
        self.assertEqual(data["dashboard_card_set"], "set")
        # Changing card set switches the form to match.
        data = card_look_step(
            {"dashboard_form": "seneye"},
            {"dashboard_card_set": "set"})
        self.assertEqual(data["dashboard_form"], "card_set")
        data = card_look_step(
            {"dashboard_form": "seneye"},
            {"dashboard_card_set": "compact"})
        self.assertEqual(data["dashboard_form"], "card")
        # Unrelated card-look save does not yank a built-in
        # user onto shipped cards.
        data = card_look_step(
            {"dashboard_form": "seneye",
             "dashboard_card_set": "full"},
            {"dashboard_card_set": "full",
             "dashboard_theme": "light"})
        self.assertEqual(data["dashboard_form"], "seneye")
        self.assertEqual(data["dashboard_theme"], "light")

    def test_8a_signature_names_model_lux_entity_ids(self):
        coordinator = self._coordinator()
        entry = FakeEntry()
        hass = FakeHass()
        ids = {}

        def fake_entity_id(_hass, domain, unique_id):
            return ids.get(unique_id)

        dashboard_mod._entity_id = fake_entity_id
        base = dashboard_mod._device_signature(
            coordinator, hass, entry)
        device = coordinator.data["1"]
        # Tank rename, model/type change, generic reading.
        device.description = "Renamed Tank"
        self.assertNotEqual(
            base, dashboard_mod._device_signature(
                coordinator, hass, entry))
        device.description = "Reef 6 Foot"
        device.type_code = "2"
        self.assertNotEqual(
            base, dashboard_mod._device_signature(
                coordinator, hass, entry))
        device.type_code = "3"
        device.readings["co2_level"] = api.Reading(
            "co2_level", curr=1.0)
        self.assertNotEqual(
            base, dashboard_mod._device_signature(
                coordinator, hass, entry))
        del device.readings["co2_level"]
        # Lux widget appearing beside PAR changes it.
        coordinator.spectrum = {
            "1": web_mod.SpectrumReading(
                red=50, green=85, blue=100, source="par",
                measured_at=datetime.now(timezone.utc),
            )
        }
        par_only = dashboard_mod._device_signature(
            coordinator, hass, entry)
        coordinator.spectrum["1"].lux_reading = (
            web_mod.SpectrumReading(
                red=10, green=20, blue=30, source="lux",
                measured_at=datetime.now(timezone.utc),
            )
        )
        self.assertNotEqual(
            par_only, dashboard_mod._device_signature(
                coordinator, hass, entry))
        coordinator.spectrum = {}
        # Entity rename and late registration change it.
        key = f"{entry.unique_id}_1_temperature"
        ids[key] = "sensor.old_temperature"
        renamed_from = dashboard_mod._device_signature(
            coordinator, hass, entry)
        ids[key] = "sensor.new_temperature"
        self.assertNotEqual(
            renamed_from, dashboard_mod._device_signature(
                coordinator, hass, entry))
        ids[key] = None
        late_from = dashboard_mod._device_signature(
            coordinator, hass, entry)
        ids[key] = "sensor.late_temperature"
        self.assertNotEqual(
            late_from, dashboard_mod._device_signature(
                coordinator, hass, entry))

    def test_8a_registry_listener_resyncs_only_on_change(self):
        # Dashboard exists, so the next-poll missing check
        # stays quiet and only real changes resync.
        dashboards = {"seneye-entry-1": _FakeDashboard()}
        collection = _FakeCollection(dashboards)
        hass = self._hass_with_lovelace(dashboards, collection)
        entry = FakeEntry(options={"dashboard_form": "seneye"})
        coordinator = self._coordinator()
        listeners = []
        coordinator.async_add_listener = (
            lambda callback: listeners.append(callback)
            or (lambda: None))
        tasks = []

        def create_task(coroutine):
            tasks.append(coroutine)
            return types.SimpleNamespace(
                done=lambda: True, cancel=lambda: None)

        hass.async_create_task = create_task
        registry_callbacks = []
        hass.bus = types.SimpleNamespace(
            async_listen=lambda event, callback:
                registry_callbacks.append((event, callback))
                or (lambda: None))
        ids = {}
        dashboard_mod._entity_id = (
            lambda _hass, domain, unique_id: ids.get(unique_id))
        dashboard_mod.async_schedule_dashboard_sync(
            hass, entry, coordinator)
        self.assertEqual(len(tasks), 1)
        self.assertEqual(
            [event for event, _cb in registry_callbacks],
            ["entity_registry_updated", "lovelace_updated"])
        callback = registry_callbacks[0][1]
        # Lovelace save for another dashboard: no resync.
        # For ours (views deleted/edited): resync, and the
        # sync itself decides rebuild vs leave-alone.
        lovelace_callback = registry_callbacks[1][1]
        lovelace_callback(types.SimpleNamespace(
            data={"url_path": "someone-elses"}))
        self.assertEqual(len(tasks), 1)
        lovelace_callback(types.SimpleNamespace(
            data={"url_path": "seneye-entry-1"}))
        self.assertEqual(len(tasks), 2)
        # Unrelated registry event: signature unchanged, no
        # resync task.
        callback()
        self.assertEqual(len(tasks), 2)
        # Renamed Seneye entity: resync.
        ids[f"{entry.unique_id}_1_temperature"] = (
            "sensor.renamed_temperature")
        callback()
        self.assertEqual(len(tasks), 3)
        for coroutine in tasks:
            coroutine.close()

    def test_8a_edited_dashboard_repair_issue(self):
        created = []
        deleted = []
        fake_ir = types.ModuleType(
            "homeassistant.helpers.issue_registry")
        fake_ir.IssueSeverity = types.SimpleNamespace(
            WARNING="warning")
        fake_ir.async_create_issue = (
            lambda hass, domain, issue_id, **kwargs:
                created.append((domain, issue_id, kwargs)))
        fake_ir.async_delete_issue = (
            lambda hass, domain, issue_id:
                deleted.append((domain, issue_id)))
        previous = sys.modules.get(
            "homeassistant.helpers.issue_registry")
        sys.modules["homeassistant.helpers.issue_registry"] = fake_ir
        try:
            dashboards = {}
            collection = _FakeCollection(dashboards)
            hass = self._hass_with_lovelace(dashboards, collection)
            entry = FakeEntry(options={"dashboard_form": "compact"})
            self.assertTrue(asyncio.run(
                dashboard_mod.async_sync_dashboard(
                    hass, entry, self._coordinator())))
            self.assertEqual(created, [])
            # User edits it: options freeze, surfaced as a
            # repair issue, dashboard left alone.
            dashboards["seneye-entry-1"].config["title"] = "Mine"
            entry.options = {"dashboard_form": "seneye"}
            self.assertTrue(asyncio.run(
                dashboard_mod.async_sync_dashboard(
                    hass, entry, self._coordinator())))
            self.assertEqual(
                dashboards["seneye-entry-1"].config["title"],
                "Mine")
            self.assertEqual(len(created), 1)
            domain, issue_id, kwargs = created[0]
            self.assertEqual(domain, "seneye")
            self.assertEqual(issue_id, "dashboard_edited_entry-1")
            self.assertEqual(
                kwargs["translation_key"], "dashboard_edited")
            self.assertEqual(
                kwargs["translation_placeholders"],
                {"url_path": "seneye-entry-1"})
            # Entry removal: edited dashboard is the user's;
            # no new issue, stale one cleared.
            asyncio.run(
                dashboard_mod.async_remove_dashboard(hass, entry))
            self.assertEqual(len(created), 1)
            self.assertIn(
                ("seneye", "dashboard_edited_entry-1"), deleted)
            self.assertIn("seneye-entry-1", dashboards)
            # Deleting the edited dashboard and resyncing
            # recreates the generated one and clears the issue.
            dashboards.pop("seneye-entry-1")
            collection.items = []
            deleted.clear()
            self.assertTrue(asyncio.run(
                dashboard_mod.async_sync_dashboard(
                    hass, entry, self._coordinator())))
            self.assertIn("seneye-entry-1", dashboards)
            self.assertIn(
                ("seneye", "dashboard_edited_entry-1"), deleted)
        finally:
            if previous is None:
                sys.modules.pop(
                    "homeassistant.helpers.issue_registry", None)
            else:
                sys.modules[
                    "homeassistant.helpers.issue_registry"] = previous
        # Strings carry the repair text in both files.
        for name in ("strings.json", "translations/en.json"):
            issues = json.loads(
                (COMPONENT / name).read_text())["issues"]
            self.assertIn("dashboard_edited", issues)
            self.assertIn(
                "{url_path}",
                issues["dashboard_edited"]["description"])

    def test_8a_frontend_resource_dedupe_reverify_retry(self):
        class _Http:
            async def async_register_static_paths(self, configs):
                pass

        class _Resources:
            loaded = True

            def __init__(self, items=None):
                self.items = list(items or [])
                self.created = []
                self.updated = []
                self.deleted = []

            def async_items(self):
                return list(self.items)

            async def async_create_item(self, data):
                self.created.append(data)
                item = {"id": f"new-{len(self.created)}", **data}
                self.items.append(item)
                return item

            async def async_update_item(self, item_id, data):
                self.updated.append((item_id, data))
                for item in self.items:
                    if item["id"] == item_id:
                        item.update(data)

            async def async_delete_item(self, item_id):
                self.deleted.append(item_id)
                self.items = [
                    item for item in self.items
                    if item["id"] != item_id
                ]

        def hass_with(resources):
            hass = FakeHass()
            hass.http = _Http()
            hass.extra_js = []
            hass.data["lovelace"] = types.SimpleNamespace(
                mode="storage", resources=resources)
            return hass

        current = frontend_mod.card_js_url()
        # Any module/js resource ending in seneye-card.js is
        # ours: legacy js type, type instead of res_type,
        # /local/, trailing slash, absolute URL, query and
        # fragment. CSS and other JS are never touched.
        resources = _Resources([
            {"id": "keep", "res_type": "module", "url": current},
            {"id": "legacy", "res_type": "js",
             "url": "/seneye-card/seneye-card.js?v=0.5.1"},
            {"id": "oldfield", "type": "module",
             "url": "/seneye-card/seneye-card.js"},
            {"id": "local", "res_type": "module",
             "url": "/local/seneye-card.js"},
            {"id": "slash", "res_type": "module",
             "url": "/local/seneye-card.js/"},
            {"id": "absolute", "res_type": "module",
             "url": "https://example.com/x/seneye-card.js?v=1#y"},
            {"id": "css", "res_type": "css",
             "url": "/seneye-card/seneye-card.js"},
            {"id": "other", "res_type": "module",
             "url": "/local/other-card.js"},
        ])
        hass = hass_with(resources)
        self.assertTrue(asyncio.run(
            frontend_mod.async_register_card(hass)))
        self.assertEqual(
            sorted(resources.deleted),
            ["absolute", "legacy", "local", "oldfield", "slash"])
        self.assertEqual(resources.created, [])
        # Re-verify every register: a hand-deleted resource
        # is recreated; a reappearing duplicate is deduped.
        resources.items = [
            item for item in resources.items
            if item["id"] != "keep"
        ]
        self.assertTrue(asyncio.run(
            frontend_mod.async_register_card(hass)))
        self.assertEqual(len(resources.created), 1)
        resources.items.append(
            {"id": "dupe", "res_type": "module", "url": current})
        self.assertTrue(asyncio.run(
            frontend_mod.async_register_card(hass)))
        self.assertIn("dupe", resources.deleted)
        # Single-flight retry: repeated calls while Lovelace
        # is absent schedule one retry chain, not three.
        hass_retry = FakeHass()
        hass_retry.http = _Http()
        hass_retry.extra_js = []
        for _ in range(3):
            self.assertTrue(asyncio.run(
                frontend_mod.async_register_card(hass_retry)))
        self.assertEqual(len(hass_retry.call_later), 1)
        # The retry callback clears the flag, so a still-absent
        # Lovelace schedules exactly the next retry.
        asyncio.run(hass_retry.call_later[0][1]())
        self.assertEqual(len(hass_retry.call_later), 2)
        # Concurrent registration creates one resource.
        slow = _Resources()
        original_create = slow.async_create_item

        async def slow_create(data):
            await asyncio.sleep(0.01)
            return await original_create(data)

        slow.async_create_item = slow_create
        hass_concurrent = hass_with(slow)

        async def register_twice():
            return await asyncio.gather(
                frontend_mod.async_register_card(hass_concurrent),
                frontend_mod.async_register_card(hass_concurrent),
            )

        self.assertEqual(
            asyncio.run(register_twice()), [True, True])
        self.assertEqual(len(slow.created), 1)


class GraphRangeTests(unittest.TestCase):
    """User-limit graph lines: presets, units, tweaks, dashboard."""

    def _device(self, readings=None):
        keys = readings or (
            "temperature", "ph", "nh3", "nh4", "o2", "par", "lux",
            "kelvin",
        )
        return api.SeneyeDevice(
            device_id="1",
            description="Reef 6 Foot",
            type_code="3",
            last_experiment=datetime.now(timezone.utc),
            readings={key: api.Reading(key, curr=1.0) for key in keys},
        )

    def _coordinator(self, device):
        return types.SimpleNamespace(
            data={"1": device},
            last_update_success=True,
            range_values={},
            async_add_listener=lambda callback: lambda: None,
            async_update_listeners=lambda: None,
        )

    def _build_sensors(self, options, device=None):
        device = device or self._device()
        entry = FakeEntry(options=options)
        coordinator = self._coordinator(device)
        entry.runtime_data = coordinator
        added = []
        asyncio.run(
            sensor_mod.async_setup_entry(
                FakeHass([entry]), entry, added.extend
            )
        )
        return entry, coordinator, added

    def _build_numbers(self, options, coordinator, device=None):
        device = device or self._device()
        entry = FakeEntry(options=options)
        entry.runtime_data = coordinator
        added = []
        asyncio.run(
            number_mod.async_setup_entry(
                FakeHass([entry]), entry, added.extend
            )
        )
        for entity in added:
            entity.async_write_ha_state = lambda: None
        return {entity._line_key: entity for entity in added}

    def test_presets_and_validator(self):
        # Group 6: missing/corrupt is unconfirmed, never a
        # silently chosen Reef preset.
        self.assertEqual(
            const.validate_graph_ranges(None), "unconfirmed"
        )
        self.assertEqual(
            const.validate_graph_ranges("bad"), "unconfirmed"
        )
        self.assertEqual(const.validate_graph_ranges("off"), "off")
        self.assertEqual(
            const.validate_graph_ranges("freshwater"), "freshwater"
        )
        reef = const.RANGE_PRESET_VALUES["reef"]
        self.assertEqual(reef["temperature_safe_min"], 24.0)
        self.assertEqual(reef["temperature_safe_max"], 27.0)
        self.assertEqual(reef["ph_safe_min"], 7.8)
        self.assertEqual(reef["ph_safe_max"], 8.5)
        self.assertEqual(reef["nh3_safe_max"], 0.02)
        self.assertEqual(reef["o2_safe_min"], 6.5)
        # Reporter setpoints for the new Reef limits.
        self.assertEqual(reef["nh3_warning"], 0.02)
        self.assertEqual(reef["nh4_warning"], 0.1)
        self.assertEqual(reef["nh4_safe_max"], 0.25)
        self.assertEqual(reef["par_safe_min"], 30.0)
        self.assertEqual(reef["par_safe_max"], 50.0)
        self.assertEqual(reef["lux_safe_min"], 1200.0)
        self.assertEqual(reef["lux_safe_max"], 3000.0)
        self.assertEqual(reef["kelvin_safe_min"], 5000.0)
        self.assertEqual(reef["kelvin_safe_max"], 7500.0)
        fresh = const.RANGE_PRESET_VALUES["freshwater"]
        self.assertEqual(fresh["temperature_safe_min"], 23.0)
        self.assertEqual(fresh["temperature_safe_max"], 26.0)
        self.assertEqual(fresh["ph_safe_min"], 6.5)
        self.assertEqual(fresh["ph_safe_max"], 7.5)
        self.assertEqual(fresh["nh3_safe_max"], 0.02)
        self.assertEqual(fresh["o2_safe_min"], 6.0)
        self.assertEqual(fresh["nh3_warning"], 0.01)
        self.assertEqual(fresh["nh4_warning"], 0.05)
        self.assertEqual(fresh["nh4_safe_max"], 0.25)
        self.assertEqual(fresh["par_safe_min"], 20.0)
        self.assertEqual(fresh["par_safe_max"], 60.0)
        self.assertEqual(fresh["lux_safe_min"], 1000.0)
        self.assertEqual(fresh["lux_safe_max"], 4000.0)
        self.assertEqual(fresh["kelvin_safe_min"], 4500.0)
        self.assertEqual(fresh["kelvin_safe_max"], 6500.0)
        self.assertEqual(
            set(const.RANGE_LINES),
            {"temperature", "ph", "nh3", "nh4", "o2",
             "par", "lux", "kelvin"},
        )
        # Every preset covers every line, warning <= max.
        for preset in const.RANGE_PRESET_VALUES.values():
            self.assertEqual(set(preset), set(const.RANGE_LINE_KEYS))
            self.assertLessEqual(
                preset["nh3_warning"], preset["nh3_safe_max"])
            self.assertLessEqual(
                preset["nh4_warning"], preset["nh4_safe_max"])
        # Options flow saves the pick through the validator.
        entry = FakeEntry(options={})
        flow = config_flow.SeneyeConfigFlow.async_get_options_flow(entry)
        created = asyncio.run(
            flow.async_step_safety({"graph_ranges": "freshwater"})
        )
        self.assertEqual(created["data"]["graph_ranges"], "freshwater")
        self.assertTrue(
            created["data"]["graph_ranges_confirmed"]
        )
        # Invalid pick surfaces an error; never Reef.
        created = asyncio.run(flow.async_step_safety({"graph_ranges": "bad"}))
        self.assertEqual(created["type"], "form")
        self.assertIn("graph_ranges", created["errors"])

    def test_line_sensors_unconfirmed_suggestion_hidden_diagnostic(self):
        _entry, _coordinator, added = self._build_sensors({})
        lines = {
            entity.entity_description.key: entity
            for entity in added
            if isinstance(entity, sensor_mod.SeneyeRangeSensor)
        }
        self.assertEqual(set(lines), set(const.RANGE_LINE_KEYS))
        self.assertEqual(lines["temperature_safe_min"].native_value, 24.0)
        self.assertEqual(lines["temperature_safe_max"].native_value, 27.0)
        self.assertEqual(lines["ph_safe_min"].native_value, 7.8)
        self.assertEqual(lines["nh3_safe_max"].native_value, 0.02)
        self.assertEqual(lines["o2_safe_min"].native_value, 6.5)
        for entity in lines.values():
            self.assertEqual(
                entity._attr_entity_category.value, "diagnostic"
            )
            self.assertFalse(entity._attr_entity_registry_visible_default)
            # Group 6: a constant user limit is not a
            # measurement and writes no fake per-poll history.
            self.assertFalse(entity._attr_force_update)
            self.assertIsNone(entity.entity_description.state_class)
            self.assertTrue(entity.available)
            self.assertIn("(unconfirmed)", entity.entity_description.name)
            # Short names, no truncating "user limit ... setting".
            self.assertEqual(
                entity.entity_description.name,
                const.RANGE_LINE_NAMES[
                    entity.entity_description.key
                ] + " (unconfirmed)",
            )
            attrs = entity.extra_state_attributes
            self.assertFalse(attrs["confirmed"])
            self.assertEqual(
                attrs["judgement"],
                "disabled until confirmed",
            )
        # Units/device class mirror the reading so the graph
        # shares one axis.
        temp = lines["temperature_safe_min"].entity_description
        self.assertEqual(temp.device_class.value, "temperature")
        self.assertEqual(temp.native_unit_of_measurement.value, "°C")
        self.assertEqual(
            lines["ph_safe_min"].entity_description.device_class.value,
            "ph",
        )
        self.assertEqual(
            lines["nh3_safe_max"]
            .entity_description.native_unit_of_measurement,
            "ppm",
        )

    def test_line_sensors_unit_mirroring_fahrenheit_mgl(self):
        _entry, _coordinator, added = self._build_sensors(
            {"temperature_unit": "°F", "concentration_unit": "mg/L"}
        )
        lines = {
            entity.entity_description.key: entity
            for entity in added
            if isinstance(entity, sensor_mod.SeneyeRangeSensor)
        }
        # Native stays canonical Celsius; the Fahrenheit
        # pick is the suggested unit and HA converts once
        # (24 C displays as 75.2 F). Pre-converting here
        # made HA convert again to the system unit.
        self.assertAlmostEqual(
            lines["temperature_safe_min"].native_value, 24.0
        )
        self.assertAlmostEqual(
            lines["temperature_safe_max"].native_value, 27.0
        )
        description = lines["temperature_safe_min"].entity_description
        self.assertEqual(
            description.native_unit_of_measurement.value, "°C"
        )
        self.assertEqual(
            description.suggested_unit_of_measurement.value, "°F"
        )
        self.assertEqual(lines["nh3_safe_max"].native_value, 0.02)
        self.assertEqual(
            lines["nh3_safe_max"]
            .entity_description.native_unit_of_measurement,
            "mg/L",
        )
        self.assertEqual(
            lines["o2_safe_min"]
            .entity_description.native_unit_of_measurement,
            "mg/L",
        )

    def test_off_and_light_only_create_no_lines(self):
        _entry, coordinator, added = self._build_sensors(
            {"graph_ranges": "off"}
        )
        self.assertFalse(any(
            isinstance(entity, sensor_mod.SeneyeRangeSensor)
            for entity in added
        ))
        self.assertEqual(
            self._build_numbers({"graph_ranges": "off"}, coordinator), {}
        )
        # Light-only device (Group 8B): water lines/numbers
        # exist hidden + unavailable, never fake; the light
        # lines follow their reported readings.
        light = self._device(("par", "lux", "kelvin"))
        _entry, coordinator, added = self._build_sensors({}, light)
        lines = {
            entity.entity_description.key: entity
            for entity in added
            if isinstance(entity, sensor_mod.SeneyeRangeSensor)
        }
        self.assertTrue(lines)
        for key, entity in lines.items():
            if key.startswith(("par_", "lux_", "kelvin_")):
                self.assertTrue(entity.available, key)
            else:
                self.assertFalse(entity.available, key)
        numbers = self._build_numbers({}, coordinator, light)
        self.assertEqual(set(numbers), set(const.RANGE_LINE_KEYS))
        for key, entity in numbers.items():
            if key.startswith(("par_", "lux_", "kelvin_")):
                self.assertTrue(entity.available, key)
            else:
                self.assertFalse(entity.available, key)

    def test_number_tweak_moves_line_and_pair_guard(self):
        _entry, coordinator, added = self._build_sensors({})
        lines = {
            entity.entity_description.key: entity
            for entity in added
            if isinstance(entity, sensor_mod.SeneyeRangeSensor)
        }
        numbers = self._build_numbers({}, coordinator)
        self.assertEqual(set(numbers), set(const.RANGE_LINE_KEYS))
        self.assertEqual(numbers["temperature_safe_min"].native_value, 24.0)
        self.assertEqual(
            numbers["temperature_safe_min"]
            ._attr_native_unit_of_measurement.value,
            "°C",
        )
        self.assertEqual(
            numbers["nh3_safe_max"]._attr_native_unit_of_measurement,
            "ppm",
        )
        # Tweak: the constant line sensor follows immediately.
        asyncio.run(
            numbers["temperature_safe_min"].async_set_native_value(25.5)
        )
        self.assertEqual(lines["temperature_safe_min"].native_value, 25.5)
        # Min at/above max is refused, line does not move.
        HomeAssistantError = sys.modules[
            "homeassistant.exceptions"
        ].HomeAssistantError
        with self.assertRaises(HomeAssistantError):
            asyncio.run(
                numbers["temperature_safe_min"].async_set_native_value(27.0)
            )
        with self.assertRaises(HomeAssistantError):
            asyncio.run(
                numbers["ph_safe_max"].async_set_native_value(7.0)
            )
        self.assertEqual(lines["temperature_safe_min"].native_value, 25.5)
        # Out-of-bounds service values clamp to sane bounds.
        asyncio.run(numbers["o2_safe_min"].async_set_native_value(999))
        self.assertEqual(lines["o2_safe_min"].native_value, 20.0)

    def test_number_tweak_writes_no_backup(self):
        # v0.5.12: a tweak applies and persists through
        # restore-state only; no settings-backup storage is
        # written (simulated storage).
        _entry, coordinator, _added = self._build_sensors({})
        numbers = self._build_numbers({}, coordinator)
        hass = FakeHass()
        entry = FakeEntry(options={
            "graph_ranges": "reef",
            "graph_ranges_confirmed": True,
        })
        entry.runtime_data = coordinator
        coordinator.entry = entry
        number = numbers["temperature_safe_min"]
        number.hass = hass
        asyncio.run(number.async_set_native_value(25.5))
        self.assertEqual(number.native_value, 25.5)
        self.assertNotIn(
            "_test_store_seneye.settings_backup", hass.data
        )

    def test_number_restore_tweak_preset_switch_resets(self):
        device = self._device()
        coordinator = self._coordinator(device)
        numbers = self._build_numbers({}, coordinator, device)
        temp_min = numbers["temperature_safe_min"]
        # Same preset restore: tweak comes back (canonical value,
        # so a unit change since cannot corrupt it).
        temp_min._last_state = types.SimpleNamespace(
            attributes={"canonical_value": 25.5, "preset": "reef"}
        )
        asyncio.run(temp_min.async_added_to_hass())
        self.assertEqual(temp_min.native_value, 25.5)
        self.assertEqual(
            temp_min.extra_state_attributes["canonical_value"], 25.5
        )
        # Preset switched since the tweak: preset values win.
        coordinator2 = self._coordinator(device)
        numbers2 = self._build_numbers(
            {"graph_ranges": "freshwater"}, coordinator2, device
        )
        fresh_min = numbers2["temperature_safe_min"]
        fresh_min._last_state = types.SimpleNamespace(
            attributes={"canonical_value": 25.5, "preset": "reef"}
        )
        asyncio.run(fresh_min.async_added_to_hass())
        self.assertEqual(fresh_min.native_value, 23.0)
        # Corrupt restore data falls back to the preset.
        coordinator3 = self._coordinator(device)
        numbers3 = self._build_numbers({}, coordinator3, device)
        bad = numbers3["ph_safe_min"]
        bad._last_state = types.SimpleNamespace(
            attributes={"canonical_value": "junk", "preset": "reef"}
        )
        asyncio.run(bad.async_added_to_hass())
        self.assertEqual(bad.native_value, 7.8)

    def _restore_pair(self, low, high, order):
        device = self._device()
        coordinator = self._coordinator(device)
        numbers = self._build_numbers({}, coordinator, device)
        values = {
            "temperature_safe_min": low,
            "temperature_safe_max": high,
        }
        for line_key in order:
            entity = numbers[line_key]
            entity._last_state = types.SimpleNamespace(
                attributes={
                    "canonical_value": values[line_key],
                    "preset": "reef",
                }
            )
            asyncio.run(entity.async_added_to_hass())
        return (
            numbers["temperature_safe_min"].native_value,
            numbers["temperature_safe_max"].native_value,
        )

    def test_number_restore_shifted_pair_jointly(self):
        # Re-audit2 2 (simulated): a valid shifted pair
        # 28-29 under preset 24-27 must restore jointly in
        # either add order; checking min alone against the
        # preset max used to drop it to 24-29.
        for order in (
            ("temperature_safe_min", "temperature_safe_max"),
            ("temperature_safe_max", "temperature_safe_min"),
        ):
            self.assertEqual(
                self._restore_pair(28.0, 29.0, order), (28.0, 29.0)
            )
        # A single crossing line with no sibling restore
        # still cannot invert the preset pair.
        device = self._device()
        coordinator = self._coordinator(device)
        numbers = self._build_numbers({}, coordinator, device)
        temp_min = numbers["temperature_safe_min"]
        temp_min._last_state = types.SimpleNamespace(
            attributes={"canonical_value": 28.0, "preset": "reef"}
        )
        asyncio.run(temp_min.async_added_to_hass())
        self.assertEqual(temp_min.native_value, 24.0)
        self.assertEqual(
            numbers["temperature_safe_max"].native_value, 27.0
        )

    def test_number_restore_inverted_pair_rejected(self):
        # Re-audit2 2 (simulated): inverted/equal restored
        # pairs are rejected jointly in either add order,
        # back to the preset pair, never applied backwards
        # or half-applied.
        for low, high in ((29.0, 28.0), (28.0, 28.0)):
            for order in (
                ("temperature_safe_min", "temperature_safe_max"),
                ("temperature_safe_max", "temperature_safe_min"),
            ):
                self.assertEqual(
                    self._restore_pair(low, high, order),
                    (24.0, 27.0),
                )

    def test_dashboard_lines_only_when_entities_present(self):
        base = {
            key: f"sensor.reef_6_foot_{key}"
            for key in dashboard_mod.READING_TITLES
        }
        with_lines = dict(base)
        with_lines.update({
            key: f"sensor.reef_6_foot_{key}"
            for key in const.RANGE_LINE_KEYS
        })

        def cards_for(form, entities):
            config = dashboard_mod.build_dashboard_config(
                form, "entry-1",
                [{"name": "Reef 6 Foot", "entities": entities}],
            )
            graphs = []
            for view in config["views"]:
                for card in view_cards(view):
                    if card["type"] == "history-graph":
                        graphs.append(card)
                    elif card["type"] == "vertical-stack":
                        graphs.extend(
                            c for c in card["cards"]
                            if c["type"] == "history-graph"
                        )
            for graph in graphs:
                # Header tile carries the title now.
                graph.setdefault(
                    "title", graph["entities"][0]["name"]
                )
            return graphs

        # Seneye style: every reading graph carries its
        # lines, warning lines included. No confirmation
        # flag here, so lines are grey
        # unconfirmed suggestions that judge nothing.
        cards = {c["title"]: c for c in cards_for("seneye", with_lines)}
        temp_entities = cards["Temperature"]["entities"]
        self.assertEqual(
            [e["name"] for e in temp_entities],
            ["Temperature",
             "Unconfirmed limit min (not judging)",
             "Unconfirmed limit max (not judging)"],
        )
        self.assertTrue(all(
            e["color"] == dashboard_mod._RANGE_LINE_UNCONFIRMED_COLOR
            for e in temp_entities[1:]
        ))
        self.assertEqual(
            [e["name"] for e in cards["Ammonia (NH3)"]["entities"]],
            ["Ammonia (NH3)",
             "Unconfirmed warning (not judging)",
             "Unconfirmed limit max (not judging)"],
        )
        self.assertEqual(
            [e["name"] for e in cards["Oxygen (O2)"]["entities"]],
            ["Oxygen (O2)",
             "Unconfirmed limit min (not judging)"],
        )
        self.assertEqual(
            [e["name"] for e in cards["Ammonium (NH4)"]["entities"]],
            ["Ammonium (NH4)",
             "Unconfirmed warning (not judging)",
             "Unconfirmed limit max (not judging)"],
        )
        for title in ("PAR", "Lux", "Kelvin"):
            self.assertEqual(
                [e["name"] for e in cards[title]["entities"]],
                [title,
                 "Unconfirmed limit min (not judging)",
                 "Unconfirmed limit max (not judging)"],
                title,
            )
        # Grouped water graphs carry lines too.
        grouped = {c["title"]: c for c in cards_for("grouped", with_lines)}
        self.assertEqual(len(grouped["pH"]["entities"]), 3)
        # Compact temperature graph carries its lines.
        compact = cards_for("compact", with_lines)
        self.assertEqual(len(compact[0]["entities"]), 3)
        # Ranges off (no line entities resolved): plain graphs.
        for card in cards_for("seneye", base):
            self.assertEqual(len(card["entities"]), 1, card["title"])


    def test_confirmation_gate_existing_entries(self):
        # Stored preset without the confirmation flag (every
        # pre-Group-6 entry) is unconfirmed, values retained.
        self.assertFalse(const.graph_ranges_confirmed(
            {"graph_ranges": "reef"}
        ))
        self.assertFalse(const.graph_ranges_confirmed({}))
        self.assertFalse(const.graph_ranges_confirmed(
            {"graph_ranges": "off",
             "graph_ranges_confirmed": True}
        ))
        self.assertTrue(const.graph_ranges_confirmed(
            {"graph_ranges": "freshwater",
             "graph_ranges_confirmed": True}
        ))
        self.assertEqual(
            const.graph_range_values_preset("freshwater"),
            "freshwater",
        )
        self.assertEqual(
            const.graph_range_values_preset(None), "reef"
        )
        self.assertIsNone(const.graph_range_values_preset("off"))
        # Safety form shows Unconfirmed, never preselects the
        # stored Reef, for an unconfirmed entry.
        entry = FakeEntry(options={"graph_ranges": "reef"})
        flow = config_flow.SeneyeConfigFlow.async_get_options_flow(entry)
        form = asyncio.run(flow.async_step_safety())
        raw = form["data_schema"]
        raw = getattr(raw, "schema", raw)
        defaults = {key.key: key.default for key in raw}
        self.assertEqual(defaults["graph_ranges"], "unconfirmed")
        # Saving Unconfirmed keeps stored freshwater values
        # and stays unconfirmed; saving Freshwater confirms.
        entry = FakeEntry(options={"graph_ranges": "freshwater"})
        flow = config_flow.SeneyeConfigFlow.async_get_options_flow(entry)
        created = asyncio.run(
            flow.async_step_safety({"graph_ranges": "unconfirmed"})
        )
        self.assertEqual(
            created["data"]["graph_ranges"], "freshwater"
        )
        self.assertFalse(
            created["data"]["graph_ranges_confirmed"]
        )
        created = asyncio.run(
            flow.async_step_safety({"graph_ranges": "freshwater"})
        )
        self.assertTrue(created["data"]["graph_ranges_confirmed"])
        # Provenance: only NH3 preset value is Seneye-sourced.
        nh3 = const.range_limit_attributes(
            "reef", False, "nh3_safe_max"
        )
        self.assertIn("Seneye", nh3["preset_source"])
        temp = const.range_limit_attributes(
            "reef", True, "temperature_safe_min"
        )
        self.assertIn("no Seneye source", temp["preset_source"])
        self.assertEqual(temp["judgement"], "enabled")

    def test_limit_entities_availability_and_labels(self):
        options = {
            "graph_ranges": "reef",
            "graph_ranges_confirmed": True,
        }
        device = self._device()
        _entry, coordinator, added = self._build_sensors(
            options, device
        )
        lines = {
            entity.entity_description.key: entity
            for entity in added
            if isinstance(entity, sensor_mod.SeneyeRangeSensor)
        }
        numbers = self._build_numbers(options, coordinator, device)
        for entity in lines.values():
            self.assertEqual(
                entity.entity_description.name,
                const.RANGE_LINE_NAMES[
                    entity.entity_description.key
                ],
            )
            self.assertNotIn(
                "unconfirmed", entity.entity_description.name
            )
            self.assertTrue(
                entity.extra_state_attributes["confirmed"]
            )
            self.assertTrue(entity.available)
        for key, entity in numbers.items():
            self.assertEqual(
                entity._attr_name, const.RANGE_LINE_NAMES[key]
            )
            self.assertTrue(entity.available)
        # Failed poll: limits unavailable like the readings.
        coordinator.last_update_success = False
        self.assertFalse(lines["temperature_safe_min"].available)
        self.assertFalse(numbers["temperature_safe_min"].available)
        coordinator.last_update_success = True
        # Reading stops being reported: its limits go too.
        del device.readings["temperature"]
        self.assertFalse(lines["temperature_safe_min"].available)
        self.assertFalse(numbers["temperature_safe_min"].available)
        self.assertTrue(lines["ph_safe_min"].available)
        # Availability follows the reading, not just its
        # presence (README): disconnected / out-of-water
        # makes every limit unavailable like its reading.
        device.readings["temperature"] = api.Reading(
            "temperature", curr=25.0
        )
        for flag in ("disconnected", "out_of_water"):
            setattr(device, flag, True)
            self.assertFalse(
                lines["temperature_safe_min"].available, flag
            )
            self.assertFalse(
                numbers["temperature_safe_min"].available, flag
            )
            self.assertFalse(lines["ph_safe_min"].available, flag)
            self.assertFalse(
                numbers["ph_safe_min"].available, flag
            )
            setattr(device, flag, False)
        self.assertTrue(lines["temperature_safe_min"].available)
        # Slide problem / stale experiment: pH/NH3 limits
        # follow their slide readings; temperature does not.
        device.wrong_slide = True
        self.assertFalse(lines["ph_safe_min"].available)
        self.assertFalse(numbers["ph_safe_min"].available)
        self.assertTrue(lines["temperature_safe_min"].available)
        device.wrong_slide = False
        device.last_experiment = (
            datetime.now(timezone.utc) - timedelta(hours=3)
        )
        self.assertFalse(lines["ph_safe_min"].available)
        self.assertFalse(numbers["nh3_safe_max"].available)
        self.assertTrue(lines["temperature_safe_min"].available)
        self.assertTrue(numbers["temperature_safe_min"].available)
        device.last_experiment = datetime.now(timezone.utc)
        # Reading reported with no current value: its limit
        # is unavailable too.
        device.readings["o2"] = api.Reading("o2", curr=None)
        self.assertFalse(lines["o2_safe_min"].available)
        self.assertFalse(numbers["o2_safe_min"].available)
        # Tank deleted: nothing stays forever-available.
        coordinator.data = {}
        self.assertFalse(lines["ph_safe_min"].available)
        self.assertFalse(numbers["ph_safe_min"].available)


class SpectrumTests(unittest.TestCase):
    """Light spectrum from seneye.me: isolated, optional, honest."""

    def _device(self):
        return api.SeneyeDevice(
            device_id="1",
            description="Reef 6 Foot",
            type_code="3",
            last_experiment=datetime.now(timezone.utc),
            readings={
                "temperature": api.Reading("temperature", curr=25.0),
                "par": api.Reading("par", curr=42.0),
                "lux": api.Reading("lux", curr=900.0),
                "kelvin": api.Reading("kelvin", curr=11333.0),
            },
        )

    def _reading(self):
        return web_mod.SpectrumReading(
            red=50, green=85, blue=100,
            measured_at=datetime.now(timezone.utc),
            kelvin_colour="#c5d6ff", source="par", source_value=42,
        )

    def _coordinator(self, entry, web_client=None, enabled=True):
        device = self._device()

        class CoreClient:
            connection_method = "v1-basic"
            auth_method = "basic"
            endpoint = "v1"

            async def async_fetch_devices(self):
                return [device]

        coordinator = coordinator_mod.SeneyeCoordinator(
            FakeHass([entry]), entry, CoreClient(), 5,
            spectrum_enabled=enabled, web_client=web_client,
        )
        coordinator.hass = FakeHass([entry])
        return coordinator

    def test_spectrum_failure_never_breaks_core(self):
        class BrokenWeb:
            calls = 0

            async def async_fetch_spectrum(self, devices):
                self.calls += 1
                raise web_mod.SeneyeWebError("website changed hunter2")

        async def run():
            entry = FakeEntry()
            broken = BrokenWeb()
            coordinator = self._coordinator(entry, broken)
            devices = await coordinator._async_update_data()
            self.assertEqual(list(devices), ["1"])  # core fine
            await coordinator._spectrum_task
            self.assertEqual(coordinator.spectrum, {})
            self.assertNotIn("hunter2", coordinator.spectrum_last_error)
            # Backoff: immediate next poll does not retry website.
            await coordinator._async_update_data()
            self.assertEqual(broken.calls, 1)
            self.assertGreater(
                coordinator._spectrum_next_attempt,
                datetime.now(timezone.utc),
            )

        asyncio.run(run())

    def test_spectrum_success_and_throttle(self):
        class GoodWeb:
            calls = 0

            async def async_fetch_spectrum(self, devices):
                self.calls += 1
                # Identity + model only: no values are sent
                # for board matching.
                assert devices[0]["name"] == "Reef 6 Foot"
                assert devices[0]["type_code"] == "3"
                assert "par" not in devices[0]
                return {"1": SpectrumTests._reading(self)}

        async def run():
            entry = FakeEntry()
            good = GoodWeb()
            coordinator = self._coordinator(entry, good)
            await coordinator._async_update_data()
            await coordinator._spectrum_task
            self.assertEqual(coordinator.spectrum["1"].red, 50)
            # Throttled: next core poll does not refetch website.
            await coordinator._async_update_data()
            self.assertEqual(good.calls, 1)

        asyncio.run(run())

    def test_option_off_no_web_calls_no_entities(self):
        class ExplodingWeb:
            async def async_fetch_spectrum(self, devices):
                raise AssertionError("website must not be called")

        async def run():
            entry = FakeEntry(options={"spectrum": "off"})
            coordinator = self._coordinator(
                entry, ExplodingWeb(), enabled=False
            )
            devices = await coordinator._async_update_data()
            self.assertEqual(list(devices), ["1"])
            self.assertIsNone(coordinator._spectrum_task)

        asyncio.run(run())
        # Options flow saves through the validator; default on.
        entry = FakeEntry(options={})
        flow = config_flow.SeneyeConfigFlow.async_get_options_flow(entry)
        created = asyncio.run(flow.async_step_readings({"spectrum": False}))
        self.assertEqual(created["data"]["spectrum"], "off")
        created = asyncio.run(flow.async_step_readings({"spectrum": "bad"}))
        self.assertEqual(created["type"], "form")
        self.assertIn("spectrum", created["errors"])
        self.assertEqual(const.validate_spectrum(None), "on")

    def test_spectrum_cards_near_top_seneye_style(self):
        entities = {
            key: f"sensor.reef_{key}"
            for key in dashboard_mod.READING_TITLES
        }
        entities.update({
            "status": "sensor.reef_status",
            "spectrum_curve": "image.reef_spectrum",
            "light_red": "sensor.reef_red",
            "light_green": "sensor.reef_green",
            "light_blue": "sensor.reef_blue",
        })
        config = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1",
            [{"name": "Reef", "entities": entities}],
            dashboard_mod.DashboardSettings.from_options(
                {"dashboard_big_spectrum": "on"}
            ),
        )
        types = [c["type"] for c in view_cards(config["views"][0])]
        # Status, then big-spectrum stack (curve picture +
        # B/G/R tiles, opt-in since v0.5.20) near the top,
        # then the RGB history once, then reading graphs.
        self.assertEqual(
            types[:2], ["entities", "vertical-stack"]
        )
        stack = view_cards(config["views"][0])[1]
        self.assertEqual(
            stack["cards"][0]["type"], "picture-entity"
        )
        titles = [
            c.get("title") for c in view_cards(config["views"][0])
        ]
        self.assertEqual(titles.count("RAW Spectrum RGB"), 1)

    def test_spectrum_sensors_and_image(self):
        device = self._device()
        coordinator = types.SimpleNamespace(
            data={"1": device},
            spectrum={"1": self._reading()},
            last_update_success=True,
            async_add_listener=lambda callback: lambda: None,
        )
        entry = FakeEntry(options={})
        entry.runtime_data = coordinator
        added = []
        asyncio.run(
            sensor_mod.async_setup_entry(
                FakeHass([entry]), entry, added.extend
            )
        )
        spectrum = {
            e.entity_description.key: e
            for e in added
            if isinstance(e, sensor_mod.SeneyeSpectrumSensor)
        }
        self.assertEqual(
            {k: e.native_value for k, e in spectrum.items()
             if not k.startswith("lux_")},
            {"light_red": 50, "light_green": 85, "light_blue": 100},
        )
        # Reef (PAR primary): no duplicate Lux set at all.
        self.assertFalse(any(
            k.startswith("lux_") for k in spectrum))
        self.assertTrue(all(
            e.available for k, e in spectrum.items()
            if not k.startswith("lux_")))
        self.assertEqual(
            spectrum["light_red"].extra_state_attributes[
                "kelvin_colour"
            ],
            "#c5d6ff",
        )
        # No spectrum data: sensors unavailable, not fake numbers.
        coordinator.spectrum = {}
        self.assertFalse(spectrum["light_red"].available)

        coordinator.spectrum = {"1": self._reading()}
        images = []
        asyncio.run(
            image_mod.async_setup_entry(
                FakeHass([entry]), entry, images.extend
            )
        )
        # One picture only on a Reef; no Lux duplicate.
        self.assertEqual(len(images), 1)
        svg = asyncio.run(images[0].async_image()).decode()
        self.assertIn("B 100%", svg)
        self.assertEqual(images[0]._attr_content_type, "image/svg+xml")
        # Option off: no image entities at all.
        entry_off = FakeEntry(options={"spectrum": "off"})
        entry_off.runtime_data = coordinator
        images_off = []
        asyncio.run(
            image_mod.async_setup_entry(
                FakeHass([entry_off]), entry_off, images_off.extend
            )
        )
        self.assertEqual(images_off, [])

    def test_lux_spectrum_entities_and_force_update(self):
        device = self._device()
        reading = self._reading()
        reading.lux_reading = web_mod.SpectrumReading(
            red=20, green=40, blue=60, source="lux",
            source_value=900,
            measured_at=datetime.now(timezone.utc),
        )
        coordinator = types.SimpleNamespace(
            data={"1": device},
            spectrum={"1": reading},
            last_update_success=True,
            async_add_listener=lambda callback: lambda: None,
        )
        entry = FakeEntry(options={})
        entry.runtime_data = coordinator
        added = []
        asyncio.run(
            sensor_mod.async_setup_entry(
                FakeHass([entry]), entry, added.extend
            )
        )
        spectrum = {
            e.entity_description.key: e
            for e in added
            if isinstance(e, sensor_mod.SeneyeSpectrumSensor)
        }
        # Reef: primary only, even though the board also
        # exposed a Lux widget with the same percentages —
        # the duplicate Lux set is not created (v0.5.19).
        self.assertEqual(
            {k: e.native_value for k, e in spectrum.items()},
            {
                "light_red": 50, "light_green": 85,
                "light_blue": 100,
            },
        )
        # Constant fresh RGB force-writes every poll or the
        # history graph draws no lines (single recorder
        # point); stale RGB never force-writes (see below).
        self.assertTrue(
            all(e.force_update for e in spectrum.values())
        )
        # Named by source widget, exact numbers (no rounding
        # display hint on light/spectrum sensors).
        self.assertEqual(
            spectrum["light_red"]._attr_name, "PAR light red"
        )
        self.assertFalse(
            hasattr(
                spectrum["light_red"],
                "_attr_suggested_display_precision",
            )
        )
        coordinator.spectrum = {"1": self._reading()}
        self.assertTrue(spectrum["light_red"].available)
        # One curve image on a Reef, no Lux duplicate.
        coordinator.spectrum = {"1": reading}
        images = []
        asyncio.run(
            image_mod.async_setup_entry(
                FakeHass([entry]), entry, images.extend
            )
        )
        self.assertEqual(
            {i._attr_name for i in images},
            {"RAW Spectrum (PAR)"},
        )

    def _spectrum_entities(self, device, reading):
        coordinator = types.SimpleNamespace(
            data={device.device_id: device},
            spectrum={device.device_id: reading}
            if reading is not None else {},
            spectrum_last_success=None,
            last_update_success=True,
            async_add_listener=lambda callback: lambda: None,
        )
        entry = FakeEntry(options={})
        entry.runtime_data = coordinator
        added, images = [], []
        asyncio.run(
            sensor_mod.async_setup_entry(
                FakeHass([entry]), entry, added.extend
            )
        )
        asyncio.run(
            image_mod.async_setup_entry(
                FakeHass([entry]), entry, images.extend
            )
        )
        spectrum = {
            e.entity_description.key: e
            for e in added
            if isinstance(e, sensor_mod.SeneyeSpectrumSensor)
        }
        return coordinator, added, spectrum, images

    def test_spectrum_stale_disconnected_unavailable(self):
        device = self._device()
        reading = self._reading()
        coordinator, _added, spectrum, images = (
            self._spectrum_entities(device, reading)
        )
        self.assertTrue(spectrum["light_red"].available)
        self.assertTrue(images[0].available)
        # Point ages out: unavailable, no force-written stale
        # history, image serves nothing, timestamp is the
        # measured time (never "now").
        reading.measured_at = (
            datetime.now(timezone.utc) - timedelta(hours=3)
        )
        self.assertFalse(spectrum["light_red"].available)
        self.assertFalse(spectrum["light_red"].force_update)
        self.assertFalse(images[0].available)
        self.assertIsNone(asyncio.run(images[0].async_image()))
        self.assertEqual(
            images[0]._spectrum_time(), reading.measured_at
        )
        attrs = spectrum["light_red"].extra_state_attributes
        self.assertEqual(attrs["widget"], "par")
        self.assertTrue(attrs["stale"])
        self.assertGreater(attrs["measured_age_minutes"], 170)
        # Undated point: unavailable; timestamp falls back to
        # fetch time, then epoch — never now.
        reading.measured_at = None
        reading.fetched_at = datetime(
            2026, 12, 22, tzinfo=timezone.utc
        )
        self.assertFalse(spectrum["light_red"].available)
        self.assertEqual(
            images[0]._spectrum_time(), reading.fetched_at
        )
        reading.fetched_at = None
        self.assertEqual(
            images[0]._spectrum_time(),
            datetime(1970, 1, 1, tzinfo=timezone.utc),
        )
        # Fresh point but monitor known disconnected / out of
        # water / stale: spectrum unavailable.
        reading.measured_at = datetime.now(timezone.utc)
        for flag in ("disconnected", "out_of_water"):
            setattr(device, flag, True)
            self.assertFalse(
                spectrum["light_red"].available, flag
            )
            self.assertFalse(images[0].available, flag)
            setattr(device, flag, None)
        device.last_experiment = (
            datetime.now(timezone.utc) - timedelta(hours=3)
        )
        self.assertFalse(spectrum["light_red"].available)
        self.assertFalse(images[0].available)

    def test_lux_only_spectrum_titled_lux_never_par(self):
        # Reporter: Seneye only gives the Lux values, not a
        # PAR graph. A LUX-only point is Lux everywhere.
        device = self._device()
        reading = web_mod.SpectrumReading(
            red=20, green=40, blue=60, source="lux",
            measured_at=datetime.now(timezone.utc),
        )
        _c, _a, spectrum, images = self._spectrum_entities(
            device, reading
        )
        self.assertEqual(
            spectrum["light_red"]._attr_name, "Lux light red"
        )
        self.assertEqual(
            spectrum["light_red"].extra_state_attributes["widget"],
            "lux",
        )
        self.assertEqual(images[0]._attr_name, "RAW Spectrum (Lux)")
        svg = asyncio.run(images[0].async_image()).decode()
        self.assertIn("raw spectrum (lux)", svg.lower())
        self.assertNotIn("RAW Spectrum (PAR)", svg)
        # Dashboard titles follow the source too, with no
        # duplicate Lux set beside a Lux primary.
        entities = {
            key: f"sensor.reef_{key}"
            for key in dashboard_mod.READING_TITLES
        }
        entities.update({
            "spectrum_curve": "image.reef_spectrum",
            "lux_spectrum_curve": "image.reef_lux_spectrum",
            "light_red": "sensor.reef_light_red",
            "lux_light_red": "sensor.reef_lux_light_red",
        })
        config = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1",
            [{
                "name": "Reef", "entities": entities,
                "spectrum_source": "lux",
            }],
        )
        text = str(view_cards(config["views"][0]))
        self.assertIn("RAW Spectrum (Lux)", text)
        self.assertNotIn("RAW Spectrum (PAR)", text)
        self.assertNotIn("lux_spectrum_curve", text)

    def test_spectrum_partial_channels_and_model_sets(self):
        # One missing channel: the real channels still get
        # sensors and bars; the missing one gets no sensor.
        device = self._device()
        reading = web_mod.SpectrumReading(
            red=50.6, green=None, blue=120, source="par",
            measured_at=datetime.now(timezone.utc),
        )
        _c, _a, spectrum, images = self._spectrum_entities(
            device, reading
        )
        # All channels exist up front; missing/hidden ones
        # are unavailable with no fake value.
        self.assertFalse(spectrum["light_green"].available)
        self.assertIsNone(spectrum["light_green"].native_value)
        self.assertEqual(spectrum["light_red"].native_value, 50.6)
        self.assertEqual(spectrum["light_blue"].native_value, 120)
        svg = asyncio.run(images[0].async_image()).decode()
        self.assertIn("R 50.6%", svg)
        self.assertIn("G not reported", svg)
        self.assertIn("B 120%", svg)
        # Reef: no Light sensor even if a payload carries it.
        device.readings["light"] = api.Reading("light", curr=50.0)
        _c, added, _s, _i = self._spectrum_entities(
            device, self._reading()
        )
        keys = {
            getattr(e, "entity_description", None).key
            for e in added
            if getattr(e, "entity_description", None) is not None
        }
        self.assertNotIn("light", keys)
        self.assertIn("par", keys)
        # Home: Light yes, PAR never; spectrum Lux only — a
        # PAR point is never shown (entities hidden/unavail).
        home = api.SeneyeDevice(
            device_id="2", description="Home Tank", type_code="1",
            last_experiment=datetime.now(timezone.utc),
            readings={
                "light": api.Reading("light", curr=50.0),
                "lux": api.Reading("lux", curr=900.0),
                "par": api.Reading("par", curr=42.0),
            },
        )
        _c, added, spectrum, images = self._spectrum_entities(
            home, self._reading()  # PAR source
        )
        keys = {
            getattr(e, "entity_description", None).key
            for e in added
            if getattr(e, "entity_description", None) is not None
        }
        self.assertIn("light", keys)
        self.assertNotIn("par", keys)
        self.assertTrue(all(
            not e.available for e in spectrum.values()))
        self.assertFalse(any(
            k.startswith("lux_") for k in spectrum))
        self.assertTrue(all(not i.available for i in images))
        lux = web_mod.SpectrumReading(
            red=20, green=40, blue=60, source="lux",
            measured_at=datetime.now(timezone.utc),
        )
        _c, _a, spectrum, images = self._spectrum_entities(
            home, lux
        )
        self.assertEqual(len(spectrum), 3)
        self.assertEqual(images[0]._attr_name, "RAW Spectrum (Lux)")

    def test_current_model_gate_after_type_known_or_changes(self):
        # Simulated: entities created while the type was
        # unknown (full standard set), then the type becomes
        # known/changes. Availability follows the current
        # model, so no metric leaks across models even with
        # foreign readings / a cached spectrum point present.
        device = api.SeneyeDevice(
            device_id="1",
            description="Tank",
            type_code="",
            last_experiment=datetime.now(timezone.utc),
            readings={
                key: api.Reading(key, curr=10.0)
                for key in (
                    "temperature", "light", "par", "pur",
                    "lux", "kelvin",
                )
            },
        )
        reading = self._reading()
        reading.lux_reading = web_mod.SpectrumReading(
            red=20, green=40, blue=60, source="lux",
            measured_at=datetime.now(timezone.utc),
        )
        coordinator, added, spectrum, images = (
            self._spectrum_entities(device, reading)
        )
        readings = {
            e.entity_description.key: e
            for e in added
            if isinstance(e, sensor_mod.SeneyeReadingSensor)
        }
        status = next(
            e for e in added
            if isinstance(e, sensor_mod.SeneyeStatusSensor)
        )
        primary_image = next(i for i in images if not i._lux)
        lux_image = next(i for i in images if i._lux)
        # Unknown type: no filter.
        for key in ("light", "par", "pur", "lux", "kelvin"):
            self.assertTrue(readings[key].available, key)
        self.assertTrue(spectrum["lux_light_red"].available)
        self.assertTrue(primary_image.available)
        self.assertTrue(lux_image.available)
        reported = status.extra_state_attributes[
            "reported_readings"]
        self.assertTrue(
            {"light", "par", "pur", "lux_light_red"}
            <= set(reported))
        # Known Reef: no Light, no distinct Lux set (created
        # while unknown, now unavailable; registry cleanup
        # removes it at next setup), everything else stays.
        device.type_code = "3"
        self.assertFalse(readings["light"].available)
        for key in ("par", "pur", "lux", "kelvin"):
            self.assertTrue(readings[key].available, key)
        self.assertFalse(spectrum["lux_light_red"].available)
        self.assertFalse(lux_image.available)
        self.assertTrue(primary_image.available)
        for key in ("light", "lux_light_red"):
            self.assertNotIn(
                key,
                status.extra_state_attributes[
                    "reported_readings"])
        # Changed to Home: no PAR/PUR/distinct Lux, and the
        # PAR primary spectrum/image go unavailable; Light
        # and reported Lux/Kelvin stay.
        device.type_code = "1"
        for key in ("par", "pur"):
            self.assertFalse(readings[key].available, key)
        for key in ("light", "lux", "kelvin"):
            self.assertTrue(readings[key].available, key)
        self.assertFalse(spectrum["light_red"].available)
        self.assertFalse(spectrum["lux_light_red"].available)
        self.assertFalse(primary_image.available)
        self.assertFalse(lux_image.available)
        self.assertIsNone(
            asyncio.run(lux_image.async_image()))
        reported = status.extra_state_attributes[
            "reported_readings"]
        for key in ("par", "pur", "lux_light_red"):
            self.assertNotIn(key, reported)
        self.assertTrue(
            {"light", "lux", "kelvin"} <= set(reported))
        # A Lux primary point is the Home spectrum; the
        # distinct set stays unavailable beside it.
        reading.source = "lux"
        coordinator.spectrum = {"1": reading}
        self.assertTrue(spectrum["light_red"].available)
        self.assertTrue(primary_image.available)
        self.assertFalse(spectrum["lux_light_red"].available)
        self.assertFalse(lux_image.available)

    def test_coordinator_prunes_ineligible_spectrum(self):
        entry = FakeEntry()
        coordinator = self._coordinator(entry)
        device = self._device()
        coordinator.spectrum = {"1": self._reading()}

        async def run():
            # Tank disconnects: old RGB cleared on the poll,
            # even though no spectrum fetch is due.
            device.disconnected = True
            coordinator.client.async_fetch_devices = (
                lambda: _async_value([device])
            )
            await coordinator._async_update_data()
            self.assertEqual(coordinator.spectrum, {})
            # Tank loses light readings: cleared the same way.
            device.disconnected = None
            del device.readings["par"], device.readings["lux"]
            coordinator.spectrum = {"1": self._reading()}
            await coordinator._async_update_data()
            self.assertEqual(coordinator.spectrum, {})

        async def _async_value(value):
            return value

        asyncio.run(run())

    def test_dashboard_lux_spectrum_cards(self):
        entities = {
            key: f"sensor.reef_{key}"
            for key in dashboard_mod.READING_TITLES
        }
        entities.update({
            "status": "sensor.reef_status",
            "spectrum_curve": "image.reef_spectrum",
            "lux_spectrum_curve": "image.reef_lux_spectrum",
        })
        for key in (
            dashboard_mod.SPECTRUM_KEYS
            + dashboard_mod.LUX_SPECTRUM_KEYS
        ):
            entities[key] = f"sensor.reef_{key}"
        big = dashboard_mod.DashboardSettings.from_options(
            {"dashboard_big_spectrum": "on"}
        )
        config = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1",
            [{"name": "Reef", "entities": entities,
              "spectrum_source": "par"}], big,
        )
        cards = view_cards(config["views"][0])
        titles = [
            c.get("title") or c.get("name") for c in cards
        ]
        # One spectrum only in the big-spectrum stack near
        # the top, under the same spectrum tick: the primary
        # curve picture and its RGB history, no duplicate
        # Lux graph even though both widgets supplied data.
        stack = next(
            c for c in cards if c["type"] == "vertical-stack"
            and any(
                sub["type"] == "picture-entity"
                for sub in c["cards"]
            )
        )
        self.assertEqual(
            [
                sub.get("name") for sub in stack["cards"]
                if sub["type"] == "picture-entity"
            ],
            ["RAW Spectrum (PAR)"],
        )
        self.assertEqual(
            titles.count("RAW Spectrum (PAR) RGB"), 1)
        self.assertEqual(titles.count("RAW Spectrum (Lux) RGB"), 0)
        # Both sensor sets remain available.
        for key in dashboard_mod.LUX_SPECTRUM_KEYS:
            self.assertIn(key, entities)
        self.assertIn("lux_spectrum_curve", entities)
        # Lux-only (no primary spectrum entities): the Lux
        # graph is the one shown.
        lux_only = {
            key: value for key, value in entities.items()
            if key not in dashboard_mod.SPECTRUM_KEYS
            and key != "spectrum_curve"
        }
        config = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1",
            [{"name": "Reef", "entities": lux_only}], big,
        )
        cards = view_cards(config["views"][0])
        titles = [
            c.get("title") or c.get("name") for c in cards
        ]
        self.assertEqual(titles.count("RAW Spectrum (Lux) RGB"), 1)
        self.assertEqual(titles.count("RAW Spectrum RGB"), 0)
        self.assertIn("image.reef_lux_spectrum", str(cards))
        # Spectrum tick off hides Lux cards too.
        settings = dashboard_mod.DashboardSettings.from_options(
            {
                "dashboard_big_spectrum": "on",
                "dashboard_cards": [
                    k for k in const.DASHBOARD_CARD_KEYS
                    if k != "spectrum"
                ],
            }
        )
        config = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1",
            [{"name": "Reef", "entities": entities}], settings,
        )
        self.assertNotIn(
            "lux_spectrum", str(view_cards(config["views"][0]))
        )

    def test_dashboard_spectrum_cards(self):
        entities = {
            key: f"sensor.reef_6_foot_{key}"
            for key in dashboard_mod.READING_TITLES
        }
        entities.update(
            {
                "light_red": "sensor.reef_6_foot_light_red",
                "light_green": "sensor.reef_6_foot_light_green",
                "light_blue": "sensor.reef_6_foot_light_blue",
                "spectrum_curve": "image.reef_6_foot_light_spectrum",
            }
        )
        devices = [{"name": "Reef 6 Foot", "entities": entities}]
        for form in ("seneye", "grouped"):
            config = dashboard_mod.build_dashboard_config(
                form, "entry-1", devices,
                dashboard_mod.DashboardSettings.from_options(
                    {"dashboard_big_spectrum": "on"}
                ),
            )
            cards = [
                card
                for view in config["views"]
                for card in view_cards(view)
            ]
            picture = [
                sub
                for c in cards
                for sub in (
                    c["cards"]
                    if c["type"] == "vertical-stack"
                    else [c]
                )
                if sub["type"] == "picture-entity"
            ]
            self.assertEqual(len(picture), 1, form)
            self.assertEqual(
                picture[0]["entity"],
                "image.reef_6_foot_light_spectrum",
            )
            # Big spectrum on: RGB history once.
            rgb = [
                c for c in cards
                if c.get("title") == "RAW Spectrum RGB"
            ]
            self.assertEqual(len(rgb), 1, form)
        # Without spectrum entities: honest note card with
        # the reason, rest intact — never silently absent.
        plain = [{
            "name": "Reef 6 Foot",
            "entities": {
                key: f"sensor.reef_6_foot_{key}"
                for key in dashboard_mod.READING_TITLES
            },
        }]
        config = dashboard_mod.build_dashboard_config(
            "seneye", "entry-1", plain
        )
        self.assertEqual(len(view_cards(config["views"][0])), 10)
        self.assertIn(
            "No spectrum data yet",
            str(view_cards(config["views"][0])),
        )


class TrimTests(unittest.TestCase):
    """v0.5.12 trim: backup/restore, device triggers gone.

    Simulated only: fake hass/storage, no live account.
    """

    def test_legacy_backup_purged_on_setup(self):
        hass = FakeHass()
        hass.data["_test_store_seneye.settings_backup"] = {
            "snapshots": {"x": {"data": {"email": "a@b.example"}}}
        }
        self.assertTrue(asyncio.run(pkg.async_setup(hass, {})))
        self.assertNotIn(
            "_test_store_seneye.settings_backup", hass.data
        )
        # Idempotent: purging absent storage is a no-op.
        self.assertTrue(asyncio.run(pkg.async_setup(hass, {})))

    def test_purge_failure_does_not_break_setup(self):
        class BoomStore:
            def __init__(self, hass, version, key):
                self.key = key

            async def async_remove(self):
                raise OSError("storage is read-only")

        original = pkg.Store
        pkg.Store = BoomStore
        try:
            hass = FakeHass()
            with self.assertLogs(pkg._LOGGER, level="WARNING"):
                self.assertTrue(
                    asyncio.run(pkg.async_setup(hass, {}))
                )
            # Entry setup carries on too.
            captured = {}

            class FakeCoordinator:
                def __init__(self, hass, entry, client, poll, **kw):
                    captured["entry"] = entry

                async def async_config_entry_first_refresh(self):
                    pass

                async def async_close(self):
                    pass

            original_coordinator = pkg.SeneyeCoordinator
            pkg.SeneyeCoordinator = FakeCoordinator
            try:
                entry = FakeEntry()
                hass = FakeHass([entry])
                with self.assertLogs(pkg._LOGGER, level="WARNING"):
                    self.assertTrue(asyncio.run(
                        pkg.async_setup_entry(hass, entry)
                    ))
            finally:
                pkg.SeneyeCoordinator = original_coordinator
            self.assertIs(captured["entry"], entry)
        finally:
            pkg.Store = original

    def test_backup_and_trigger_system_gone(self):
        for name in ("backup.py", "device_trigger.py",
                     "services.yaml"):
            self.assertFalse((COMPONENT / name).exists(), name)
        strings = json.loads(
            (COMPONENT / "strings.json").read_text()
        )
        self.assertNotIn("services", strings)
        self.assertNotIn("device_automation", strings)
        self.assertFalse(hasattr(
            const, "SERVICE_CLEAR_SETTINGS_BACKUP"
        ))
        flow = config_flow.SeneyeConfigFlow()
        for step in ("async_step_restore",
                     "async_step_restore_menu",
                     "async_step_clear_backup"):
            self.assertFalse(hasattr(flow, step), step)
        # Setup registers no service.
        registered = []

        class FakeServices:
            def has_service(self, domain, service):
                return False

            def async_register(self, domain, service, handler):
                registered.append((domain, service))

        hass = FakeHass()
        hass.services = FakeServices()
        self.assertTrue(asyncio.run(pkg.async_setup(hass, {})))
        self.assertEqual(registered, [])

    def test_config_flow_offers_no_restore(self):
        # Even with a legacy backup still in storage (purge
        # has not run yet), setup is the plain login form.
        flow = config_flow.SeneyeConfigFlow()
        hass = FakeHass()
        hass.data["_test_store_seneye.settings_backup"] = {
            "snapshots": {"x": {"data": {"email": "a@b.example"}}}
        }
        flow.hass = hass
        result = asyncio.run(flow.async_step_user(None))
        self.assertEqual(result["type"], "form")
        self.assertEqual(result["step_id"], "user")

    def test_options_listener_dashboard_vs_reload(self):
        hass = FakeHass()
        entry = FakeEntry(options={
            "dashboard_form": "compact",
            "graph_ranges": "reef",
            "graph_ranges_confirmed": True,
        })
        coordinator = types.SimpleNamespace(
            options_snapshot={
                "dashboard_form": "card",
                "graph_ranges": "reef",
                "graph_ranges_confirmed": True,
            },
            range_values={("1", "temperature_safe_min"): 25.5},
        )
        entry.runtime_data = coordinator
        asyncio.run(pkg._async_update_listener(hass, entry))
        # Dashboard-only: no reload, no backup written.
        self.assertEqual(hass.config_entries.reloads, [])
        self.assertNotIn(
            "_test_store_seneye.settings_backup", hass.data
        )
        # Reload option: entry reloads.
        entry.options = {
            **entry.options, "poll_interval_minutes": 9,
        }
        asyncio.run(pkg._async_update_listener(hass, entry))
        self.assertEqual(hass.config_entries.reloads, ["entry-1"])

    def test_generic_pur_reading_surfaces_plainly(self):
        # No PUR special case: if a payload ever reports it,
        # the generic fallback surfaces it as a plain
        # reading with no invented unit.
        description = sensor_mod._generic_description("pur")
        self.assertEqual(description.key, "pur")
        self.assertEqual(description.name, "Pur")
        self.assertIsNone(
            description.native_unit_of_measurement
        )



class ReauditGroupCTests(unittest.TestCase):
    """Re-audit C regressions (simulated, no HA/hardware)."""

    def setUp(self):
        config_flow._ACCOUNT_RESERVATIONS.clear()
        self._validate = config_flow._async_validate

    def tearDown(self):
        config_flow._async_validate = self._validate
        config_flow._ACCOUNT_RESERVATIONS.clear()


    def test_unique_id_legacy_kept_v2_when_ambiguous(self):
        # Unambiguous: exact legacy ids, no migration.
        self.assertEqual(
            const.entity_unique_id("abc123", "42", "slide_days_left"),
            "abc123_42_slide_days_left",
        )
        self.assertEqual(
            const.device_identifier("abc123", "42"), "abc123_42"
        )
        self.assertEqual(
            const.parse_entity_unique_id(
                "abc123_42_slide_days_left", "abc123"
            ),
            ("abc123", "42", "slide_days_left"),
        )
        # Ambiguous components: length-prefixed, collision-free.
        a = const.entity_unique_id("id", "1", "x_y")
        b = const.entity_unique_id("id", "1_x", "y")
        self.assertNotEqual(a, b)
        self.assertEqual(
            const.parse_entity_unique_id(b), ("id", "1_x", "y")
        )
        c = const.entity_unique_id("a_b", "1", "temperature")
        d = const.entity_unique_id("a", "b_1", "temperature")
        self.assertNotEqual(c, d)
        self.assertEqual(
            const.parse_device_identifier(
                const.device_identifier("a_b", "1_x")
            ),
            ("a_b", "1_x"),
        )
        # Exact device component: tank 1 never parses as 1_x.
        self.assertEqual(
            const.parse_entity_unique_id(
                "abc_1_temperature", "abc"
            )[1],
            "1",
        )
        self.assertIsNone(
            const.parse_device_identifier("abc_1_x", "abc")
        )
        self.assertIsNone(
            const.parse_entity_unique_id("v2:9:short:1:1:x")
        )

    def test_unique_id_legacy_v2_collision_free(self):
        # Re-audit2 3 (simulated): the v2 encoding of
        # ("a_b", "c") must not collide with the legacy
        # join of ("v2:3:a", "b:1:c"). Legacy form is only
        # for a safe charset (no colon / underscore / etc),
        # so a legacy string can never look like v2.
        probe_a = const.device_identifier("a_b", "c")
        probe_b = const.device_identifier("v2:3:a", "b:1:c")
        self.assertNotEqual(probe_a, probe_b)
        self.assertEqual(
            const.parse_device_identifier(probe_a), ("a_b", "c")
        )
        self.assertEqual(
            const.parse_device_identifier(probe_b),
            ("v2:3:a", "b:1:c"),
        )
        entity_a = const.entity_unique_id(
            "a_b", "c", "temperature"
        )
        entity_b = const.entity_unique_id(
            "v2:3:a", "b:1:c", "temperature"
        )
        self.assertNotEqual(entity_a, entity_b)
        self.assertEqual(
            const.parse_entity_unique_id(entity_a),
            ("a_b", "c", "temperature"),
        )
        self.assertEqual(
            const.parse_entity_unique_id(entity_b),
            ("v2:3:a", "b:1:c", "temperature"),
        )
        # Safe legacy ids are untouched (uuid/hash/entry-
        # fallback identity, numeric device): no migration.
        self.assertEqual(
            const.device_identifier("entry-abc123", "42"),
            "entry-abc123_42",
        )
        self.assertNotIn(
            ":", const.device_identifier("abc123", "42")
        )
        # Collision-free + round-trip over tricky components.
        identities = [
            "a_b", "v2:3:a", "a", "v2", "v2:", "a:b", "a-b",
            "ab", "a_b_c", "", "entry-1", "a.b", "a/b", "a b",
            "abc123",
        ]
        device_ids = [
            "c", "b:1:c", "1", "1_x", "x", "42", "", "a:b",
            "a-b", "4.2",
        ]
        encoded = {}
        for identity in identities:
            for device_id in device_ids:
                value = const.device_identifier(identity, device_id)
                self.assertNotIn(
                    value, encoded,
                    f"{value!r} collides: {encoded.get(value)} "
                    f"vs {(identity, device_id)}",
                )
                encoded[value] = (identity, device_id)
                self.assertEqual(
                    const.parse_device_identifier(value, identity),
                    (identity, device_id),
                )
                # Legacy form never contains a colon, so it
                # can never be mistaken for (or equal) v2.
                if not value.startswith("v2:"):
                    self.assertNotIn(":", value)
        entity_encoded = {}
        for identity in identities:
            for device_id in device_ids:
                for key in ("temperature", "x_y", "y", "a:b"):
                    value = const.entity_unique_id(
                        identity, device_id, key
                    )
                    self.assertNotIn(value, entity_encoded)
                    entity_encoded[value] = (
                        identity, device_id, key
                    )
                    self.assertEqual(
                        const.parse_entity_unique_id(
                            value, identity
                        ),
                        (identity, device_id, key),
                    )

    def test_takeover_never_steals_active_create(self):
        token = config_flow._reserve_account("a@b.example")
        self.assertIsNotNone(token)
        self.assertIsNone(
            config_flow._reserve_account(
                "a@b.example", takeover=True, kind="existing"
            )
        )
        self.assertTrue(
            config_flow._owns_reservation("a@b.example", token)
        )
        # Committed (bridging) reservation may be taken over.
        config_flow._mark_reservation_committed(
            "a@b.example", token
        )
        token2 = config_flow._reserve_account(
            "a@b.example", takeover=True, kind="existing"
        )
        self.assertIsNotNone(token2)
        self.assertFalse(
            config_flow._owns_reservation("a@b.example", token)
        )

    def test_validation_extends_reservation(self):
        async def slow_validate(hass, email, password):
            await asyncio.sleep(0.1)
            return 1, None

        config_flow._async_validate = slow_validate
        original = config_flow._RESERVATION_REFRESH_SECONDS
        config_flow._RESERVATION_REFRESH_SECONDS = 0.005
        try:
            token = config_flow._reserve_account("a@b.example")
            # Shrink expiry so only extension keeps ownership.
            config_flow._ACCOUNT_RESERVATIONS["a@b.example"] = (
                config_flow.time.monotonic() + 0.02,
                token,
                "create",
            )
            result = asyncio.run(
                config_flow._async_validate_reserved(
                    None, "a@b.example", "pw", token
                )
            )
        finally:
            config_flow._RESERVATION_REFRESH_SECONDS = original
        self.assertEqual(result, (1, None))
        self.assertTrue(
            config_flow._owns_reservation("a@b.example", token)
        )
        expiry = config_flow._ACCOUNT_RESERVATIONS[
            "a@b.example"
        ][0]
        self.assertGreater(
            expiry, config_flow.time.monotonic() + 60
        )

    def test_commit_recheck_blocks_duplicate_and_lost_owner(self):
        async def validate(hass, email, password):
            # Another entry appears while validating.
            flow.hass.config_entries.entries.append(
                FakeEntry(email="a@b.example")
            )
            return 1, None

        config_flow._async_validate = validate
        flow = config_flow.SeneyeConfigFlow()
        flow.hass = FakeHass([])
        result = asyncio.run(
            flow.async_step_user(
                {"email": "a@b.example", "password": "hunter2"}
            )
        )
        self.assertEqual(result["reason"], "already_configured")

        async def steal_validate(hass, email, password):
            config_flow._ACCOUNT_RESERVATIONS.clear()
            config_flow._reserve_account("c@d.example")
            return 1, None

        config_flow._async_validate = steal_validate
        flow2 = config_flow.SeneyeConfigFlow()
        flow2.hass = FakeHass([])
        result2 = asyncio.run(
            flow2.async_step_user(
                {"email": "c@d.example", "password": "hunter2"}
            )
        )
        self.assertEqual(result2["reason"], "already_configured")

    def test_options_missing_fields_keep_stored_not_default(self):
        # Partial submit keeps stored picks, never resets
        # them silently to defaults.
        entry = FakeEntry(options={
            "dashboard_graph_hours": 48,
            "dashboard_range_lines": "none",
            "dashboard_theme": "light",
        })
        flow = config_flow.SeneyeConfigFlow.async_get_options_flow(
            entry
        )
        result = asyncio.run(flow.async_step_graphs({}))
        self.assertEqual(result["type"], "create_entry")
        self.assertEqual(
            result["data"]["dashboard_graph_hours"], 48
        )
        self.assertEqual(
            result["data"]["dashboard_range_lines"], "none"
        )
        result = asyncio.run(flow.async_step_card_look({}))
        self.assertEqual(result["data"]["dashboard_theme"], "light")
        self.assertEqual(result["data"]["dashboard_accent"], "")
        # Safety is the exception: missing preset errors,
        # never confirms a stored suggestion by accident.
        result = asyncio.run(flow.async_step_safety({}))
        self.assertEqual(result["type"], "form")
        self.assertIn("graph_ranges", result["errors"])

    def test_espanol_language_pick_accepted(self):
        entry = FakeEntry(options={})
        flow = config_flow.SeneyeConfigFlow.async_get_options_flow(
            entry
        )
        result = asyncio.run(flow.async_step_card_look({
            "dashboard_card_set": "full",
            "dashboard_accent_mode": "auto",
            "dashboard_accent": [38, 166, 154],
            "dashboard_theme": "dark",
            "dashboard_preset": "none",
            "dashboard_language": "Español",
            "dashboard_tile_size": "medium",
            "dashboard_card_look": "tiles",
            "dashboard_layout": "full",
            "dashboard_buttons": True,
            # photo/feed omitted: genuinely optional.
        }))
        self.assertEqual(result["type"], "create_entry")
        self.assertEqual(
            result["data"]["dashboard_language"], "es"
        )


if __name__ == "__main__":
    unittest.main()
