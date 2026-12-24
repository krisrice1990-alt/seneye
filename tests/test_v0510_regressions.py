"""v0.5.10 regressions (simulated, no HA install).

Reporter on v0.5.9: light curve absent from the dashboard,
sensors unavailable, extra toggles untoggled, and the
spectrum graph must be a curve through blue, green, red
points at their exact percentages. These pin each fix:
visible/enabled standard entities, registry repair without
touching user choices, orphan adoption, no registry
deletion for missing tanks, standard dashboard extras on
by default, and an honest spectrum reason instead of a
silently absent section.
"""

import asyncio
import importlib
import sys
import types
import unittest
from datetime import datetime, timezone

import test_ha_wiring as wiring

api = wiring.api
const = wiring.const
coordinator_mod = wiring.coordinator_mod
dashboard_mod = wiring.dashboard_mod
image_mod = wiring.image_mod
sensor_mod = wiring.sensor_mod
entity_mod = importlib.import_module("seneye_pkg.entity")
web_mod = wiring.web_mod
FakeEntry = wiring.FakeEntry
FakeHass = wiring.FakeHass


def _device(readings=None, type_code="3"):
    return api.SeneyeDevice(
        device_id="1",
        description="Reef 6 Foot",
        type_code=type_code,
        last_experiment=datetime.now(timezone.utc),
        readings=readings or {},
    )


def _coordinator_ns(device):
    return types.SimpleNamespace(
        data={"1": device},
        last_update_success=True,
        range_values={},
        spectrum={},
        spectrum_enabled=True,
        spectrum_status=lambda device_id: (
            "could not match every tank to a seneye.me "
            "dashboard board by tank name or device id"
        ),
        async_add_listener=lambda callback: lambda: None,
        async_update_listeners=lambda: None,
    )


class VisibleByDefaultTests(unittest.TestCase):
    def test_standard_entities_visible_before_any_data(self):
        # No readings reported yet and no spectrum fetch
        # landed: standard entities must still be created
        # visible + enabled (HA only applies the visible
        # default at first registry creation, so creating
        # them hidden left them hidden behind an untoggled
        # switch after data arrived).
        entry = FakeEntry()
        entry.runtime_data = _coordinator_ns(_device())
        added = []
        asyncio.run(
            sensor_mod.async_setup_entry(
                FakeHass([entry]), entry, added.extend
            )
        )
        self.assertTrue(added)
        for entity in added:
            parsed = const.parse_entity_unique_id_any(
                entity._attr_unique_id
            )
            key = parsed[2] if parsed else None
            if key in const.RANGE_LINE_KEYS:
                # Graph helpers stay hidden on purpose.
                self.assertFalse(
                    entity._attr_entity_registry_visible_default
                )
                continue
            self.assertTrue(
                entity._attr_entity_registry_visible_default,
                key,
            )
            self.assertTrue(
                entity._attr_entity_registry_enabled_default,
                key,
            )
        keys = {
            const.parse_entity_unique_id_any(
                entity._attr_unique_id
            )[2]
            for entity in added
        }
        # Spectrum sensors exist (visible) before the
        # background seneye.me fetch lands.
        self.assertTrue(
            any(str(key).endswith("light_blue") for key in keys)
        )

    def test_spectrum_image_visible_before_fetch(self):
        entry = FakeEntry()
        entry.runtime_data = _coordinator_ns(_device())
        added = []
        asyncio.run(
            image_mod.async_setup_entry(
                FakeHass([entry]), entry, added.extend
            )
        )
        self.assertTrue(added)
        for entity in added:
            self.assertTrue(
                entity._attr_entity_registry_visible_default
            )
            self.assertTrue(
                entity._attr_entity_registry_enabled_default
            )


class _RegistryItem:
    def __init__(
        self, entity_id, unique_id, *, domain="sensor",
        platform="seneye", config_entry_id="entry-1",
        hidden_by=None, disabled_by=None,
    ):
        self.entity_id = entity_id
        self.unique_id = unique_id
        self.domain = domain
        self.platform = platform
        self.config_entry_id = config_entry_id
        self.hidden_by = hidden_by
        self.disabled_by = disabled_by


