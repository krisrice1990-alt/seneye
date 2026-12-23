"""Image platform for Seneye: the light spectrum bars.

Seneye reports only red/green/blue percentages (see web.py),
no wavelength data, so the picture is three bars at exactly
those values — nothing modelled or weighted. An image
entity is used because HA's markdown card strips inline
SVG; the generated dashboard shows this with a built-in
picture-entity card. The entity unique ids still end in
"spectrum_curve" from an earlier version, kept so existing
dashboards keep working; the picture itself is bars.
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
from .entity import (
    SeneyeEntity,
    async_add_discovered_entities,
    current_model_allows,
)
from .web import spectrum_is_fresh, spectrum_svg


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: SeneyeCoordinator = entry.runtime_data
    if validate_spectrum(entry.options.get(CONF_SPECTRUM)) != "on":
        return

    def build(device: SeneyeDevice) -> list[ImageEntity]:
        # Spectrum bar pictures created up front from the
        # model when the option is on: Reef/unknown get the
        # primary plus distinct Lux picture; Home/Pond Lux
        # only (never PAR). Hidden/unavailable until a fresh
        # point for that widget exists.
        home_pond = device.type_code in ("1", "2")
        spectrum = (getattr(coordinator, "spectrum", None) or {}).get(
            device.device_id
        )
        primary = SeneyeSpectrumImage(
            hass, coordinator, entry, device.device_id
        )
        if (
            spectrum is None
            or not spectrum.has_channel()
            or (home_pond and spectrum.source != "lux")
        ):
            primary._attr_entity_registry_visible_default = False
        images = [primary]
        if not home_pond:
            lux = SeneyeSpectrumImage(
                hass, coordinator, entry, device.device_id, lux=True
            )
            lux_reading = (
                getattr(spectrum, "lux_reading", None)
                if spectrum is not None else None
            )
            if lux_reading is None or not lux_reading.has_channel():
                lux._attr_entity_registry_visible_default = False
            images.append(lux)
        return images

    async_add_discovered_entities(entry, coordinator, async_add_entities, build)


class SeneyeSpectrumImage(SeneyeEntity, ImageEntity):
    """Spectrum R/G/B bar picture for one tank.

    Named for the widget that supplied the point — "PAR
    spectrum" only from the PAR widget, "Lux spectrum" only
    from the LUX widget — and renamed if a later fetch's
    source changes. Unavailable when the point is stale,
    undated, or the monitor is known disconnected, out of
    water, or stale: old bars are never served as current.
    """

    _attr_icon = "mdi:chart-bar"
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
        SeneyeEntity.__init__(
            self,
            coordinator,
            entry,
            device_id,
            "lux_spectrum_curve" if lux else "spectrum_curve",
        )
        ImageEntity.__init__(self, hass)
        self._refresh_name()
        self._attr_image_last_updated = self._spectrum_time()

    def _spectrum(self):
        reading = (getattr(self.coordinator, "spectrum", None) or {}).get(
            self._device_id
        )
        if reading is not None and self._lux:
            return getattr(reading, "lux_reading", None)
        return reading

    def _refresh_name(self) -> None:
        spectrum = self._spectrum()
        if self._lux or (
            spectrum is not None and spectrum.source == "lux"
        ):
            self._attr_name = "Lux spectrum"
        elif spectrum is not None and spectrum.source == "par":
            self._attr_name = "PAR spectrum"
        else:
            self._attr_name = "Light spectrum"

    def _spectrum_time(self) -> datetime:
        # Measured time first, then fetch time: never "now",
        # which would claim a fresh picture for an old point.
        # With neither known, the epoch says so honestly and
        # the entity is unavailable (undated point).
        spectrum = self._spectrum()
        if spectrum is not None:
            if spectrum.measured_at is not None:
                return spectrum.measured_at
            if spectrum.fetched_at is not None:
                return spectrum.fetched_at
        last_success = getattr(
            self.coordinator, "spectrum_last_success", None
        )
        if last_success is not None:
            return last_success
        return datetime(1970, 1, 1, tzinfo=timezone.utc)

    @property
    def available(self) -> bool:
        if not super().available:
            return False
        device = self.device
        spectrum = self._spectrum()
        if device is None or spectrum is None:
            return False
        if (
            device.disconnected is True
            or device.out_of_water is True
            or device.is_stale() is True
        ):
            return False
        # Current-model gate: a distinct Lux picture created
        # while the type was unknown goes unavailable once
        # the tank is known Home/Pond (their Lux spectrum is
        # the primary picture), whatever point is cached.
        if not current_model_allows(
            device.type_code, distinct_lux=self._lux
        ):
            return False
        if device.type_code in ("1", "2") and spectrum.source != "lux":
            return False
        return spectrum.has_channel() and spectrum_is_fresh(spectrum)

    @callback
    def _handle_coordinator_update(self) -> None:
        # New spectrum point: tell the frontend to refetch,
        # with the point's own measured/fetch time.
        self._refresh_name()
        self._attr_image_last_updated = self._spectrum_time()
        super()._handle_coordinator_update()

    async def async_image(self) -> bytes | None:
        spectrum = self._spectrum()
        if spectrum is None or not self.available:
            return None
        device = self.device
        kind = self._attr_name.lower()
        title = (
            f"{device.description} {kind}"
            if device is not None
            else self._attr_name
        )
        return spectrum_svg(spectrum, title)
