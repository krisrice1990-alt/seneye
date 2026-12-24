"""Backend/dashboard audit batch regressions (simulated)."""

import asyncio
import importlib
import sys
import types
import unittest
from datetime import datetime, timedelta, timezone

import test_ha_wiring as wiring

api = wiring.api
const = wiring.const
dashboard_mod = wiring.dashboard_mod
number_mod = wiring.number_mod
pkg = wiring.pkg
sensor_mod = wiring.sensor_mod
web_mod = wiring.web_mod
entity_mod = importlib.import_module("seneye_pkg.entity")
ranges_mod = importlib.import_module("seneye_pkg.ranges")
FakeEntry = wiring.FakeEntry
FakeHass = wiring.FakeHass


def _device(type_code="3", readings=None, **kwargs):
    kwargs.setdefault(
        "last_experiment", datetime.now(timezone.utc)
    )
    return api.SeneyeDevice(
        device_id="1",
        description="Tank",
        type_code=type_code,
        readings=readings or {},
        **kwargs,
    )


def _coordinator(device, **kwargs):
    base = dict(
        data={"1": device},
        last_update_success=True,
        range_values={},
        spectrum={},
        spectrum_enabled=True,
        spectrum_status=lambda device_id: "ok",
        async_add_listener=lambda callback: lambda: None,
        async_update_listeners=lambda: None,
    )
    base.update(kwargs)
    return types.SimpleNamespace(**base)


class DashboardFreezeTests(unittest.TestCase):
    def setUp(self):
        self._entity_id = dashboard_mod._entity_id

    def tearDown(self):
        dashboard_mod._entity_id = self._entity_id

    def _devices(self, entry, coordinator, missing_par_limits=False):
        # Every entity resolves except distinct-Lux and PAR
        # limit lines: the ones that are never created for
        # these models.
        def fake(_hass, domain, unique_id):
            if "lux_light_" in unique_id:
                return None
            if "lux_spectrum_curve" in unique_id:
                return None
            if missing_par_limits and "_par_safe_" in unique_id:
                return None
            return f"{domain}.tank_{unique_id.rsplit('_', 1)[-1]}"

        dashboard_mod._entity_id = fake
        settings = dashboard_mod.DashboardSettings.from_options(
            entry.options
        )
        return dashboard_mod._devices_with_entities(
            FakeHass([entry]), entry, coordinator, settings
        )

    def test_reef_par_plus_lux_does_not_wait_for_duplicate_lux(self):
        readings = {
            key: api.Reading(key, curr=1.0)
            for key in ("temperature", "ph", "nh3", "nh4", "o2",
                        "lux", "par", "kelvin")
        }
        device = _device("3", readings)
        lux = web_mod.SpectrumReading(
            red=10, green=20, blue=30, source="lux",
            measured_at=datetime.now(timezone.utc),
        )
        par = web_mod.SpectrumReading(
            red=50, green=85, blue=100, source="par",
            measured_at=datetime.now(timezone.utc),
            lux_reading=lux,
        )
        coordinator = _coordinator(device, spectrum={"1": par})
        devices = self._devices(FakeEntry(), coordinator)
        self.assertIsNotNone(devices)
        self.assertNotIn(
            "lux_light_red", devices[0]["entities"]
        )

    def test_home_stray_par_does_not_wait_for_par_limits(self):
        readings = {
            key: api.Reading(key, curr=1.0)
            for key in ("temperature", "ph", "nh3", "nh4", "o2",
                        "light", "par")
        }
        device = _device("1", readings)
        entry = FakeEntry(options={"graph_ranges": "freshwater"})
        devices = self._devices(
            entry, _coordinator(device),
            missing_par_limits=True,
        )
        self.assertIsNotNone(devices)
        self.assertNotIn("par", devices[0]["entities"])
        self.assertNotIn(
            "par_safe_min", devices[0]["entities"]
        )


