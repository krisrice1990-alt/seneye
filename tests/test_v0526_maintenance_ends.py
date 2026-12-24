"""v0.5.26 Maintenance ends availability (simulated, no HA).

Bug: SeneyeMaintenanceEndsSensor required
``device.maintenance_active is not None`` to be available,
but api.py leaves maintenance_active=None whenever the
Seneye payload does not report maintenance at all — normal
healthy operation for payload shapes without the field.
The diagnostic timestamp sensor therefore sat permanently
"unavailable" instead of available-with-unknown-state.

Fix contract: availability is the inherited base rule only
(successful poll + tank present); the value is the reported
end timestamp only while maintenance is known active with
an end still in the future, otherwise None (HA unknown —
a timestamp sensor must never return text). No restore
persistence: a restart starts from whatever the next poll
reports, like the switch and binary sensor siblings.
"""

import types
import unittest
from datetime import datetime, timedelta, timezone

import test_ha_wiring as wiring

api = wiring.api
const = wiring.const
sensor_mod = wiring.sensor_mod
switch_mod = wiring.switch_mod
binary_sensor_mod = wiring.binary_sensor_mod
FakeEntry = wiring.FakeEntry


def _device(**kwargs):
    kwargs.setdefault(
        "last_experiment", datetime.now(timezone.utc)
    )
    return api.SeneyeDevice(
        device_id="1",
        description="Tank",
        type_code="3",
        readings={},
        **kwargs,
    )


def _coordinator(device, **kwargs):
    base = dict(
        data={"1": device},
        last_update_success=True,
    )
    base.update(kwargs)
    return types.SimpleNamespace(**base)


def _entity(device, coordinator=None, entry=None):
    return sensor_mod.SeneyeMaintenanceEndsSensor(
        coordinator or _coordinator(device),
        entry or FakeEntry(),
        "1",
    )


class MaintenanceEndsAvailabilityTests(unittest.TestCase):
    def test_unreported_is_available_and_unknown(self):
        # The bug: payload never mentions maintenance.
        device = _device(
            maintenance_active=None, maintenance_ends=None
        )
        entity = _entity(device)
        self.assertTrue(entity.available)
        self.assertIsNone(entity.native_value)
        # A stray end time without a known-active flag is
        # still not a live window.
        device.maintenance_ends = (
            datetime.now(timezone.utc) + timedelta(hours=1)
        )
        self.assertTrue(entity.available)
        self.assertIsNone(entity.native_value)
        attributes = entity.extra_state_attributes
        self.assertIsNone(attributes["maintenance_active"])
        self.assertIn("unreported", attributes["purpose"])

    def test_off_is_available_and_unknown(self):
        ends = datetime.now(timezone.utc) + timedelta(hours=1)
        device = _device(
            maintenance_active=False, maintenance_ends=ends
        )
        entity = _entity(device)
        self.assertTrue(entity.available)
        # Never present the leftover end as a live window.
        self.assertIsNone(entity.native_value)

    def test_active_with_future_end_shows_timestamp(self):
        ends = datetime.now(timezone.utc) + timedelta(hours=2)
        device = _device(
            maintenance_active=True, maintenance_ends=ends
        )
        entity = _entity(device)
        self.assertTrue(entity.available)
        self.assertEqual(entity.native_value, ends)
        self.assertIsInstance(entity.native_value, datetime)

    def test_active_without_end_is_unknown(self):
        device = _device(
            maintenance_active=True, maintenance_ends=None
        )
        entity = _entity(device)
        self.assertTrue(entity.available)
        self.assertIsNone(entity.native_value)

    def test_active_with_past_end_is_unknown(self):
        # Flag still says active but the window already
        # ended: stale, not a live end time.
        ends = datetime.now(timezone.utc) - timedelta(minutes=5)
        device = _device(
            maintenance_active=True, maintenance_ends=ends
        )
        entity = _entity(device)
        self.assertTrue(entity.available)
        self.assertIsNone(entity.native_value)

    def test_active_to_off_transition_clears_value(self):
        ends = datetime.now(timezone.utc) + timedelta(hours=1)
        device = _device(
            maintenance_active=True, maintenance_ends=ends
        )
        entity = _entity(device)
        self.assertEqual(entity.native_value, ends)
        device.maintenance_active = False
        self.assertTrue(entity.available)
        self.assertIsNone(entity.native_value)
        # And back through unreported: still available,
        # still unknown, never unavailable.
        device.maintenance_active = None
        self.assertTrue(entity.available)
        self.assertIsNone(entity.native_value)

    def test_poll_failure_is_unavailable(self):
        ends = datetime.now(timezone.utc) + timedelta(hours=1)
        device = _device(
            maintenance_active=True, maintenance_ends=ends
        )
        coordinator = _coordinator(
            device, last_update_success=False
        )
        entity = _entity(device, coordinator)
        self.assertFalse(entity.available)
        coordinator.last_update_success = True
        self.assertTrue(entity.available)

    def test_missing_tank_is_unavailable(self):
        device = _device(maintenance_active=None)
        coordinator = _coordinator(device)
        entity = _entity(device, coordinator)
        self.assertTrue(entity.available)
        coordinator.data = {}
        self.assertFalse(entity.available)
        self.assertIsNone(entity.native_value)
        coordinator.data = None
        self.assertFalse(entity.available)
        self.assertIsNone(entity.native_value)

    def test_identity_preserved(self):
        entity = _entity(_device(maintenance_active=None))
        self.assertEqual(
            entity.unique_id,
            const.entity_unique_id(
                "stable-id", "1", "maintenance_ends"
            ),
        )
        self.assertTrue(
            entity.unique_id.endswith("maintenance_ends")
        )
        self.assertEqual(entity._attr_name, "Maintenance ends")
        self.assertEqual(
            entity._attr_device_class,
            sensor_mod.SensorDeviceClass.TIMESTAMP,
        )
        self.assertEqual(
            entity._attr_entity_category,
            sensor_mod.EntityCategory.DIAGNOSTIC,
        )

    def test_naive_end_does_not_crash(self):
        # Parsed ends are UTC-aware; a naive one must not
        # raise on the past-end comparison.
        ends = datetime.now(timezone.utc).replace(
            tzinfo=None
        ) + timedelta(hours=1)
        device = _device(
            maintenance_active=True, maintenance_ends=ends
        )
        entity = _entity(device)
        self.assertIsNotNone(entity.native_value)
        self.assertIsNotNone(entity.native_value.tzinfo)


class MaintenanceSiblingTests(unittest.TestCase):
    """Switch/binary already had the right contract; the
    ends sensor now matches them. Lock that in."""

    def test_siblings_available_and_unknown_unreported(self):
        device = _device(
            maintenance_active=None, maintenance_ends=None
        )
        coordinator = _coordinator(device)
        entry = FakeEntry()
        switch = switch_mod.SeneyeMaintenanceSwitch(
            coordinator, entry, "1"
        )
        self.assertTrue(switch.available)
        self.assertIsNone(switch.is_on)
        binary = binary_sensor_mod.SeneyeProblemSensor(
            coordinator,
            entry,
            "1",
            binary_sensor_mod.MAINTENANCE_DESCRIPTION,
        )
        self.assertTrue(binary.available)
        self.assertIsNone(binary.is_on)
        ends = sensor_mod.SeneyeMaintenanceEndsSensor(
            coordinator, entry, "1"
        )
        self.assertTrue(ends.available)
        self.assertIsNone(ends.native_value)


if __name__ == "__main__":
    unittest.main()
