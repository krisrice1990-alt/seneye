"""Switch platform for Seneye (maintenance mode).

Maintenance suppresses Seneye email/SMS alerts (out of water,
high/low readings) for 3 hours or until it is turned off, the
same as the Seneye app and seneye.me dashboard. Seneye only has a
toggle call, so the coordinator posts only when the known state
actually needs to change.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import SeneyeDevice, SeneyeError
from .coordinator import SeneyeCoordinator
from .entity import SeneyeEntity, async_add_discovered_entities


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: SeneyeCoordinator = entry.runtime_data

    def build(device: SeneyeDevice) -> list[SwitchEntity]:
        # Only when the payload carries maintenance state: without
        # a known current state a toggle could flip it the wrong
        # way, so no switch is offered at all.
        if device.maintenance_active is None:
            return []
        return [
            SeneyeMaintenanceSwitch(coordinator, entry, device.device_id)
        ]

    async_add_discovered_entities(entry, coordinator, async_add_entities, build)


class SeneyeMaintenanceSwitch(SeneyeEntity, SwitchEntity):
    """Maintenance mode on/off for one tank."""

    _attr_name = "Maintenance"
    _attr_icon = "mdi:bell-off-outline"

    def __init__(
        self,
        coordinator: SeneyeCoordinator,
        entry: ConfigEntry,
        device_id: str,
    ) -> None:
        super().__init__(coordinator, entry, device_id, "maintenance_switch")

    @property
    def available(self) -> bool:
        device = self.device
        return (
            super().available
            and device is not None
            and device.maintenance_active is not None
        )

    @property
    def is_on(self) -> bool | None:
        device = self.device
        if device is None:
            return None
        return device.maintenance_active

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        device = self.device
        if device is None or device.maintenance_ends is None:
            return {}
        return {"maintenance_ends": device.maintenance_ends.isoformat()}

    async def _async_set(self, desired: bool) -> None:
        try:
            await self.coordinator.async_set_maintenance(
                self._device_id, desired
            )
        except SeneyeError as err:
            raise HomeAssistantError(str(err)) from None
        self.async_write_ha_state()

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._async_set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._async_set(False)