class ReauthReloadTests(unittest.TestCase):
    def test_password_change_on_loaded_entry_reloads(self):
        entry = FakeEntry()
        coordinator = types.SimpleNamespace(
            options_snapshot=dict(entry.options),
            data_snapshot=dict(entry.data),
        )
        entry.runtime_data = coordinator
        hass = FakeHass([entry])
        entry.data = {**entry.data, "password": "newpass"}
        asyncio.run(pkg._async_update_listener(hass, entry))
        self.assertEqual(hass.config_entries.reloads, ["entry-1"])

    def test_dashboard_only_option_still_no_reload(self):
        entry = FakeEntry(options={"dashboard_form": "compact"})
        coordinator = types.SimpleNamespace(
            options_snapshot={"dashboard_form": "card"},
            data_snapshot=dict(entry.data),
        )
        entry.runtime_data = coordinator
        hass = FakeHass([entry])
        asyncio.run(pkg._async_update_listener(hass, entry))
        self.assertEqual(hass.config_entries.reloads, [])


class TemperatureUnitTests(unittest.TestCase):
    def _build(self, options):
        device = _device("3", {
            "temperature": api.Reading(
                "temperature", curr=25.0, avg=24.0
            ),
        })
        coordinator = _coordinator(device)
        entry = FakeEntry(options=options)
        entry.runtime_data = coordinator
        added = []
        asyncio.run(sensor_mod.async_setup_entry(
            FakeHass([entry]), entry, added.extend
        ))
        numbers = []
        asyncio.run(number_mod.async_setup_entry(
            FakeHass([entry]), entry, numbers.extend
        ))
        return coordinator, added, numbers

    def test_fahrenheit_single_conversion_everywhere(self):
        coordinator, added, numbers = self._build(
            {"temperature_unit": "°F"}
        )
        temp = next(
            e for e in added
            if getattr(e, "entity_description", None)
            and e.entity_description.key == "temperature"
        )
        # Native Celsius, suggested Fahrenheit: HA converts
        # 25 C to 77 F exactly once.
        self.assertEqual(temp.native_value, 25.0)
        self.assertEqual(
            temp.entity_description
            .native_unit_of_measurement.value, "°C"
        )
        self.assertEqual(
            temp.entity_description
            .suggested_unit_of_measurement.value, "°F"
        )
        # Attributes are not converted by HA: avg follows
        # the displayed unit (24 C = 75.2 F).
        self.assertAlmostEqual(
            temp.extra_state_attributes["avg"], 75.2
        )
        line = next(
            e for e in added
            if getattr(e, "entity_description", None)
            and e.entity_description.key
            == "temperature_safe_min"
        )
        self.assertEqual(line.native_value, 24.0)
        number = next(
            e for e in numbers if e._line_key
            == "temperature_safe_min"
        )
        self.assertEqual(number.native_value, 24.0)
        self.assertEqual(
            number._attr_device_class.value, "temperature"
        )
        self.assertEqual(
            number._attr_suggested_unit_of_measurement.value,
            "°F",
        )
        self.assertEqual(number._attr_native_min_value, 0.0)
        self.assertEqual(number._attr_native_max_value, 40.0)
        # HA hands the set value back in native Celsius;
        # stored limit stays canonical.
        number.async_write_ha_state = lambda: None
        asyncio.run(number.async_set_native_value(25.5))
        self.assertEqual(
            coordinator.range_values[
                ("1", "temperature_safe_min")
            ],
            25.5,
        )


class CompletenessTests(unittest.TestCase):
    def test_nh4_o2_and_reef_light_expected(self):
        reef = _device("3", {
            key: api.Reading(key, curr=1.0)
            for key in ("temperature", "ph", "nh3", "lux")
        })
        missing = api._missing_fields(reef)
        for field in ("reading:nh4", "reading:o2",
                      "reading:par", "reading:kelvin"):
            self.assertIn(field, missing)
        home = _device("1", {
            key: api.Reading(key, curr=1.0)
            for key in ("temperature", "ph", "nh3", "light")
        })
        missing = api._missing_fields(home)
        self.assertIn("reading:nh4", missing)
        self.assertIn("reading:o2", missing)
        # Home Lux/Kelvin only when reported, never expected.
        self.assertNotIn("reading:lux", missing)
        self.assertNotIn("reading:kelvin", missing)