class _FakeRegistry:
    def __init__(self, items):
        self.entities = {item.entity_id: item for item in items}
        self.updates = []
        self.removed = []

    def async_remove(self, entity_id):
        self.removed.append(entity_id)
        self.entities.pop(entity_id, None)

    def async_update_entity(self, entity_id, **updates):
        self.updates.append((entity_id, updates))
        item = self.entities[entity_id]
        for key, value in updates.items():
            # Real HA: new_unique_id replaces unique_id.
            setattr(
                item,
                "unique_id" if key == "new_unique_id" else key,
                value,
            )
        return item


class RegistryRepairTests(unittest.TestCase):
    def _repair(self, items, entry=None, live_entries=None,
                par_device_ids=()):
        entry = entry or FakeEntry()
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
                par_device_ids=par_device_ids,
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
        return registry, counts

    def test_integration_hidden_unhidden_user_hidden_kept(self):
        identity = const.entry_identity(FakeEntry())
        items = [
            _RegistryItem(
                "sensor.reef_temperature",
                const.entity_unique_id(
                    identity, "1", "temperature"
                ),
                hidden_by="integration",
                disabled_by="integration",
            ),
            _RegistryItem(
                "sensor.reef_ph",
                const.entity_unique_id(identity, "1", "ph"),
                hidden_by="user",
                disabled_by="user",
            ),
            _RegistryItem(
                "sensor.reef_limit",
                const.entity_unique_id(
                    identity, "1", "temperature_safe_min"
                ),
                hidden_by="integration",
            ),
        ]
        registry, counts = self._repair(items)
        self.assertEqual(counts["unhidden"], 1)
        self.assertEqual(counts["enabled"], 1)
        temp = registry.entities["sensor.reef_temperature"]
        self.assertIsNone(temp.hidden_by)
        self.assertIsNone(temp.disabled_by)
        ph = registry.entities["sensor.reef_ph"]
        self.assertEqual(ph.hidden_by, "user")
        self.assertEqual(ph.disabled_by, "user")
        # Range-line graph helper stays hidden.
        self.assertEqual(
            registry.entities["sensor.reef_limit"].hidden_by,
            "integration",
        )

    def test_duplicate_lux_removed_only_on_par_tank(self):
        # v0.5.19: stale distinct-Lux sensors/picture on a
        # Reef (PAR) tank are removed from the registry;
        # the same keys on a Lux-only tank, other entities,
        # and another live entry's entities are untouched.
        entry = FakeEntry()
        other = FakeEntry(entry_id="entry-2")
        identity = const.entry_identity(entry)
        items = [
            _RegistryItem(
                f"sensor.reef_{key}",
                const.entity_unique_id(identity, "1", key),
            )
            for key in ("lux_light_red", "lux_light_green",
                        "lux_light_blue", "light_red")
        ] + [
            _RegistryItem(
                "image.reef_lux_spectrum_curve",
                const.entity_unique_id(
                    identity, "1", "lux_spectrum_curve"),
                domain="image",
            ),
            _RegistryItem(
                "sensor.home_lux_light_red",
                const.entity_unique_id(
                    identity, "2", "lux_light_red"),
            ),
            _RegistryItem(
                "sensor.other_lux_light_red",
                const.entity_unique_id(
                    identity, "1", "lux_light_red"),
                config_entry_id="entry-2",
            ),
        ]
        registry, counts = self._repair(
            items, entry=entry, live_entries=[entry, other],
            par_device_ids=["1"],
        )
        self.assertEqual(counts["removed"], 4)
        self.assertEqual(
            sorted(registry.removed),
            ["image.reef_lux_spectrum_curve",
             "sensor.reef_lux_light_blue",
             "sensor.reef_lux_light_green",
             "sensor.reef_lux_light_red"],
        )
        for kept in ("sensor.reef_light_red",
                     "sensor.home_lux_light_red",
                     "sensor.other_lux_light_red"):
            self.assertIn(kept, registry.entities)

    def test_orphan_adopted_keeping_entity_id(self):
        entry = FakeEntry()
        identity = const.entry_identity(entry)
        old = const.entity_unique_id("old-identity", "1", "ph")
        items = [
            _RegistryItem(
                "sensor.reef_ph", old, config_entry_id=None
            )
        ]
        registry, counts = self._repair(items, entry=entry)
        self.assertEqual(counts["adopted"], 1)
        item = registry.entities["sensor.reef_ph"]
        self.assertEqual(
            item.unique_id,
            const.entity_unique_id(identity, "1", "ph"),
        )
        self.assertEqual(item.config_entry_id, entry.entry_id)

    def test_no_adoption_from_live_entry_or_ambiguous(self):
        entry = FakeEntry()
        other = FakeEntry(entry_id="entry-2")
        old = const.entity_unique_id("old-identity", "1", "ph")
        items = [
            _RegistryItem(
                "sensor.reef_ph",
                old,
                config_entry_id="entry-2",
            )
        ]
        _, counts = self._repair(
            items, entry=entry, live_entries=[entry, other]
        )
        self.assertEqual(counts["adopted"], 0)
        # Two orphans for the same entity: ambiguous, keep
        # both untouched rather than guess.
        items = [
            _RegistryItem(
                "sensor.reef_ph", old, config_entry_id=None
            ),
            _RegistryItem(
                "sensor.reef_ph_2",
                const.entity_unique_id(
                    "older-identity", "1", "ph"
                ),
                config_entry_id=None,
            ),
        ]
        _, counts = self._repair(items, entry=entry)
        self.assertEqual(counts["adopted"], 0)

    def test_same_identity_orphan_adopted_and_unhidden(self):
        # Unique id already carries the current identity but
        # config_entry_id is empty (or points at a removed
        # entry): adopt onto this entry, unhide/re-enable
        # integration flags only, never touch user flags,
        # never take a live other entry's entity.
        entry = FakeEntry()
        identity = const.entry_identity(entry)
        for owner in (None, "dead-entry"):
            items = [
                _RegistryItem(
                    "sensor.reef_ph",
                    const.entity_unique_id(identity, "1", "ph"),
                    config_entry_id=owner,
                    hidden_by="integration",
                    disabled_by="integration",
                ),
                _RegistryItem(
                    "sensor.reef_nh3",
                    const.entity_unique_id(identity, "1", "nh3"),
                    config_entry_id=owner,
                    hidden_by="user",
                    disabled_by="user",
                ),
            ]
            registry, counts = self._repair(items, entry=entry)
            self.assertEqual(counts["adopted"], 2, owner)
            ph = registry.entities["sensor.reef_ph"]
            self.assertEqual(ph.config_entry_id, entry.entry_id)
            self.assertIsNone(ph.hidden_by)
            self.assertIsNone(ph.disabled_by)
            nh3 = registry.entities["sensor.reef_nh3"]
            self.assertEqual(nh3.config_entry_id, entry.entry_id)
            self.assertEqual(nh3.hidden_by, "user")
            self.assertEqual(nh3.disabled_by, "user")
        # Live other entry: untouched.
        other = FakeEntry(entry_id="entry-2")
        items = [
            _RegistryItem(
                "sensor.reef_ph",
                const.entity_unique_id(identity, "1", "ph"),
                config_entry_id="entry-2",
                hidden_by="integration",
            )
        ]
        registry, counts = self._repair(
            items, entry=entry, live_entries=[entry, other]
        )
        self.assertEqual(counts["adopted"], 0)
        item = registry.entities["sensor.reef_ph"]
        self.assertEqual(item.config_entry_id, "entry-2")
        self.assertEqual(item.hidden_by, "integration")
        # Tank not on the account now: not adopted.
        items = [
            _RegistryItem(
                "sensor.gone_ph",
                const.entity_unique_id(identity, "9", "ph"),
                config_entry_id=None,
                hidden_by="integration",
            )
        ]
        registry, counts = self._repair(items, entry=entry)
        self.assertEqual(counts["adopted"], 0)
        self.assertIsNone(
            registry.entities["sensor.gone_ph"].config_entry_id
        )


