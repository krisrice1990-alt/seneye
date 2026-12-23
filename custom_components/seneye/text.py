"""Text platform for Seneye (slide activation).

Type the code from a new slide packet and set the value: that
activates the slide on that tank, the same call the Seneye app
makes after scanning the packet QR code or manual entry. The code
is sent to Seneye once and never stored as entity state.
The field uses password mode so the code is not shown in
plain text; an unknown code is rejected by Seneye and the
error is shown, never silently accepted.
"""

from __future__ import annotations

from homeassistant.components.text import TextEntity, TextMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity import EntityCategory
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

    def build(device: SeneyeDevice) -> list[TextEntity]:
        return [SeneyeSlideCodeText(coordinator, entry, device.device_id)]

    async_add_discovered_entities(entry, coordinator, async_add_entities, build)


class SeneyeSlideCodeText(SeneyeEntity, TextEntity):
    """Enter a slide packet code to activate that slide."""

    _attr_name = "Activate slide"
    _attr_icon = "mdi:barcode-scan"
    _attr_entity_category = EntityCategory.CONFIG
    # Password mode: the packet code is a credential-like
    # one-time code; never show it in plain text on screen.
    _attr_mode = TextMode.PASSWORD
    _attr_native_max = 128
    _attr_native_min = 1
    # Never echo a typed code back as state.
    _attr_native_value = None

    def __init__(
        self,
        coordinator: SeneyeCoordinator,
        entry: ConfigEntry,
        device_id: str,
    ) -> None:
        super().__init__(coordinator, entry, device_id, "activate_slide")

    @property
    def native_value(self) -> None:
        return None

    async def async_set_value(self, value: str) -> None:
        try:
            result = await self.coordinator.async_activate_slide(
                self._device_id, value
            )
        except SeneyeError as err:
            raise HomeAssistantError(str(err)) from None
        self.async_write_ha_state()
        if getattr(result, "confirmed", None) is not True:
            # Seneye accepted the code but no follow-up poll
            # showed this slide's serial. Presenting that as
            # plain success would be fake confirmation, so
            # say exactly what is known. The code may still
            # land as the device synchronises.
            raise HomeAssistantError(
                "Seneye accepted the slide activation, but "
                "the follow-up poll has not confirmed the "
                "new slide yet; wait a few minutes and check "
                "the slide serial before entering the code "
                "again"
            )