class DashboardSyncRetryTests(unittest.TestCase):
    def test_lovelace_late_and_in_flight_change(self):
        async def late():
            entry = FakeEntry()
            coordinator = _coordinator(_device())
            hass = FakeHass([entry])  # no Lovelace yet
            tasks = []

            def create_task(coroutine):
                task = asyncio.ensure_future(coroutine)
                tasks.append(task)
                return task

            hass.async_create_task = create_task
            dashboard_mod.async_schedule_dashboard_sync(
                hass, entry, coordinator
            )
            # Scheduled despite Lovelace being absent.
            self.assertEqual(len(tasks), 1)
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

        asyncio.run(late())

        # In-flight change: pending flag resyncs.
        async def run():
            calls = []
            release = asyncio.Event()
            original = dashboard_mod.async_sync_dashboard

            async def fake_sync(_hass, _entry, _coord):
                calls.append(1)
                if len(calls) == 1:
                    await release.wait()
                return True

            dashboard_mod.async_sync_dashboard = fake_sync
            try:
                entry2 = FakeEntry()
                coordinator2 = _coordinator(_device())
                hass2 = FakeHass([entry2])
                hass2.async_create_task = (
                    lambda coro: asyncio.ensure_future(coro)
                )
                dashboard_mod.async_schedule_dashboard_sync(
                    hass2, entry2, coordinator2
                )
                await asyncio.sleep(0)
                # Change lands while first sync is in flight.
                state = coordinator2._dashboard_sync_state
                state["start"]()
                release.set()
                await asyncio.sleep(0)
                await asyncio.sleep(0)
                return calls
            finally:
                dashboard_mod.async_sync_dashboard = original

        self.assertEqual(len(asyncio.run(run())), 2)


class _RegistryItem:
    def __init__(
        self, entity_id, unique_id, *, domain="sensor",
        platform="seneye", config_entry_id="entry-1",
        hidden_by=None, disabled_by=None, device_id=None,
        options=None,
    ):
        self.entity_id = entity_id
        self.unique_id = unique_id
        self.domain = domain
        self.platform = platform
        self.config_entry_id = config_entry_id
        self.hidden_by = hidden_by
        self.disabled_by = disabled_by
        self.device_id = device_id
        self.options = options or {}


class _FakeRegistry:
    def __init__(self, items):
        self.entities = {i.entity_id: i for i in items}
        self.removed = []
        self.option_updates = []

    def async_remove(self, entity_id):
        self.removed.append(entity_id)
        self.entities.pop(entity_id, None)

    def async_update_entity(self, entity_id, **updates):
        item = self.entities[entity_id]
        for key, value in updates.items():
            setattr(
                item,
                "unique_id" if key == "new_unique_id" else key,
                value,
            )
        return item

    def async_update_entity_options(
        self, entity_id, domain, options
    ):
        self.option_updates.append((entity_id, domain, options))
        self.entities[entity_id].options[domain] = options