class MissingTankTests(unittest.TestCase):
    def test_cleanup_never_removes_registry(self):
        # A tank missing from successful polls must not have
        # its device/entities deleted (partial account list
        # glitch left dashboards unavailable).
        entry = FakeEntry()
        identity = const.entry_identity(entry)
        device_entry = types.SimpleNamespace(
            identifiers={
                ("seneye", const.device_identifier(identity, "1"))
            },
            config_entries={entry.entry_id},
        )
        removed = []
        registry = types.SimpleNamespace(
            devices={"dev-1": device_entry},
            async_remove_device=lambda device_id: removed.append(
                device_id
            ),
        )
        module = types.ModuleType(
            "homeassistant.helpers.device_registry"
        )
        module.async_get = lambda hass: registry
        helpers = sys.modules["homeassistant.helpers"]
        previous = sys.modules.get(
            "homeassistant.helpers.device_registry"
        )
        sys.modules[
            "homeassistant.helpers.device_registry"
        ] = module
        helpers.device_registry = module

        class CoreClient:
            connection_method = "v1-basic"
            auth_method = "basic"
            endpoint = "v1"

        try:
            coordinator = coordinator_mod.SeneyeCoordinator(
                FakeHass([entry]), entry, CoreClient(), 5,
                spectrum_enabled=False,
            )
            for _ in range(3):
                coordinator._cleanup_removed_devices({})
        finally:
            if previous is not None:
                sys.modules[
                    "homeassistant.helpers.device_registry"
                ] = previous
                helpers.device_registry = previous
        self.assertEqual(removed, [])
        self.assertEqual(
            coordinator._missing_device_polls.get("1"), 3
        )


