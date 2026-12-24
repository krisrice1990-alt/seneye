"""Sensor platform for Seneye.

Includes everything the community YAML package exposed (status
sensor with attributes; temperature/NH3/pH/light with trend, avg,
status, critical_in, advises attributes) plus the readings the YAML
missed: NH4, O2, lux, PAR, Kelvin, slide expiry and days left,
last reading, and the maintenance window when Seneye reports it.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone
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

from .api import Reading, SeneyeDevice
from .const import (
    CONF_CONCENTRATION_UNIT,
    CONF_GRAPH_RANGES,
    CONF_SPECTRUM,
    CONF_NH4_DECIMALS,
    CONF_NH4_UNIT,
    CONF_TEMPERATURE_UNIT,
    RANGE_LINE_NAMES,
    RANGE_LINES,
    graph_ranges_confirmed,
    range_limit_attributes,
    validate_concentration_unit,
    validate_graph_ranges,
    validate_nh4_decimals,
    validate_nh4_unit,
    validate_spectrum,
    validate_temperature_unit,
)
from .coordinator import SeneyeCoordinator
from .entity import (
    SeneyeEntity,
    async_add_discovered_entities,
    current_model_allows,
    reading_is_available,
)
from .ranges import range_value, to_display
from .web import spectrum_is_fresh


@dataclass(frozen=True, kw_only=True)
class SeneyeReadingDescription(SensorEntityDescription):
    """Description for one ``exps`` reading.

    ``precision`` is only a display hint. None means no hint:
    Home Assistant shows the number exactly as Seneye
    reported it. Light readings use None — a precision of 0
    rounded a reported 50.6% to 51 on screen.
    """

    precision: int | None = 2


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
        # pH is unitless in HA: a "pH" unit is invalid for
        # the PH device class and logs a warning. The card
        # still labels the tile pH. Existing statistics
        # recorded under the old unit may need HA's
        # Settings -> Tools -> Statistics fix.
        native_unit_of_measurement=None,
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
        precision=None,
    ),
    SeneyeReadingDescription(
        key="lux",
        name="Lux",
        device_class=SensorDeviceClass.ILLUMINANCE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="lx",
        precision=None,
    ),
    SeneyeReadingDescription(
        key="par",
        name="PAR",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="µmol/s·m²",
        precision=None,
    ),
    SeneyeReadingDescription(
        key="kelvin",
        name="Kelvin",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="K",
        precision=None,
    ),
)


# Spectrum channel key -> attribute on web.SpectrumReading.
SPECTRUM_CHANNELS = {
    "light_red": "red",
    "light_green": "green",
    "light_blue": "blue",
    "lux_light_red": "red",
    "lux_light_green": "green",
    "lux_light_blue": "blue",
}

SPECTRUM_DESCRIPTIONS: tuple[SeneyeReadingDescription, ...] = (
    SeneyeReadingDescription(
        key="light_red",
        name="Light red",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        precision=None,
        icon="mdi:circle",
    ),
    SeneyeReadingDescription(
        key="light_green",
        name="Light green",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        precision=None,
        icon="mdi:circle",
    ),
    SeneyeReadingDescription(
        key="light_blue",
        name="Light blue",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        precision=None,
        icon="mdi:circle",
    ),
)

# Distinct LUX-widget spectrum channels, only created when the
# board exposed both widgets (see web.SpectrumReading.lux_reading).
LUX_SPECTRUM_DESCRIPTIONS: tuple[SeneyeReadingDescription, ...] = (
    SeneyeReadingDescription(
        key="lux_light_red",
        name="Lux light red",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        precision=None,
        icon="mdi:circle",
    ),
    SeneyeReadingDescription(
        key="lux_light_green",
        name="Lux light green",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        precision=None,
        icon="mdi:circle",
    ),
    SeneyeReadingDescription(
        key="lux_light_blue",
        name="Lux light blue",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        precision=None,
        icon="mdi:circle",
    ),
)


def _generic_description(key: str) -> SeneyeReadingDescription:
    """Plain sensor for a reading with no known unit or class.

    Created only if a payload actually reports the key —
    never calculated or invented here. That includes PUR:
    Seneye's own apps calculate it, no cloud payload seen
    carries it, and if one ever does it surfaces here as a
    plain generic reading.
    """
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
    nh4_decimals = validate_nh4_decimals(
        entry.options.get(CONF_NH4_DECIMALS)
    )
    graph_ranges = validate_graph_ranges(
        entry.options.get(CONF_GRAPH_RANGES)
    )
    ranges_confirmed = graph_ranges_confirmed(entry.options)
    spectrum_enabled = (
        validate_spectrum(entry.options.get(CONF_SPECTRUM)) == "on"
    )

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
        # and needs three more decimals (14.49 ppb = 0.01449 ppm).
        # The rounding pick is decimal places in ppb.
        if description.key == "nh4":
            return replace(
                description,
                native_unit_of_measurement=nh4_unit,
                precision=nh4_decimals + (3 if nh4_unit == "ppm" else 0),
            )
        if description.key == "temperature":
            # Native value/unit stay Celsius (what Seneye
            # reports); the picked unit is the suggested
            # display unit and Home Assistant converts once.
            # Pre-converting to Fahrenheit with a Fahrenheit
            # native unit made HA convert again to the system
            # unit, so the pick was ignored (or doubled)
            # whenever it differed from the system unit, and
            # limit numbers (not converted by HA) disagreed
            # with the reading. Stored limits are canonical
            # Celsius and are untouched by this. The registry
            # unit for these entities is synced to the pick
            # at setup (entity.async_repair_registry_entities)
            # so changing the pick takes effect on existing
            # entities, whose suggested unit HA would
            # otherwise keep from first creation.
            return replace(
                description,
                native_unit_of_measurement=(
                    UnitOfTemperature.CELSIUS
                ),
                suggested_unit_of_measurement=(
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
        # Model metric sets: Reef has PAR/Lux/Kelvin and no
        # Light; Home/Pond have Light and no PAR (Lux/Kelvin
        # only when that tank reports them, which the readings
        # check already enforces). A foreign reading key in a
        # payload never becomes a sensor for the wrong model.
        def model_allows(key: str) -> bool:
            return current_model_allows(device.type_code, key)

        # Standard set per model, created up front: Reef
        # PAR/Lux/Kelvin + water (no Light); Home/Pond Light
        # + water + Lux/Kelvin (no PAR). A reading Seneye
        # has not reported yet is visible and unavailable
        # (unknown), never a fake value, and starts
        # reporting without a reload when it appears.
        for description in READING_DESCRIPTIONS:
            if not model_allows(description.key):
                continue
            entity = SeneyeReadingSensor(
                coordinator, entry, device.device_id,
                with_unit(description),
            )
            entities.append(entity)
        # User-limit lines for the dashboard graphs: constant
        # sensors the history-graph overlays on the reading.
        # Standard lines up front (hidden graph helpers),
        # for the readings this model has. While the
        # preset is unconfirmed the lines still exist, named
        # and attributed as an unconfirmed suggestion, but
        # nothing judges against them.
        if graph_ranges != "off":
            for reading_key, line_keys in RANGE_LINES.items():
                if not model_allows(reading_key):
                    continue
                reading_description = with_unit(
                    next(
                        description
                        for description in READING_DESCRIPTIONS
                        if description.key == reading_key
                    )
                )
                entities.extend(
                    SeneyeRangeSensor(
                        coordinator,
                        entry,
                        device.device_id,
                        replace(
                            reading_description,
                            key=line_key,
                            # A user-set limit is not a
                            # measurement: no state_class, so
                            # no long-term statistics pretend
                            # Seneye measured this constant.
                            state_class=None,
                            name=(
                                RANGE_LINE_NAMES[line_key]
                                + (
                                    ""
                                    if ranges_confirmed
                                    else " (unconfirmed)"
                                )
                            ),
                        ),
                        preset=graph_ranges,
                        confirmed=ranges_confirmed,
                        reading_key=reading_key,
                        temperature_unit=temperature_unit,
                        nh4_unit=nh4_unit,
                    )
                    for line_key in line_keys
                )
        # Light spectrum red/green/blue % from the seneye.me
        # website, created up front from the model when the
        # option is on: one RAW RGB set only — Reef gets the
        # PAR spectrum (the distinct Lux set reported the
        # same percentages and is no longer created; stale
        # registry entries are removed at setup), Home/Pond
        # get Lux spectrum only (never PAR). Only a tank
        # whose model is not known yet also gets the distinct
        # Lux set, so a Lux point is not lost before the type
        # lands; it goes unavailable and is cleaned up once
        # the tank is known Reef. Channels with no current
        # point are visible/unavailable, never fake values,
        # and report when the website fetch lands. (They are
        # created before that fetch, so hiding them until
        # data existed hid them forever — see entity.py.)
        home_pond = device.type_code in ("1", "2")
        if spectrum_enabled:
            entities.extend(
                SeneyeSpectrumSensor(
                    coordinator, entry, device.device_id, description
                )
                for description in SPECTRUM_DESCRIPTIONS
            )
            if not home_pond and device.type_code != "3":
                entities.extend(
                    SeneyeSpectrumSensor(
                        coordinator,
                        entry,
                        device.device_id,
                        description,
                        lux=True,
                    )
                    for description in LUX_SPECTRUM_DESCRIPTIONS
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
            if key not in known_keys and model_allows(key)
        )
        # Standard diagnostic set up front: slide days and
        # maintenance ends exist and are visible from the
        # start (unknown while Seneye has not reported them,
        # not absent until a lucky poll creates them).
        entities.append(
            SeneyeSlideDaysLeftSensor(
                coordinator, entry, device.device_id
            )
        )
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
        if description.precision is not None:
            self._attr_suggested_display_precision = (
                description.precision
            )

    @property
    def _reading(self):
        device = self.device
        if device is None:
            return None
        reading = device.readings.get(
            self.entity_description.key)
        if (
            self.entity_description.key == "kelvin"
            and (reading is None or reading.curr is None)
            and device.kelvin_is_dark()
        ):
            # Lights off and Seneye omitted Kelvin while
            # the other readings arrived: 0 K (v0.5.31).
            return Reading("kelvin", curr=0.0)
        return reading

    @property
    def available(self) -> bool:
        # Shared rule (entity.reading_is_available): the
        # user-limit lines/settings tied to this reading
        # follow exactly this availability.
        return super().available and reading_is_available(
            self.device, self.entity_description.key
        )

    def _convert(self, value: float | None) -> float | None:
        """Native value: convert only NH4 ppb -> ppm.

        Temperature stays Celsius native; Home Assistant
        converts it once to the suggested/registry unit
        (the user's pick). Everything else passes raw.
        """
        if value is None:
            return None
        if self.entity_description.key == "nh4":
            if (
                self.entity_description.native_unit_of_measurement
                == "ppm"
            ):
                value = value / 1000
            # Raw state: the rounding pick is a display hint
            # only; the state/history keep Seneye's exact
            # reported number.
            return value
        # Kelvin 0 is darkness (lights off) and stays 0
        # (v0.5.31, reporter ask) instead of unknown; the
        # kelvin_note attribute says what the 0 means.
        return value

    def _attribute_value(
        self, value: float | None
    ) -> float | None:
        """Avg/max attribute in the displayed unit.

        Home Assistant converts the state, never attributes,
        so a Fahrenheit pick converts these here to match
        the state the user sees.
        """
        converted = self._convert(value)
        if converted is None:
            return None
        if (
            self.entity_description.key == "temperature"
            and getattr(
                self.entity_description,
                "suggested_unit_of_measurement",
                None,
            )
            == UnitOfTemperature.FAHRENHEIT
        ):
            return converted * 9 / 5 + 32
        return converted

    @property
    def native_value(self) -> float | None:
        reading = self._reading
        return self._convert(reading.curr) if reading is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        device = self.device
        reading = self._reading
        if device is None or reading is None:
            return {}
        # Real experiment time/age on every reading, None when
        # Seneye did not report it: unknown freshness is shown as
        # unknown, never as fresh. This is what lets a non-slide
        # reading stay available with an old last_experiment
        # without pretending the value is newly measured.
        age = device.reading_age()
        attributes: dict[str, Any] = {
            "last_experiment": (
                device.last_experiment.isoformat()
                if device.last_experiment is not None
                else None
            ),
            "reading_age_minutes": (
                round(age.total_seconds() / 60)
                if age is not None
                else None
            ),
            "stale": device.is_stale(),
            # Judgement gate: stale/disconnected readings
            # must not be judged as live (banner, blueprint,
            # card), and maintenance suppresses alerts while
            # it is on. Both ride on every reading so a
            # consumer needs no second entity lookup.
            "live": device.reading_is_live(
                self.entity_description.key
            ),
            "maintenance_active": device.maintenance_active,
        }
        if self.entity_description.key in ("nh3", "o2"):
            attributes["unit_note"] = (
                "ppm and mg/L are approximately 1:1 in water; "
                "the number is Seneye's, only the label follows "
                "the unit pick"
            )
        if self.entity_description.key == "kelvin":
            attributes["kelvin_note"] = (
                "0 means darkness (lights off), not a "
                "measured colour temperature"
            )
        if reading.avg is not None or reading.max_value is not None:
            attributes["avg_max_unit"] = (
                "assumed the same unit as the current reading; "
                "Seneye does not label avg/max units"
            )
        if self.entity_description.key in ("nh4", "o2"):
            # README: NH4/O2 are calculated by Seneye. Nothing in
            # the code, comments, README or tests says that
            # calculation is fed by the slide, so they are not
            # slide-gated; the source is labelled as reported
            # rather than presented as a direct measurement.
            attributes["source"] = "calculated by Seneye"
        if reading.trend is not None:
            attributes["trend"] = reading.trend
            attributes["trend_meaning"] = (
                "rising" if reading.trend > 0
                else "falling" if reading.trend < 0
                else "steady"
            )
        if reading.avg is not None:
            attributes["avg"] = self._attribute_value(reading.avg)
        if reading.status is not None:
            attributes["status"] = reading.status
            attributes["status_meaning"] = (
                "Seneye status code as reported; Seneye does "
                "not document its meaning here"
            )
        if reading.critical_in is not None:
            attributes["critical_in"] = reading.critical_in
            attributes["critical_in_meaning"] = (
                "Seneye critical_in code as reported; units/"
                "meaning not documented by Seneye here"
            )
        if reading.max_value is not None:
            attributes["max_value"] = self._attribute_value(reading.max_value)
        if reading.advises:
            attributes["advises"] = list(reading.advises)
        return attributes



class SeneyeSpectrumSensor(SeneyeEntity, SensorEntity):
    """One light spectrum channel (red/green/blue %) from seneye.me.

    Visible reading, not diagnostic. The entity is named for
    the widget that supplied the point — "PAR light red" only
    from the PAR widget, "Lux light red" only from the LUX
    widget — and renamed if a later fetch's source changes.
    Unavailable whenever there is no current point for this
    tank: no spectrum, this channel not reported, the point
    stale/undated/future, or the monitor known disconnected,
    out of water, or stale. Core readings are never affected
    by spectrum failures.
    """

    entity_description: SeneyeReadingDescription

    def __init__(
        self,
        coordinator: SeneyeCoordinator,
        entry: ConfigEntry,
        device_id: str,
        description: SeneyeReadingDescription,
        *,
        lux: bool = False,
    ) -> None:
        super().__init__(coordinator, entry, device_id, description.key)
        self.entity_description = description
        self._lux = lux
        self._refresh_name()

    @property
    def _spectrum(self):
        reading = (getattr(self.coordinator, "spectrum", None) or {}).get(
            self._device_id
        )
        if reading is not None and self._lux:
            return getattr(reading, "lux_reading", None)
        return reading

    def _refresh_name(self) -> None:
        spectrum = self._spectrum
        channel = SPECTRUM_CHANNELS[
            self.entity_description.key
        ].capitalize()
        if self._lux or (
            spectrum is not None and spectrum.source == "lux"
        ):
            self._attr_name = f"Lux light {channel.lower()}"
        elif spectrum is not None and spectrum.source == "par":
            self._attr_name = f"PAR light {channel.lower()}"
        else:
            # No current point: neutral name, never a guessed
            # PAR/Lux title.
            self._attr_name = f"Light {channel.lower()}"

    def _handle_coordinator_update(self) -> None:
        self._refresh_name()
        super()._handle_coordinator_update()

    @property
    def available(self) -> bool:
        if not super().available:
            return False
        device = self.device
        spectrum = self._spectrum
        if device is None or spectrum is None:
            return False
        if (
            device.disconnected is True
            or device.out_of_water is True
            or device.is_stale() is True
        ):
            return False
        # Current-model gate: distinct Lux channels created
        # while the type was unknown go unavailable once the
        # tank is known Home/Pond (their Lux spectrum is the
        # primary one), whatever point is cached.
        if not current_model_allows(
            device.type_code,
            self.entity_description.key,
            distinct_lux=self._lux,
        ):
            return False
        # Home/Pond spectrum is Lux only: a PAR-widget point
        # is never shown for them, even though the standard
        # entities exist up front.
        if device.type_code in ("1", "2") and spectrum.source != "lux":
            return False
        if not spectrum_is_fresh(spectrum):
            return False
        return (
            getattr(
                spectrum,
                SPECTRUM_CHANNELS[self.entity_description.key],
                None,
            )
            is not None
        )

    @property
    def force_update(self) -> bool:
        # Spectrum percentages sit constant for hours; without
        # force_update the recorder holds a single point and
        # the RGB history graph draws no lines (tester
        # screenshot, 2026-12-22). But forcing writes of a
        # stale point would draw history Seneye never
        # reported, so only a currently-available (fresh)
        # point is force-written; a stale one goes
        # unavailable and writes no value at all.
        return self.available

    @property
    def native_value(self) -> float | None:
        spectrum = self._spectrum
        if spectrum is None:
            return None
        return getattr(
            spectrum, SPECTRUM_CHANNELS[self.entity_description.key]
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        spectrum = self._spectrum
        status = getattr(
            self.coordinator, "spectrum_status", None
        )
        reason = (
            status(self._device_id)
            if callable(status)
            else "no spectrum point for this tank yet"
        )
        if spectrum is None:
            # Unavailable with the real reason, so the card
            # and device page say why instead of a bare
            # unavailable with no explanation.
            return {
                "source": "seneye.me website",
                "spectrum_status": reason,
            }
        attributes: dict[str, Any] = {
            "source": "seneye.me website",
            # Which widget supplied this point: the card
            # titles its curve from this, never from a guess.
            "widget": spectrum.source,
            "stale": not spectrum_is_fresh(spectrum),
            "spectrum_status": reason,
        }
        if spectrum.kelvin_colour is not None:
            attributes["kelvin_colour"] = spectrum.kelvin_colour
        if spectrum.kelvin_measured_at is not None:
            attributes["kelvin_measured_at"] = (
                spectrum.kelvin_measured_at.isoformat()
            )
        if spectrum.measured_at is not None:
            attributes["measured_at"] = (
                spectrum.measured_at.isoformat()
            )
            attributes["measured_age_minutes"] = (
                datetime.now(timezone.utc) - spectrum.measured_at
            ).total_seconds() / 60
        else:
            attributes["measured_at"] = None
            attributes["measured_age_minutes"] = None
        if spectrum.source_value is not None:
            attributes["source_value"] = spectrum.source_value
        if spectrum.values_unchanged_since is not None:
            attributes["values_unchanged_since"] = (
                spectrum.values_unchanged_since.isoformat()
            )
        if spectrum.fetched_at is not None:
            attributes["fetched_at"] = (
                spectrum.fetched_at.isoformat()
            )
        return attributes


class SeneyeRangeSensor(SeneyeEntity, SensorEntity):
    """One user-limit line for a dashboard graph.

    A constant setting value in the same unit and device class
    as its reading, so the history-graph card can overlay it
    on the reading's graph (the card has no threshold option
    of its own). Hidden diagnostic: it exists for the graph,
    not for dashboards/voice to pick up.

    It is not a measurement: no state_class (no long-term
    statistics for a constant nobody measured) and no
    force_update (no fake history point written every poll;
    the recorder only sees the value when it actually
    changes). Availability follows the tank and the poll,
    exactly like the reading it belongs to: a deleted tank or
    a failed cloud poll makes the line unavailable too, never
    a forever-available constant. Unconfirmed presets are
    labelled in the name and attributes and judge nothing.
    """

    entity_description: SeneyeReadingDescription
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_visible_default = False
    _attr_force_update = False

    def __init__(
        self,
        coordinator: SeneyeCoordinator,
        entry: ConfigEntry,
        device_id: str,
        description: SeneyeReadingDescription,
        *,
        preset: str,
        confirmed: bool = False,
        reading_key: str | None = None,
        temperature_unit: str,
        nh4_unit: str = "ppb",
    ) -> None:
        super().__init__(coordinator, entry, device_id, description.key)
        self.entity_description = description
        self._preset = preset
        self._confirmed = confirmed
        self._reading_key = reading_key
        self._temperature_unit = temperature_unit
        self._nh4_unit = nh4_unit
        if description.precision is not None:
            self._attr_suggested_display_precision = (
                description.precision
            )

    @property
    def available(self) -> bool:
        # Follows the reading it belongs to, not just its
        # presence: a disconnected/out-of-water tank (or a
        # slide problem for pH/NH3) makes the line
        # unavailable exactly like the reading.
        return super().available and reading_is_available(
            self.device, self._reading_key
        )

    @property
    def native_value(self) -> float:
        canonical = range_value(
            self.coordinator,
            self._device_id,
            self.entity_description.key,
            self._preset,
        )
        # Temperature lines stay canonical Celsius native
        # (suggested unit = the pick; HA converts once, the
        # same as the reading). NH4 lines display in the
        # NH4 sensor's ppb/ppm unit, which HA does not
        # convert, so that conversion stays here.
        return to_display(
            self.entity_description.key,
            canonical,
            "°C",
            self._nh4_unit,
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return range_limit_attributes(
            self._preset,
            self._confirmed,
            self.entity_description.key,
        )


class SeneyeStatusSensor(SeneyeEntity, SensorEntity):
    """Connected/Disconnected (community YAML wording).

    Unknown (None) when Seneye did not report the flag; never
    a guessed "Connected". Attributes carry the tri-state
    flags as-is, None included.
    """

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

    def _reported_readings(self, device: SeneyeDevice) -> list[str]:
        """Keys Seneye actually reported for this tank.

        The card editor's reported-set comes from here (and
        from each entity's own state/attributes): standard
        entities exist hidden up front, so existence alone
        must never make the editor offer Home/Pond
        Lux/Kelvin that were never reported. A reported key
        stays listed while its sensor is unavailable (a
        disconnected monitor), and a metric the current
        model does not have is never listed.
        """
        reported = {
            key
            for key in device.readings
            if current_model_allows(device.type_code, key)
        }
        spectrum = (
            getattr(self.coordinator, "spectrum", None) or {}
        ).get(self._device_id)
        if spectrum is not None and spectrum_is_fresh(spectrum):
            if not (
                device.type_code in ("1", "2")
                and spectrum.source != "lux"
            ):
                for key, channel in SPECTRUM_CHANNELS.items():
                    if key.startswith("lux_light_"):
                        continue
                    if getattr(spectrum, channel, None) is not None:
                        reported.add(key)
            lux_reading = getattr(spectrum, "lux_reading", None)
            if (
                lux_reading is not None
                and spectrum_is_fresh(lux_reading)
                and current_model_allows(
                    device.type_code, distinct_lux=True
                )
            ):
                for key, channel in SPECTRUM_CHANNELS.items():
                    if not key.startswith("lux_light_"):
                        continue
                    if (
                        getattr(lux_reading, channel, None)
                        is not None
                    ):
                        reported.add(key)
        return sorted(reported)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        device = self.device
        if device is None:
            return {}
        attributes: dict[str, Any] = {
            "device_type": device.type_code or None,
            "reported_readings": self._reported_readings(device),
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
            "spectrum_enabled": getattr(
                self.coordinator, "spectrum_enabled", None
            ),
            "spectrum_status": (
                self.coordinator.spectrum_status(self._device_id)
                if callable(
                    getattr(
                        self.coordinator, "spectrum_status", None
                    )
                )
                else None
            ),
            "spectrum_boards_found": getattr(
                self.coordinator, "spectrum_boards", None
            ),
            "spectrum_unassigned_tanks": getattr(
                self.coordinator, "spectrum_unassigned", None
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

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        device = self.device
        if device is None:
            return {}
        if device.slide_expires is not None:
            exact = (
                device.slide_expires
                - datetime.now(timezone.utc)
            ).total_seconds() / 86400
            return {
                "exact_days_left": exact,
                "rounding": (
                    "whole days, partial days round up "
                    "(23 hours left shows 1)"
                ),
                "source": "derived from reported slide expiry",
            }
        if device.slide_days_left_reported is not None:
            return {
                "exact_days_left": None,
                "rounding": "as reported by Seneye",
                "source": "reported by Seneye",
            }
        return {
            "exact_days_left": None,
            "rounding": None,
            "source": "not reported by Seneye",
        }


class SeneyeMaintenanceEndsSensor(_SeneyeDiagnosticSensor):
    """When the current maintenance window ends.

    Purpose: the moment Seneye's alert suppression lifts
    on its own, so automations/dashboards can show or wait
    for it. It carries a value only while maintenance is
    known active and Seneye reports an end time still in
    the future. While maintenance is off, unreported, or
    already ended — or active with no end time reported —
    there is no live window, so the state is unknown
    (never a stale/past end time presented as one). The
    entity stays available whenever the tank itself does:
    Seneye payloads that never mention maintenance are
    normal healthy operation, not a failure, so unknown
    must not read as unavailable. Unavailable is reserved
    for a failed poll or a missing tank, like every other
    entity (inherited base availability).
    """

    _attr_name = "Maintenance ends"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(
        self, coordinator, entry: ConfigEntry, device_id: str
    ) -> None:
        super().__init__(coordinator, entry, device_id, "maintenance_ends")

    @property
    def native_value(self) -> datetime | None:
        device = self.device
        if device is None or device.maintenance_active is not True:
            return None
        ends = device.maintenance_ends
        if ends is None:
            return None
        # A reported end already in the past is a stale
        # window (the flag lags the clock): unknown, not a
        # live end time. Parsed ends are UTC-aware; a naive
        # one is read as UTC rather than crashing the state
        # write on the comparison.
        if ends.tzinfo is None:
            ends = ends.replace(tzinfo=timezone.utc)
        if ends <= datetime.now(timezone.utc):
            return None
        return ends

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        device = self.device
        return {
            "maintenance_active": (
                device.maintenance_active
                if device is not None
                else None
            ),
            "purpose": (
                "when Seneye maintenance alert suppression "
                "ends on its own; unknown while maintenance "
                "is off, unreported, or already ended, or "
                "Seneye reports no end time"
            ),
        }