class RegistryRepairBatchTests(unittest.TestCase):
    def _repair(self, items, *, type_codes=None,
                temperature_unit=None, devices=None,
                live_entries=None):
        entry = FakeEntry()
        registry = _FakeRegistry(items)
        module = types.ModuleType(
            "homeassistant.helpers.entity_registry"
        )
        module.async_get = lambda hass: registry
        helpers = sys.modules["homeassistant.helpers"]
        previous = sys.modules.get(
            "homeassistant.helpers.entity_registry"
        )
        sys.modules[
            "homeassistant.helpers.entity_registry"
        ] = module
        helpers.entity_registry = module
        device_module = types.ModuleType(
            "homeassistant.helpers.device_registry"
        )
        removed_devices = []
        fake_devices = devices or {}
        device_module.async_get = lambda hass: (
            types.SimpleNamespace(
                devices=fake_devices,
                async_remove_device=removed_devices.append,
            )
        )
        device_module.DeviceInfo = lambda **kwargs: kwargs
        previous_device = sys.modules.get(
            "homeassistant.helpers.device_registry"
        )
        sys.modules[
            "homeassistant.helpers.device_registry"
        ] = device_module
        helpers.device_registry = device_module
        hass = FakeHass(live_entries or [entry])
        hass.config_entries.async_get_entry = (
            lambda entry_id: next(
                (
                    item
                    for item in (live_entries or [entry])
                    if item.entry_id == entry_id
                ),
                None,
            )
        )
        try:
            counts = entity_mod.async_repair_registry_entities(
                hass, entry, ["1"],
                device_type_codes=type_codes or {},
                temperature_unit=temperature_unit,
            )
        finally:
            if previous is None:
                sys.modules.pop(
                    "homeassistant.helpers.entity_registry", None
                )
            else:
                sys.modules[
                    "homeassistant.helpers.entity_registry"
                ] = previous
            if previous_device is None:
                sys.modules.pop(
                    "homeassistant.helpers.device_registry", None
                )
            else:
                sys.modules[
                    "homeassistant.helpers.device_registry"
                ] = previous_device
                helpers.device_registry = previous_device
        return registry, counts, removed_devices

    def test_unknown_to_known_orphans_removed_own_only(self):
        identity = const.entry_identity(FakeEntry())
        other = FakeEntry(entry_id="entry-2")
        items = [
            _RegistryItem(
                f"sensor.tank_{key}",
                const.entity_unique_id(identity, "1", key),
            )
            for key in ("par", "pur", "lux_light_red",
                        "par_safe_min", "temperature")
        ] + [
            _RegistryItem(
                "number.tank_par_safe_min_setting",
                const.entity_unique_id(
                    identity, "1", "par_safe_min_setting"
                ),
                domain="number",
            ),
            _RegistryItem(
                "image.tank_lux_spectrum_curve",
                const.entity_unique_id(
                    identity, "1", "lux_spectrum_curve"
                ),
                domain="image",
            ),
            # Another live entry's PAR entity: never touched.
            _RegistryItem(
                "sensor.other_par",
                const.entity_unique_id(identity, "1", "par"),
                config_entry_id="entry-2",
            ),
        ]
        registry, counts, _ = self._repair(
            items, type_codes={"1": "1"},
            live_entries=[FakeEntry(), other],
        )
        self.assertEqual(counts["removed"], 6)
        self.assertIn("sensor.tank_temperature", registry.entities)
        self.assertIn("sensor.other_par", registry.entities)

    def test_temperature_registry_unit_synced_own_only(self):
        identity = const.entry_identity(FakeEntry())
        items = [
            _RegistryItem(
                "sensor.tank_temperature",
                const.entity_unique_id(
                    identity, "1", "temperature"
                ),
                options={"sensor": {"unit_of_measurement": "°C"}},
            ),
            _RegistryItem(
                "number.tank_temp_min",
                const.entity_unique_id(
                    identity, "1", "temperature_safe_min_setting"
                ),
                domain="number",
            ),
            _RegistryItem(
                "sensor.other_temperature",
                const.entity_unique_id(
                    identity, "1", "temperature"
                ),
                config_entry_id="entry-2",
            ),
        ]
        other = FakeEntry(entry_id="entry-2")
        registry, counts, _ = self._repair(
            items, temperature_unit="°F",
            live_entries=[FakeEntry(), other],
        )
        self.assertEqual(counts["unit_synced"], 2)
        self.assertEqual(
            registry.entities["sensor.tank_temperature"]
            .options["sensor"]["unit_of_measurement"],
            "°F",
        )

    def test_empty_old_device_removed_after_readd(self):
        identity = const.entry_identity(FakeEntry())
        current = types.SimpleNamespace(
            id="dev-current",
            identifiers={
                ("seneye", const.device_identifier(identity, "1"))
            },
            config_entry_id="entry-1",
        )
        old = types.SimpleNamespace(
            id="dev-old",
            identifiers={
                ("seneye", const.device_identifier(
                    "old-identity", "1"
                ))
            },
            config_entry_id="gone-entry",
        )
        items = [
            _RegistryItem(
                "sensor.tank_temperature",
                const.entity_unique_id(
                    identity, "1", "temperature"
                ),
                device_id="dev-current",
            )
        ]
        _registry, counts, removed = self._repair(
            items,
            devices={
                "dev-current": current, "dev-old": old,
            },
        )
        self.assertEqual(removed, ["dev-old"])
        self.assertEqual(counts["devices_removed"], 1)

    def test_device_rename_and_model_sync(self):
        device = _device("3", {
            "temperature": api.Reading("temperature", curr=25.0)
        })
        coordinator = _coordinator(device)
        entry = FakeEntry()
        entity = sensor_mod.SeneyeStatusSensor(
            coordinator, entry, "1"
        )
        identity = const.entry_identity(entry)
        device_entry = types.SimpleNamespace(
            id="dev-1",
            identifiers={
                ("seneye", const.device_identifier(identity, "1"))
            },
            config_entry_id="entry-1",
            name="Tank",
            model=device.model,
            name_by_user="My Tank",
        )
        updates = []
        registry = types.SimpleNamespace(
            devices={"dev-1": device_entry},
            async_get_device_by_identifier=lambda identifier, entry_id: device_entry,
            async_update_device=lambda device_id, **kw: (
                updates.append((device_id, kw))
            ),
        )
        module = types.ModuleType(
            "homeassistant.helpers.device_registry"
        )
        module.async_get = lambda hass: registry
        module.DeviceInfo = lambda **kwargs: kwargs
        helpers = sys.modules["homeassistant.helpers"]
        previous = sys.modules.get(
            "homeassistant.helpers.device_registry"
        )
        sys.modules[
            "homeassistant.helpers.device_registry"
        ] = module
        helpers.device_registry = module
        coordinator.hass = FakeHass([entry])
        try:
            device.description = "Renamed Tank"
            device.type_code = "1"
            entity._handle_coordinator_update()
        finally:
            if previous is not None:
                sys.modules[
                    "homeassistant.helpers.device_registry"
                ] = previous
                helpers.device_registry = previous
        self.assertEqual(len(updates), 1)
        self.assertEqual(updates[0][1]["name"], "Renamed Tank")
        self.assertEqual(
            updates[0][1]["model"], "Seneye Home"
        )
        self.assertNotIn("name_by_user", updates[0][1])


