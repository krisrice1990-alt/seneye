"""Image platform for Seneye: the light spectrum curve.

The curve is generated here as an SVG from the red/green/blue
percentages read from seneye.me (see web.py): the PAR curve
is the two-peak photosynthesis shape and the Lux curve the
single human-eye bell, matching the shapes seneye.me shows. An image entity is used because HA's markdown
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
        spectrum = (getattr(coordinator, "spectrum", None) or {}).get(
            device.device_id
        )
        if spectrum is None:
            return []
        images = [
            SeneyeSpectrumImage(
                hass, coordinator, entry, device.device_id
            )
        ]
        # Distinct Lux curve only when a separate LUX widget
        # reading exists; never a duplicate of the primary.
        if getattr(spectrum, "lux_reading", None) is not None:
            images.append(
                SeneyeSpectrumImage(
                    hass,
                    coordinator,
                    entry,
                    device.device_id,
                    lux=True,
                )
            )
        return images

    async_add_discovered_entities(entry, coordinator, async_add_entities, build)


class SeneyeSpectrumImage(SeneyeEntity, ImageEntity):
    """Spectrum curve picture for one tank."""

    _attr_icon = "mdi:chart-bell-curve"
    _attr_content_type = "image/svg+xml"

    def __init__(
        self,
        hass: HomeAssistant,
        coordinator: SeneyeCoordinator,
        entry: ConfigEntry,
        device_id: str,
        *,
        lux: bool = False,
    ) -> None:
        self._lux = lux
        self._attr_name = "Lux spectrum" if lux else "Light spectrum"
        SeneyeEntity.__init__(
            self,
            coordinator,
            entry,
            device_id,
            "lux_spectrum_curve" if lux else "spectrum_curve",
        )
        ImageEntity.__init__(self, hass)
        self._attr_image_last_updated = self._spectrum_time()

    def _spectrum(self):
        reading = (getattr(self.coordinator, "spectrum", None) or {}).get(
            self._device_id
        )
        if reading is not None and self._lux:
            return getattr(reading, "lux_reading", None)
        return reading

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
        kind = "lux spectrum" if self._lux else "light spectrum"
        title = (
            f"{device.description} {kind}"
            if device is not None
            else kind.capitalize()
        )
        return spectrum_svg(spectrum, title)
