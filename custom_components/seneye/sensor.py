"""Sensor platform for Seneye.

Includes everything the community YAML package exposed (status
sensor with attributes; temperature/NH3/pH/light with trend, avg,
status, critical_in, advises attributes) plus the readings the YAML
missed: NH4, O2, lux, PAR, Kelvin, slide expiry and days left,
last reading, and the maintenance window when Seneye reports it.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import SLIDE_READINGS, SeneyeDevice
from .const import (
    CONF_CONCENTRATION_UNIT,
    CONF_NH4_UNIT,
    CONF_TEMPERATURE_UNIT,
    validate_concentration_unit,
    validate_nh4_unit,
    validate_temperature_unit,
)
from .coordinator import SeneyeCoordinator
from .entity import SeneyeEntity, async_add_discovered_entities


@dataclass(frozen=True, kw_only=True)
class SeneyeReadingDescription(SensorEntityDescription):
    """Description for one ``exps`` reading."""

    precision: int = 2


READING_DESCRIPTIONS: tuple[SeneyeReadingDescription, ...] = (
    SeneyeReadingDescription(
        key="temperature",
        name="Temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        precision=1,
    ),
    SeneyeReadingDescription(
        key="ph",
        name="pH",
        device_class=SensorDeviceClass.PH,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="pH",
        precision=2,
    ),
    SeneyeReadingDescription(
        key="nh3",
        name="Ammonia (NH3)",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="mg/L",
        precision=3,
    ),
    SeneyeReadingDescription(
        key="nh4",
        name="Ammonium (NH4)",
        state_class=SensorStateClass.MEASUREMENT,
        # Seneye sends NH4 in ppb; options can switch to ppm.
        native_unit_of_measurement="ppb",
        precision=2,
    ),
    SeneyeReadingDescription(
        key="o2",
        name="Oxygen (O2)",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="mg/L",
        precision=1,
    ),
    SeneyeReadingDescription(
        key="light",
        name="Light",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        precision=1,
    ),
    SeneyeReadingDescription(
        key="lux",
        name="Lux",
        device_class=SensorDeviceClass.ILLUMINANCE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="lx",
        precision=0,
    ),
    SeneyeReadingDescription(
        key="par",
        name="PAR",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="µmol/s·m²",
        precision=0,
    ),
    SeneyeReadingDescription(
        key="kelvin",
        name="Kelvin",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="K",
        precision=0,
    ),
)


def _generic_description(key: str) -> SeneyeReadingDescription:
    """Plain sensor for a reading with no known unit or class."""
    name = key.replace("_", " ").replace("-", " ").strip().title()
    return SeneyeReadingDescription(
        key=key,
        name=name or key,
        state_class=SensorStateClass.MEASUREMENT,
        precision=2,
    )


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: SeneyeCoordinator = entry.runtime_data
    concentration_unit = validate_concentration_unit(
        entry.options.get(CONF_CONCENTRATION_UNIT)
    )
    temperature_unit = validate_temperature_unit(
        entry.options.get(CONF_TEMPERATURE_UNIT)
    )
    nh4_unit = validate_nh4_unit(entry.options.get(CONF_NH4_UNIT))

    def with_unit(
        description: SeneyeReadingDescription,
    ) -> SeneyeReadingDescription:
        # NH3/O2: ppm or mg/L, same number either way.
        if description.key in ("nh3", "o2"):
            return replace(
                description,
                native_unit_of_measurement=concentration_unit,
            )
        # NH4: Seneye sends ppb; ppm divides by 1000 (see _convert)
        # and needs more decimals (14.49 ppb = 0.01449 ppm).
        if description.key == "nh4":
            return replace(
                description,
                native_unit_of_measurement=nh4_unit,
                precision=5 if nh4_unit == "ppm" else 2,
            )
        if description.key == "temperature":
            return replace(
                description,
                native_unit_of_measurement=(
                    UnitOfTemperature.FAHRENHEIT
                    if temperature_unit == "°F"
                    else UnitOfTemperature.CELSIUS
                ),
            )
        return description

    def build(device: SeneyeDevice) -> list[SensorEntity]:
        entities: list[SensorEntity] = [
            SeneyeStatusSensor(coordinator, entry, device.device_id),
            SeneyeSlideExpiresSensor(coordinator, entry, device.device_id),
            SeneyeSlideSerialSensor(coordinator, entry, device.device_id),
            SeneyeLastReadingSensor(coordinator, entry, device.device_id),
        ]
        entities.extend(
            SeneyeReadingSensor(coordinator, entry, device.device_id, with_unit(description))
            for description in READING_DESCRIPTIONS
            if description.key in device.readings
        )
        known_keys = {description.key for description in READING_DESCRIPTIONS}
        entities.extend(
            SeneyeReadingSensor(
                coordinator,
                entry,
                device.device_id,
                _generic_description(key),
            )
            for key in sorted(device.readings)
            if key not in known_keys
        )
        # Only when the payload carries the data: slide expiry
        # (or a reported days-left), maintenance window.
        if device.slide_days_left() is not None:
            entities.append(
                SeneyeSlideDaysLeftSensor(
                    coordinator, entry, device.device_id
                )
            )
        if device.maintenance_active is not None:
            entities.append(
                SeneyeMaintenanceEndsSensor(
                    coordinator, entry, device.device_id
                )
            )
        return entities

    async_add_discovered_entities(entry, coordinator, async_add_entities, build)


class SeneyeReadingSensor(SeneyeEntity, SensorEntity):
    """One measured reading (temperature, pH, NH3, ...)."""

    entity_description: SeneyeReadingDescription

    def __init__(
        self,
        coordinator: SeneyeCoordinator,
        entry: ConfigEntry,
        device_id: str,
        description: SeneyeReadingDescription,
    ) -> None:
        super().__init__(coordinator, entry, device_id, description.key)
        self.entity_description = description
        self._attr_suggested_display_precision = description.precision

    @property
    def _reading(self):
        device = self.device
        if device is None:
            return None
        return device.readings.get(self.entity_description.key)

    @property
    def available(self) -> bool:
        device = self.device
        reading = self._reading
        if not super().available or device is None or reading is None:
            return False
        if reading.curr is None:
            return False
        # A disconnected monitor's last values are stale, and pH/NH3
        # stop being recorded when the slide expires or is wrong.
        # Show unavailable rather than a number nobody should trust.
        if device.disconnected or device.out_of_water or device.is_stale():
            return False
        if (
            self.entity_description.key in SLIDE_READINGS
            and device.slide_problem()
        ):
            return False
        return True

    def _convert(self, value: float | None) -> float | None:
        """Convert only where the picked unit changes the number.

        Seneye reports Celsius (°F converts) and NH4 in ppb
        (ppm divides by 1000). Everything else passes through raw.
        """
        if value is None:
            return None
        if (
            self.entity_description.key == "temperature"
            and self.entity_description.native_unit_of_measurement
            == UnitOfTemperature.FAHRENHEIT
        ):
            return value * 9 / 5 + 32
        if (
            self.entity_description.key == "nh4"
            and self.entity_description.native_unit_of_measurement == "ppm"
        ):
            return value / 1000
        return value

    @property
    def native_value(self) -> float | None:
        reading = self._reading
        return self._convert(reading.curr) if reading is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        reading = self._reading
        if reading is None:
            return {}
        attributes: dict[str, Any] = {}
        if reading.trend is not None:
            attributes["trend"] = reading.trend
        if reading.avg is not None:
            attributes["avg"] = self._convert(reading.avg)
        if reading.status is not None:
            attributes["status"] = reading.status
        if reading.critical_in is not None:
            attributes["critical_in"] = reading.critical_in
        if reading.max_value is not None:
            attributes["max_value"] = self._convert(reading.max_value)
        if reading.advises:
            attributes["advises"] = list(reading.advises)
        return attributes



class SeneyeStatusSensor(SeneyeEntity, SensorEntity):
    """Connected/Disconnected, matching the community YAML sensor."""

    _attr_name = "Status"
    _attr_icon = "mdi:fishbowl-outline"

    def __init__(
        self, coordinator: SeneyeCoordinator, entry: ConfigEntry, device_id: str
    ) -> None:
        super().__init__(coordinator, entry, device_id, "status")

    @property
    def native_value(self) -> str | None:
        device = self.device
        return device.status_text if device is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        device = self.device
        if device is None:
            return {}
        attributes: dict[str, Any] = {
            "device_type": device.type_code or None,
            "disconnected": device.disconnected,
            "stale": device.is_stale(),
            "reading_age_minutes": (
                round(device.reading_age().total_seconds() / 60)
                if device.reading_age() is not None
                else None
            ),
            "slide_serial": device.slide_serial,
            "slide_expires": (
                device.slide_expires.isoformat()
                if device.slide_expires is not None
                else None
            ),
            "out_of_water": device.out_of_water,
            "wrong_slide": device.wrong_slide,
            "last_experiment": (
                device.last_experiment.isoformat()
                if device.last_experiment is not None
                else None
            ),
            "slide_days_left": device.slide_days_left(),
            "source": device.source,
            "maintenance_active": device.maintenance_active,
            "maintenance_ends": (
                device.maintenance_ends.isoformat()
                if device.maintenance_ends is not None
                else None
            ),
        }
        for key, value in device.extra_status.items():
            attributes.setdefault(key, value)
        return attributes


class _SeneyeDiagnosticSensor(SeneyeEntity, SensorEntity):
    _attr_entity_category = EntityCategory.DIAGNOSTIC


class SeneyeSlideExpiresSensor(_SeneyeDiagnosticSensor):
    _attr_name = "Slide expires"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(
        self, coordinator: SeneyeCoordinator, entry: ConfigEntry, device_id: str
    ) -> None:
        super().__init__(coordinator, entry, device_id, "slide_expires")

    @property
    def native_value(self) -> datetime | None:
        device = self.device
        return device.slide_expires if device is not None else None


class SeneyeSlideSerialSensor(_SeneyeDiagnosticSensor):
    _attr_name = "Slide serial"

    def __init__(
        self, coordinator: SeneyeCoordinator, entry: ConfigEntry, device_id: str
    ) -> None:
        super().__init__(coordinator, entry, device_id, "slide_serial")

    @property
    def native_value(self) -> str | None:
        device = self.device
        return device.slide_serial if device is not None else None


class SeneyeLastReadingSensor(_SeneyeDiagnosticSensor):
    _attr_name = "Last reading"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(
        self, coordinator: SeneyeCoordinator, entry: ConfigEntry, device_id: str
    ) -> None:
        super().__init__(coordinator, entry, device_id, "last_reading")

    @property
    def native_value(self) -> datetime | None:
        device = self.device
        return device.last_experiment if device is not None else None


class SeneyeSlideDaysLeftSensor(_SeneyeDiagnosticSensor):
    """Whole days until the slide expires."""

    _attr_name = "Slide days left"
    _attr_native_unit_of_measurement = "d"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(
        self, coordinator, entry: ConfigEntry, device_id: str
    ) -> None:
        super().__init__(coordinator, entry, device_id, "slide_days_left")

    @property
    def native_value(self) -> int | None:
        device = self.device
        return device.slide_days_left() if device is not None else None


class SeneyeMaintenanceEndsSensor(_SeneyeDiagnosticSensor):
    """When the current maintenance window ends."""

    _attr_name = "Maintenance ends"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(
        self, coordinator, entry: ConfigEntry, device_id: str
    ) -> None:
        super().__init__(coordinator, entry, device_id, "maintenance_ends")

    @property
    def available(self) -> bool:
        device = self.device
        return (
            super().available
            and device is not None
            and device.maintenance_active is not None
        )

    @property
    def native_value(self) -> datetime | None:
        device = self.device
        return device.maintenance_ends if device is not None else None