class LiveGateTests(unittest.TestCase):
    def test_reading_is_live(self):
        stale_at = datetime.now(timezone.utc) - timedelta(hours=3)
        readings = {
            "temperature": api.Reading("temperature", curr=25.0),
            "ph": api.Reading("ph", curr=8.0),
        }
        device = _device(
            "3", readings, disconnected=False,
            last_experiment=stale_at,
        )
        # Slide reading stale: not live. Temperature with a
        # known-connected monitor: still live.
        self.assertFalse(device.reading_is_live("ph"))
        self.assertTrue(device.reading_is_live("temperature"))
        device.disconnected = None
        self.assertFalse(device.reading_is_live("temperature"))
        device.disconnected = True
        self.assertFalse(device.reading_is_live("temperature"))

    def test_maintenance_ends_only_while_active(self):
        ends = datetime.now(timezone.utc) + timedelta(hours=1)
        device = _device(
            maintenance_active=False, maintenance_ends=ends
        )
        coordinator = _coordinator(device)
        entity = sensor_mod.SeneyeMaintenanceEndsSensor(
            coordinator, FakeEntry(), "1"
        )
        self.assertIsNone(entity.native_value)
        device.maintenance_active = True
        self.assertEqual(entity.native_value, ends)
        self.assertIn(
            "purpose", entity.extra_state_attributes
        )


