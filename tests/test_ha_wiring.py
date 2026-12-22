"""HA-shaped wiring tests using small stubs (no HA install needed)."""

import asyncio
import copy
import enum
import importlib
import importlib.util
import pathlib
import sys
import types
import unittest
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
COMPONENT = ROOT / "custom_components" / "seneye"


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
        def __init__(self, key, default=None):
            self.key = key
            self.default = default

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

        def async_create_entry(self, title=None, data=None):
            return {"type": "create_entry", "title": title, "data": data}

        def async_show_form(self, step_id=None, data_schema=None, errors=None):
            return {
                "type": "form",
                "step_id": step_id,
                "data_schema": data_schema,
                "errors": errors or {},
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
            return {"type": "form", "step_id": step_id, "errors": errors or {}}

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
        BINARY_SENSOR = "binary_sensor"
        SWITCH = "switch"
        TEXT = "text"

    class UnitOfTemperature(enum.Enum):
        CELSIUS = "°C"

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
    _module(
        "homeassistant.helpers.aiohttp_client",
        async_get_clientsession=lambda hass: object(),
    )

    class _Selector:
        def __init__(self, config=None):
            self.config = config

    class _SelectorConfig:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

    class NumberSelectorMode(enum.Enum):
        BOX = "box"

    class SelectSelectorMode(enum.Enum):
        DROPDOWN = "dropdown"

    class TextSelectorType(enum.Enum):
        EMAIL = "email"
        PASSWORD = "password"

    _module(
        "homeassistant.helpers.selector",
        NumberSelector=_Selector,
        NumberSelectorConfig=_SelectorConfig,
        NumberSelectorMode=NumberSelectorMode,
        SelectSelector=_Selector,
        SelectSelectorConfig=_SelectorConfig,
        SelectSelectorMode=SelectSelectorMode,
        TextSelector=_Selector,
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
        entity_category: object = None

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

    class TextMode(enum.Enum):
        TEXT = "text"
        PASSWORD = "password"  # noqa: S105 - stub enum value

    _module(
        "homeassistant.components.text",
        TextEntity=object,
        TextMode=TextMode,
    )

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
sensor_mod = importlib.import_module("seneye_pkg.sensor")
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
        if changed and entry.update_listener:
            coroutine = entry.update_listener(None, entry)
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
        entry.runtime_data = object()
        entry.update_listener = lambda hass, entry: asyncio.sleep(0)
        flow = config_flow.SeneyeConfigFlow()
        flow.hass = FakeHass([entry])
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
        self.assertEqual(flow.hass.config_entries.reloads, [])

    def test_reauth_reload_once_loaded_and_failed(self):
        async def validate(hass, email, password):
            return 1, None

        config_flow._async_validate = validate
        for state, listener_reloads, explicit in (
            (ConfigEntryState.LOADED, 1, []),
            (ConfigEntryState.SETUP_ERROR, 0, ["entry-1"]),
        ):
            entry = FakeEntry(state=state)
            if state is ConfigEntryState.LOADED:
                entry.runtime_data = object()
                entry.update_listener = lambda hass, entry: asyncio.sleep(0)
            flow = config_flow.SeneyeConfigFlow()
            flow.hass = FakeHass([entry])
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
            def __init__(self, hass, entry, client, poll_minutes):
                captured["entry"] = entry
                captured["poll_minutes"] = poll_minutes

            async def async_config_entry_first_refresh(self):
                captured["refreshed"] = True

        original = pkg.SeneyeCoordinator
        pkg.SeneyeCoordinator = FakeCoordinator
        try:
            entry = FakeEntry(options={"poll_interval_minutes": "bad"})
            hass = FakeHass([entry])
            self.assertTrue(asyncio.run(pkg.async_setup_entry(hass, entry)))
        finally:
            pkg.SeneyeCoordinator = original
        self.assertEqual(captured["poll_minutes"], 5)
        self.assertIsInstance(entry.runtime_data, FakeCoordinator)
        self.assertEqual(hass.data, {})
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
            flow.async_step_init({"nh4_unit": "ppm"})
        )
        self.assertEqual(created["data"]["nh4_unit"], "ppm")
        created = asyncio.run(
            flow.async_step_init({"nh4_unit": "bad"})
        )
        self.assertEqual(created["data"]["nh4_unit"], "ppb")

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
        self.assertGreater(coordinator.update_interval, timedelta(minutes=5))
        self.assertEqual(coordinator.consecutive_failures, 1)

    def test_stale_and_slide_zero_readings_unavailable(self):
        now = datetime.now(timezone.utc)
        stale = api.SeneyeDevice(
            device_id="1",
            description="Tank",
            type_code="1",
            last_experiment=now - timedelta(hours=3),
            readings={"temperature": api.Reading("temperature", curr=25.0)},
        )
        slide_zero = api.SeneyeDevice(
            device_id="2",
            description="Tank",
            type_code="1",
            last_experiment=now,
            slide_days_left_reported=0,
            readings={"ph": api.Reading("ph", curr=8.0)},
        )
        entry = FakeEntry()
        for device, key in ((stale, "temperature"), (slide_zero, "ph")):
            coordinator = types.SimpleNamespace(
                data={device.device_id: device},
                last_update_success=True,
            )
            description = next(
                item
                for item in sensor_mod.READING_DESCRIPTIONS
                if item.key == key
            )
            entity = sensor_mod.SeneyeReadingSensor(
                coordinator, entry, device.device_id, description
            )
            self.assertFalse(entity.available)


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
        self.assertEqual(result["type"], "form")
        created = asyncio.run(
            flow.async_step_init({"poll_interval_minutes": 999})
        )
        self.assertEqual(created["data"]["poll_interval_minutes"], 30)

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
            def __init__(self, hass, entry, client, poll_minutes):
                pass

            async def async_config_entry_first_refresh(self):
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

    def make(self, maintenance_active=False):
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
        return coordinator, entry, device, calls

    def test_maintenance_no_post_when_already_desired(self):
        coordinator, _entry, _device, calls = self.make(True)
        result = asyncio.run(coordinator.async_set_maintenance("555", True))
        self.assertTrue(result.active)
        self.assertEqual(calls, [])

    def test_maintenance_toggle_updates_device(self):
        coordinator, _entry, device, calls = self.make(False)
        result = asyncio.run(coordinator.async_set_maintenance("555", True))
        self.assertTrue(result.active)
        self.assertTrue(device.maintenance_active)
        self.assertEqual(calls, [("toggle", "555")])

    def test_maintenance_unknown_state_refuses_toggle(self):
        coordinator, _entry, _device, calls = self.make(None)
        with self.assertRaises(api.SeneyeWriteError):
            asyncio.run(coordinator.async_set_maintenance("555", True))
        self.assertEqual(calls, [])

    def test_slide_activation_updates_device(self):
        coordinator, _entry, device, calls = self.make(False)
        asyncio.run(coordinator.async_activate_slide("555", "CODE123"))
        self.assertEqual(device.slide_serial, "newserial")
        self.assertFalse(device.wrong_slide)
        self.assertEqual(calls, [("slide", "555", "CODE123")])

    def test_switch_and_text_entities(self):
        coordinator, entry, _device, calls = self.make(False)
        switch = switch_mod.SeneyeMaintenanceSwitch(coordinator, entry, "555")
        switch.async_write_ha_state = lambda: None
        self.assertFalse(switch.is_on)
        asyncio.run(switch.async_turn_on())
        self.assertTrue(switch.is_on)

        text = text_mod.SeneyeSlideCodeText(coordinator, entry, "555")
        text.async_write_ha_state = lambda: None
        self.assertIsNone(text.native_value)
        asyncio.run(text.async_set_value("CODE123"))
        self.assertIn(("slide", "555", "CODE123"), calls)


if __name__ == "__main__":
    unittest.main()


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
            + list(dashboard_mod.PROBLEM_KEYS),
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
        cards = seneye["views"][0]["cards"]
        self.assertEqual(len(cards), 9)
        self.assertTrue(all(
            c["type"] == "history-graph" and c["hours_to_show"] == 24
            for c in cards
        ))
        self.assertTrue(dashboard_mod._is_managed(seneye, "entry-1"))
        edited = copy.deepcopy(seneye)
        edited["title"] = "Mine now"
        self.assertFalse(dashboard_mod._is_managed(edited, "entry-1"))

        compact = dashboard_mod.build_dashboard_config(
            "compact", "entry-1", devices
        )
        grid = compact["views"][0]["cards"][0]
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
            c["type"] for v in grouped["views"] for c in v["cards"]
        }
        self.assertEqual(types_seen, {"history-graph", "statistics-graph"})

    def test_options_flow_saves_dashboard_form(self):
        entry = FakeEntry(options={})
        flow = config_flow.SeneyeConfigFlow.async_get_options_flow(entry)
        created = asyncio.run(
            flow.async_step_init({"dashboard_form": "compact"})
        )
        self.assertEqual(created["data"]["dashboard_form"], "compact")
        created = asyncio.run(
            flow.async_step_init({"dashboard_form": "bad"})
        )
        self.assertEqual(created["data"]["dashboard_form"], "seneye")
        self.assertEqual(const.validate_dashboard_form(None), "seneye")
        self.assertEqual(const.validate_dashboard_form("none"), "none")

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
        # Dashboard exists, no config ever saved (interrupted first
        # save): sync repairs it instead of getting stuck.
        dashboards = {
            "seneye-entry-1": _FakeDashboard(missing_config=True)
        }
        collection = _FakeCollection(dashboards)
        collection.items = [
            {"id": "dash-1", "url_path": "seneye-entry-1"}
        ]
        hass = self._hass_with_lovelace(dashboards, collection)
        entry = FakeEntry(options={"dashboard_form": "compact"})
        self.assertTrue(asyncio.run(dashboard_mod.async_sync_dashboard(
            hass, entry, self._coordinator()
        )))
        saved = dashboards["seneye-entry-1"].config
        self.assertEqual(saved["seneye_managed"]["form"], "compact")
        self.assertEqual(collection.created, [])

        # Same empty dashboard with form "none": deleted, not stuck.
        dashboards = {
            "seneye-entry-1": _FakeDashboard(missing_config=True)
        }
        collection = _FakeCollection(dashboards)
        collection.items = [
            {"id": "dash-1", "url_path": "seneye-entry-1"}
        ]
        hass = self._hass_with_lovelace(dashboards, collection)
        entry = FakeEntry(options={"dashboard_form": "none"})
        self.assertTrue(asyncio.run(dashboard_mod.async_sync_dashboard(
            hass, entry, self._coordinator()
        )))
        self.assertEqual(collection.deleted, ["dash-1"])
        self.assertNotIn("seneye-entry-1", dashboards)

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
