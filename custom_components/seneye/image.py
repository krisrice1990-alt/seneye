"""Image platform for Seneye: the light spectrum curve.

The curve is generated here as an SVG from the red/green/blue
percentages read from seneye.me (see web.py), drawn the way
seneye.me draws it: (400,0), (465,blue), (545,green), (620,red),
(700,0) in nm/%. An image entity is used because HA's markdown
card strips inline SVG and the history-graph card cannot draw a
wavelength curve; the generated dashboard shows this with a
built-in picture-entity card.
"""

from __future__ import annotations

from datetime import datetime, timezone

from homeassistant.components.image import ImageEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import SeneyeDevice
from .const import CONF_SPECTRUM, validate_spectrum
from .coordinator import SeneyeCoordinator
from .entity import SeneyeEntity, async_add_discovered_entities
from .web import spectrum_svg


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: SeneyeCoordinator = entry.runtime_data
    if validate_spectrum(entry.options.get(CONF_SPECTRUM)) != "on":
        return

    def build(device: SeneyeDevice) -> list[ImageEntity]:
        # Only once spectrum data was actually found for the tank;
        # appears on a later poll when the website fetch lands.
        if (
            "par" not in device.readings
            and "lux" not in device.readings
        ):
            return []
        if device.device_id not in (getattr(coordinator, "spectrum", None) or {}):
            return []
        return [
            SeneyeSpectrumImage(
                hass, coordinator, entry, device.device_id
            )
        ]

    async_add_discovered_entities(entry, coordinator, async_add_entities, build)


class SeneyeSpectrumImage(SeneyeEntity, ImageEntity):
    """Spectrum curve picture for one tank."""

    _attr_name = "Light spectrum"
    _attr_icon = "mdi:chart-bell-curve"
    _attr_content_type = "image/svg+xml"

    def __init__(
        self,
        hass: HomeAssistant,
        coordinator: SeneyeCoordinator,
        entry: ConfigEntry,
        device_id: str,
    ) -> None:
        SeneyeEntity.__init__(
            self, coordinator, entry, device_id, "spectrum_curve"
        )
        ImageEntity.__init__(self, hass)
        self._attr_image_last_updated = self._spectrum_time()

    def _spectrum(self):
        return (getattr(self.coordinator, "spectrum", None) or {}).get(self._device_id)

    def _spectrum_time(self) -> datetime:
        spectrum = self._spectrum()
        if spectrum is not None and spectrum.measured_at is not None:
            return spectrum.measured_at
        return datetime.now(timezone.utc)

    @property
    def available(self) -> bool:
        return super().available and self._spectrum() is not None

    @callback
    def _handle_coordinator_update(self) -> None:
        # New spectrum point: tell the frontend to refetch.
        self._attr_image_last_updated = self._spectrum_time()
        super()._handle_coordinator_update()

    async def async_image(self) -> bytes | None:
        spectrum = self._spectrum()
        if spectrum is None:
            return None
        device = self.device
        title = (
            f"{device.description} light spectrum"
            if device is not None
            else "Light spectrum"
        )
        return spectrum_svg(spectrum, title)