class RangeTweaksTests(unittest.TestCase):
    def test_stored_tweaks_honoured_pair_joint(self):
        coordinator = types.SimpleNamespace(range_values={})
        seeded = ranges_mod.seed_range_tweaks(coordinator, {
            "graph_ranges": "reef",
            "range_tweaks": {
                "preset": "reef",
                "values": {"1": {
                    "temperature_safe_min": 25.5,
                    "temperature_safe_max": 28.0,
                    # Inverted pair: dropped whole.
                    "ph_safe_min": 9.0,
                    "ph_safe_max": 8.0,
                    "bogus_line": 1.0,
                }},
            },
        })
        self.assertEqual(seeded, 2)
        self.assertEqual(
            coordinator.range_values[
                ("1", "temperature_safe_min")
            ],
            25.5,
        )
        self.assertNotIn(
            ("1", "ph_safe_min"), coordinator.range_values
        )

    def test_tweaks_preset_mismatch_ignored(self):
        coordinator = types.SimpleNamespace(range_values={})
        seeded = ranges_mod.seed_range_tweaks(coordinator, {
            "graph_ranges": "freshwater",
            "range_tweaks": {
                "preset": "reef",
                "values": {"1": {"ph_safe_max": 8.4}},
            },
        })
        self.assertEqual(seeded, 0)


class SupplementAndAuthTests(unittest.TestCase):
    def _payload(self, missing=()):
        exps = {
            key: {"curr": "1.0"}
            for key in (
                "temperature", "ph", "nh3", "nh4", "o2",
                "par", "lux", "kelvin",
            )
            if key not in missing
        }
        return [{
            "id": "1", "description": "Tank", "type": "3",
            "maintenance": {"is_active": False},
            "status": {
                "disconnected": "0", "out_of_water": "0",
                "wrong_slide": 0, "slide_serial": "abc",
                "slide_expires": "4102444800",
                "last_experiment": "1765497600",
            },
            "exps": exps,
        }]

    def test_no_help_cooldown_survives_signature_change(self):
        import test_api

        # Poll 1: NH4 missing everywhere; supplement routes
        # and per-device fill do not help. Poll 2: a
        # different field (O2) is missing instead -- the
        # changed signature must not bypass the cooldown
        # and hammer every route again.
        session = test_api.FakeSession([
            (200, self._payload(("nh4",))),
            (200, self._payload(("nh4",))),
            (200, self._payload(("nh4",))),
            (200, self._payload(("nh4",))),
            (200, self._payload(("o2",))),
        ])
        client = api.SeneyeClient(
            session, "a@b.example", "hunter2"
        )
        asyncio.run(client.async_fetch_devices())
        first_poll = len(session.requests)
        self.assertGreater(first_poll, 1)
        asyncio.run(client.async_fetch_devices())
        self.assertEqual(len(session.requests), first_poll + 1)

    def test_auth_rejection_backs_off_without_network(self):
        import test_api

        session = test_api.FakeSession([
            (401, None), (401, None), (401, None),
        ])
        client = api.SeneyeClient(
            session, "a@b.example", "hunter2"
        )
        with self.assertRaises(api.SeneyeAuthError):
            asyncio.run(client.async_fetch_devices())
        self.assertEqual(len(session.requests), 3)
        # Same credentials are not re-presented next poll.
        with self.assertRaises(api.SeneyeAuthError):
            asyncio.run(client.async_fetch_devices())
        self.assertEqual(len(session.requests), 3)


if __name__ == "__main__":
    unittest.main()
