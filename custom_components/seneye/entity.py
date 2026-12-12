"""Shared entity base for Seneye platforms."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import SeneyeDevice
from .const import DOMAIN
from .coordinator import SeneyeCoordinator


class SeneyeEntity(CoordinatorEntity[SeneyeCoordinator]):
    """Base entity tied to one Seneye device (one tank)."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: SeneyeCoordinator,
        entry: ConfigEntry,
        device_id: str,
        key: str,
    ) -> None:
        super().__init__(coordinator)
        self._device_id = device_id
        self._attr_unique_id = f"{entry.unique_id}_{device_id}_{key}"
        device = coordinator.data.get(device_id)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry.unique_id}_{device_id}")},
            name=device.description if device else "Seneye",
            manufacturer="Seneye",
            model=device.model if device else "Seneye",
        )

    @property
    def device(self) -> SeneyeDevice | None:
        if not self.coordinator.data:
            return None
        return self.coordinator.data.get(self._device_id)

    @property
    def available(self) -> bool:
        return super().available and self.device is not None


def async_add_discovered_entities(
    entry: ConfigEntry,
    coordinator: SeneyeCoordinator,
    async_add_entities: AddEntitiesCallback,
    build_entities,
) -> None:
    """Add entities now and whenever a new tank/reading appears.

    ``build_entities(device)`` returns entities for one device; each
    entity's unique_id decides whether it is new. A tank added to the
    Seneye account shows up on the next poll without a reload.
    """
    known: set[str] = set()

    @callback
    def _add_new() -> None:
        new_entities = []
        for device in (coordinator.data or {}).values():
            for entity in build_entities(device):
                if entity.unique_id not in known:
                    known.add(entity.unique_id)
                    new_entities.append(entity)
        if new_entities:
            async_add_entities(new_entities)

    _add_new()
    entry.async_on_unload(coordinator.async_add_listener(_add_new))