class DashboardDefaultTests(unittest.TestCase):
    def test_extra_presentations_off_by_default(self):
        # v0.5.20: gauges/countdown/big spectrum duplicate
        # the card, so they joined trends/compare as
        # opt-in. Only the warning banner defaults on.
        settings = dashboard_mod.DashboardSettings()
        self.assertTrue(settings.banner)
        self.assertFalse(settings.gauges)
        self.assertFalse(settings.slide_countdown)
        self.assertFalse(settings.big_spectrum)
        self.assertFalse(settings.long_term_stats)
        self.assertFalse(settings.tank_compare)
        self.assertEqual(
            settings,
            dashboard_mod.DashboardSettings.from_options({}),
        )

    def test_stored_explicit_picks_still_honoured(self):
        # Entries that saved the Dashboard section before
        # v0.5.20 have every toggle stored explicitly;
        # those picks win over the new defaults either way.
        settings = (
            dashboard_mod.DashboardSettings.from_options(
                {
                    const.CONF_DASHBOARD_GAUGES: "on",
                    const.CONF_DASHBOARD_SLIDE_COUNTDOWN: "on",
                    const.CONF_DASHBOARD_BIG_SPECTRUM: "off",
                }
            )
        )
        self.assertTrue(settings.gauges)
        self.assertTrue(settings.slide_countdown)
        self.assertFalse(settings.big_spectrum)


class SpectrumStatusTests(unittest.TestCase):
    def test_unmatched_reason_is_plain(self):
        entry = FakeEntry()

        class CoreClient:
            connection_method = "v1-basic"
            auth_method = "basic"
            endpoint = "v1"

        coordinator = coordinator_mod.SeneyeCoordinator(
            FakeHass([entry]), entry, CoreClient(), 5,
            spectrum_enabled=True,
        )
        coordinator.spectrum_unassigned = 1
        coordinator.spectrum_last_success = datetime.now(
            timezone.utc
        )
        status = coordinator.spectrum_status("1")
        self.assertIn("could not match every tank", status)
        self.assertNotIn("match this tank", status)
        self.assertIn("wrong tank", status)


class SpectrumCaptionTests(unittest.TestCase):
    def test_caption_count_aware(self):
        def svg(**kw):
            return web_mod.spectrum_svg(
                web_mod.SpectrumReading(source="par", **kw),
                "PAR spectrum",
            ).decode()

        full = svg(red=50, green=100, blue=83)
        self.assertIn(
            "curve connects those three reported points", full
        )
        # Green missing: B and R shown, no curve across, and
        # the caption must not claim three points.
        partial = svg(red=50, green=None, blue=83)
        self.assertIn("only the two reported points", partial)
        self.assertNotIn("three reported points", partial)
        # Adjacent pair: curve connects the two.
        pair = svg(red=None, green=100, blue=83)
        self.assertIn(
            "curve connects the two reported points", pair
        )
        single = svg(red=None, green=None, blue=83)
        self.assertIn("only the one reported point", single)
        self.assertNotIn("three reported points", single)
        for text in (full, partial, pair, single):
            self.assertIn(
                "not a measured wavelength spectrum", text
            )


class SlideSerialAndStaleTests(unittest.TestCase):
    def test_slide_serial_in_dashboard_status_keys(self):
        self.assertIn("slide_serial", dashboard_mod.STATUS_KEYS)

    def test_unchanged_since_in_svg_caption(self):
        from datetime import datetime, timezone
        svg = web_mod.spectrum_svg(
            web_mod.SpectrumReading(
                red=50, green=100, blue=83, source="par",
                values_unchanged_since=datetime(
                    2026, 12, 23, tzinfo=timezone.utc)),
            "PAR spectrum").decode()
        self.assertIn("values unchanged since", svg)


if __name__ == "__main__":
    unittest.main()
