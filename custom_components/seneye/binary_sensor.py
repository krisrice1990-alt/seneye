"""Binary sensor platform for Seneye (problem + maintenance sensors)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import SeneyeDevice
from .coordinator import SeneyeCoordinator
from .entity import SeneyeEntity, async_add_discovered_entities


@dataclass(frozen=True, kw_only=True)
class SeneyeProblemDescription(BinarySensorEntityDescription):
    """Description for one problem binary sensor."""

    # Tri-state: None = Seneye did not report it, shown as
    # unknown, never as off (no problem).
    value_fn: Callable[[SeneyeDevice], bool | None]


PROBLEM_DESCRIPTIONS: tuple[SeneyeProblemDescription, ...] = (
    SeneyeProblemDescription(
        key="disconnected",
        name="Disconnected",
        device_class=BinarySensorDeviceClass.PROBLEM,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda device: device.disconnected,
    ),
    SeneyeProblemDescription(
        key="out_of_water",
        name="Out of water",
        device_class=BinarySensorDeviceClass.PROBLEM,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda device: device.out_of_water,
    ),
    SeneyeProblemDescription(
        key="wrong_slide",
        name="Wrong slide",
        device_class=BinarySensorDeviceClass.PROBLEM,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda device: device.wrong_slide,
    ),
    SeneyeProblemDescription(
        key="stale_readings",
        name="Stale readings",
        device_class=BinarySensorDeviceClass.PROBLEM,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda device: device.is_stale(),
    ),
    SeneyeProblemDescription(
        key="slide_expired",
        name="Slide expired",
        device_class=BinarySensorDeviceClass.PROBLEM,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda device: device.slide_expired(),
    ),
)


# Maintenance is not a problem, so no PROBLEM device class: on
# simply means Seneye alerts are currently suppressed. The switch
# platform is the control; this stays as the diagnostic view.
MAINTENANCE_DESCRIPTION = SeneyeProblemDescription(
    key="maintenance_active",
    name="Maintenance active",
    entity_category=EntityCategory.DIAGNOSTIC,
    value_fn=lambda device: device.maintenance_active,
)



async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: SeneyeCoordinator = entry.runtime_data

    def build(device: SeneyeDevice) -> list[BinarySensorEntity]:
        entities: list[BinarySensorEntity] = [
            SeneyeProblemSensor(coordinator, entry, device.device_id, description)
            for description in PROBLEM_DESCRIPTIONS
        ]
        # Standard set up front: maintenance binary exists
        # from the start, hidden while Seneye has not
        # reported maintenance state (unknown, not off).
        maintenance = SeneyeProblemSensor(
            coordinator,
            entry,
            device.device_id,
            MAINTENANCE_DESCRIPTION,
        )
        if device.maintenance_active is None:
            maintenance._attr_entity_registry_visible_default = False
        entities.append(maintenance)
        return entities

    async_add_discovered_entities(entry, coordinator, async_add_entities, build)


class SeneyeProblemSensor(SeneyeEntity, BinarySensorEntity):
    """One problem flag; on means something needs attention."""

    entity_description: SeneyeProblemDescription

    def __init__(
        self,
        coordinator: SeneyeCoordinator,
        entry: ConfigEntry,
        device_id: str,
        description: SeneyeProblemDescription,
    ) -> None:
        super().__init__(coordinator, entry, device_id, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        device = self.device
        if device is None:
            return None
        return self.entity_description.value_fn(device)
