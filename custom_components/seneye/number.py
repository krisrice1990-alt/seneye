"""Number platform for Seneye (graph range line tweaks).

One number per safe-zone line on the device page, so the user
can set their own ranges and the dashboard graph lines move.
Values persist through Home Assistant's restore-state: the
canonical value and the preset name ride in the entity
attributes, so a restart or a unit change keeps the tweak, but
picking a different preset in options resets every line to that
preset. Storing them in config entry options instead would
reload the whole entry on every tweak (the options update
listener), which is why restore-state is used.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .api import SeneyeDevice
from .const import (
    CONF_CONCENTRATION_UNIT,
    CONF_GRAPH_RANGES,
    CONF_TEMPERATURE_UNIT,
    RANGE_LINE_BOUNDS,
    RANGE_LINE_PAIRS,
    RANGE_LINES,
    validate_concentration_unit,
    validate_graph_ranges,
    validate_range_value,
    validate_temperature_unit,
)
from .coordinator import SeneyeCoordinator
from .entity import SeneyeEntity, async_add_discovered_entities
from .ranges import range_value, set_range_value, to_canonical, to_display

# Line key -> number name on the device page.
_LINE_NAMES = {
    "temperature_safe_min": "Temperature safe min",
    "temperature_safe_max": "Temperature safe max",
    "ph_safe_min": "pH safe min",
    "ph_safe_max": "pH safe max",
    "nh3_safe_max": "Ammonia (NH3) safe max",
    "o2_safe_min": "Oxygen (O2) safe min",
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: SeneyeCoordinator = entry.runtime_data
    graph_ranges = validate_graph_ranges(
        entry.options.get(CONF_GRAPH_RANGES)
    )
    if graph_ranges == "off":
        return
    concentration_unit = validate_concentration_unit(
        entry.options.get(CONF_CONCENTRATION_UNIT)
    )
    temperature_unit = validate_temperature_unit(
        entry.options.get(CONF_TEMPERATURE_UNIT)
    )

    def build(device: SeneyeDevice) -> list[NumberEntity]:
        # Same gate as the line sensors: only readings this
        # device actually reports get range numbers.
        return [
            SeneyeRangeNumber(
                coordinator,
                entry,
                device.device_id,
                line_key,
                preset=graph_ranges,
                concentration_unit=concentration_unit,
                temperature_unit=temperature_unit,
            )
            for reading_key, line_keys in RANGE_LINES.items()
            if reading_key in device.readings
            for line_key in line_keys
        ]

    async_add_discovered_entities(entry, coordinator, async_add_entities, build)


class SeneyeRangeNumber(SeneyeEntity, NumberEntity, RestoreEntity):
    """Tweakable value for one safe-zone graph line."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.BOX
    _attr_icon = "mdi:chart-line-variant"

    def __init__(
        self,
        coordinator: SeneyeCoordinator,
        entry: ConfigEntry,
        device_id: str,
        line_key: str,
        *,
        preset: str,
        concentration_unit: str,
        temperature_unit: str,
    ) -> None:
        super().__init__(
            coordinator, entry, device_id, f"{line_key}_setting"
        )
        self._line_key = line_key
        self._preset = preset
        self._temperature_unit = temperature_unit
        self._attr_name = _LINE_NAMES[line_key]
        # Units mirror the reading options exactly, so the number
        # reads the same as the graph axis it moves.
        if line_key.startswith("temperature_"):
            self._attr_native_unit_of_measurement = temperature_unit
        elif line_key.startswith("ph_"):
            self._attr_native_unit_of_measurement = "pH"
        else:
            self._attr_native_unit_of_measurement = concentration_unit
        low, high, step = RANGE_LINE_BOUNDS[line_key]
        self._attr_native_min_value = to_display(
            line_key, low, temperature_unit
        )
        self._attr_native_max_value = to_display(
            line_key, high, temperature_unit
        )
        # A Celsius step is a smaller Fahrenheit step; keep the
        # box usable in both (0.1 C = 0.18 F, round to 0.1 F).
        self._attr_native_step = (
            step if temperature_unit == "°C" or not line_key.startswith(
                "temperature_"
            ) else 0.1
        )

    @property
    def available(self) -> bool:
        # Local setting: stays usable when the cloud poll fails.
        return True

    def _canonical(self) -> float:
        return range_value(
            self.coordinator, self._device_id, self._line_key, self._preset
        )

    @property
    def native_value(self) -> float:
        return to_display(
            self._line_key, self._canonical(), self._temperature_unit
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        # Restore payload: canonical value + preset it was set
        # under. A different preset on restore means reset.
        return {
            "canonical_value": self._canonical(),
            "preset": self._preset,
        }

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is None:
            return
        attributes = last_state.attributes or {}
        if attributes.get("preset") != self._preset:
            # Preset changed since the tweak: preset values win.
            return
        restored = validate_range_value(
            self._line_key, attributes.get("canonical_value")
        )
        if restored is not None:
            set_range_value(
                self.coordinator, self._device_id, self._line_key, restored
            )

    async def async_set_native_value(self, value: float) -> None:
        canonical = to_canonical(
            self._line_key, float(value), self._temperature_unit
        )
        clamped = validate_range_value(self._line_key, canonical)
        if clamped is None:
            raise HomeAssistantError("That range value is not a number")
        # Min must stay below max, or the lines cross and the
        # "safe zone" reads backwards.
        for min_key, max_key in RANGE_LINE_PAIRS:
            if self._line_key == min_key:
                sibling = range_value(
                    self.coordinator, self._device_id, max_key, self._preset
                )
                if clamped >= sibling:
                    raise HomeAssistantError(
                        "Safe min must be below safe max"
                    )
            elif self._line_key == max_key:
                sibling = range_value(
                    self.coordinator, self._device_id, min_key, self._preset
                )
                if clamped <= sibling:
                    raise HomeAssistantError(
                        "Safe max must be above safe min"
                    )
        set_range_value(
            self.coordinator, self._device_id, self._line_key, clamped
        )
        self.async_write_ha_state()
