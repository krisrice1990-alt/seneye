"""Switch platform for Seneye (maintenance mode).

Maintenance suppresses Seneye email/SMS alerts (out of water,
high/low readings) until it is turned off or Seneye's
maintenance window ends, the same control as the Seneye app
and seneye.me dashboard. The app/dashboard wording suggests
about 3 hours; that duration is unproven here, and the
Maintenance ends sensor shows the end Seneye reports.
Seneye only has a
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
        # Always exposed: some payloads (v1 list) carry no
        # maintenance state, and hiding the switch left users
        # with nothing to add to a card (tester, 2026-12-22).
        # State shows unknown until Seneye reports it or the
        # switch is used; the coordinator handles unknown
        # state safely (toggle answers with the new state).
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
        # Available even when state is unknown (is_on None):
        # turning it on/off is how the state gets learned.
        return super().available and self.device is not None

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
