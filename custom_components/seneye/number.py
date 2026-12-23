"""Number platform for Seneye (user-limit setting tweaks).

One number setting per user-limit line on the device page, so
the user can set their own limits and the dashboard graph
lines move. These are settings, not measurements. While the
preset is unconfirmed they are labelled as such and nothing
judges against them until the user confirms a preset in
Configure -> Safety ranges (tweaking a number alone does not
confirm the preset).
Values persist through Home Assistant's restore-state: the
canonical value and the preset name ride in the entity
attributes, so a restart or a unit change keeps the tweak, but
picking a different preset in options resets every line to that
preset. Storing them in config entry options instead would
reload the whole entry on every tweak (the options update
listener), which is why restore-state is used. Each tweak
(and each restore) also refreshes the settings-backup
snapshot, whose copy of the options carries the tweaks, so
removing and restoring the entry brings them back too.
"""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .api import SeneyeDevice
from .backup import async_save_snapshot
from .const import (
    CONF_CONCENTRATION_UNIT,
    CONF_GRAPH_RANGES,
    CONF_TEMPERATURE_UNIT,
    RANGE_LINE_BOUNDS,
    RANGE_LINE_PAIRS,
    RANGE_LINES,
    graph_ranges_confirmed,
    range_limit_attributes,
    validate_concentration_unit,
    validate_graph_ranges,
    validate_range_value,
    validate_temperature_unit,
)
from .coordinator import SeneyeCoordinator
from .entity import (
    SeneyeEntity,
    async_add_discovered_entities,
    reading_is_available,
)
from .ranges import range_value, set_range_value, to_canonical, to_display

_LOGGER = logging.getLogger(__name__)

# Line key -> number setting name on the device page.
_LINE_NAMES = {
    "temperature_safe_min": "Temperature user limit min setting",
    "temperature_safe_max": "Temperature user limit max setting",
    "ph_safe_min": "pH user limit min setting",
    "ph_safe_max": "pH user limit max setting",
    "nh3_safe_max": "Ammonia (NH3) user limit max setting",
    "o2_safe_min": "Oxygen (O2) user limit min setting",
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
    ranges_confirmed = graph_ranges_confirmed(entry.options)
    if graph_ranges == "off":
        return
    concentration_unit = validate_concentration_unit(
        entry.options.get(CONF_CONCENTRATION_UNIT)
    )
    temperature_unit = validate_temperature_unit(
        entry.options.get(CONF_TEMPERATURE_UNIT)
    )

    def build(device: SeneyeDevice) -> list[NumberEntity]:
        # Standard water limit settings up front (so device
        # triggers and the device page are complete from the
        # start), hidden while their reading is unreported.
        entities = []
        for reading_key, line_keys in RANGE_LINES.items():
            for line_key in line_keys:
                entity = SeneyeRangeNumber(
                    coordinator,
                    entry,
                    device.device_id,
                    line_key,
                    preset=graph_ranges,
                    confirmed=ranges_confirmed,
                    reading_key=reading_key,
                    concentration_unit=concentration_unit,
                    temperature_unit=temperature_unit,
                )
                if reading_key not in device.readings:
                    entity._attr_entity_registry_visible_default = (
                        False
                    )
                entities.append(entity)
        return entities

    async_add_discovered_entities(entry, coordinator, async_add_entities, build)


class SeneyeRangeNumber(SeneyeEntity, NumberEntity, RestoreEntity):
    """Tweakable setting value for one user-limit graph line."""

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
        confirmed: bool = False,
        reading_key: str | None = None,
        concentration_unit: str,
        temperature_unit: str,
    ) -> None:
        super().__init__(
            coordinator, entry, device_id, f"{line_key}_setting"
        )
        self._line_key = line_key
        self._preset = preset
        self._confirmed = confirmed
        self._reading_key = reading_key
        self._temperature_unit = temperature_unit
        self._attr_name = _LINE_NAMES[line_key] + (
            "" if confirmed else " (unconfirmed)"
        )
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
        # Follows the reading it belongs to, not just its
        # presence: a deleted tank, failed cloud poll, or
        # known disconnected/out-of-water monitor (or a
        # slide problem for pH/NH3) makes the setting
        # unavailable exactly like the reading, never a
        # forever-available constant.
        return super().available and reading_is_available(
            self.device, self._reading_key
        )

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
        # Provenance rides along so cards/blueprints/triggers
        # can refuse to judge an unconfirmed suggestion.
        return {
            "canonical_value": self._canonical(),
            **range_limit_attributes(
                self._preset, self._confirmed, self._line_key
            ),
        }

    async def _async_refresh_backup(self) -> None:
        """Refresh the settings-backup snapshot after a tweak.

        Best-effort: the tweak itself already applied (and
        restore-state keeps it across restarts), so a backup
        failure only warns. Skipped when the entity is not in
        Home Assistant yet or the coordinator has no entry.
        """
        hass = getattr(self, "hass", None)
        entry = getattr(self.coordinator, "entry", None)
        if hass is None or entry is None:
            return
        try:
            await async_save_snapshot(hass, entry)
        except Exception:  # noqa: BLE001 - backup is best-effort
            _LOGGER.warning(
                "Could not save the Seneye settings backup"
            )

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is None:
            return
        attributes = last_state.attributes or {}
        stored_preset = attributes.get("preset")
        # Confirming the suggested preset (unconfirmed -> reef)
        # keeps tweaks, and a pre-confirmation Reef tweak also
        # survives the upgrade to the unconfirmed suggestion
        # (same numbers); switching to a different preset
        # resets them to that preset.
        same_values = stored_preset == self._preset or {
            stored_preset, self._preset
        } == {"unconfirmed", "reef"}
        if not same_values:
            # Preset changed since the tweak: preset values win.
            return
        restored = validate_range_value(
            self._line_key, attributes.get("canonical_value")
        )
        if restored is not None:
            # A restored tweak must not invert its pair: check
            # against the sibling's current value (preset, a
            # backup-seeded tweak, or a sibling restored
            # first). An inverted restore is reset to the
            # preset/sibling-safe value already in place,
            # never applied backwards.
            for min_key, max_key in RANGE_LINE_PAIRS:
                if self._line_key == min_key:
                    sibling = range_value(
                        self.coordinator,
                        self._device_id,
                        max_key,
                        self._preset,
                    )
                    if restored >= sibling:
                        _LOGGER.warning(
                            "Seneye restored user limit min "
                            "would invert its pair; resetting "
                            "that line to the preset"
                        )
                        return
                elif self._line_key == max_key:
                    sibling = range_value(
                        self.coordinator,
                        self._device_id,
                        min_key,
                        self._preset,
                    )
                    if restored <= sibling:
                        _LOGGER.warning(
                            "Seneye restored user limit max "
                            "would invert its pair; resetting "
                            "that line to the preset"
                        )
                        return
            set_range_value(
                self.coordinator, self._device_id, self._line_key, restored
            )
            # The restored tweak may be newer than the backup
            # snapshot (e.g. it was made before tweaks were
            # carried in the snapshot): refresh it now.
            await self._async_refresh_backup()

    async def async_set_native_value(self, value: float) -> None:
        canonical = to_canonical(
            self._line_key, float(value), self._temperature_unit
        )
        clamped = validate_range_value(self._line_key, canonical)
        if clamped is None:
            raise HomeAssistantError("That range value is not a number")
        # Min must stay below max, or the lines cross and the
        # user-limit zone reads backwards.
        for min_key, max_key in RANGE_LINE_PAIRS:
            if self._line_key == min_key:
                sibling = range_value(
                    self.coordinator, self._device_id, max_key, self._preset
                )
                if clamped >= sibling:
                    raise HomeAssistantError(
                        "User limit min must be below user "
                        "limit max"
                    )
            elif self._line_key == max_key:
                sibling = range_value(
                    self.coordinator, self._device_id, min_key, self._preset
                )
                if clamped <= sibling:
                    raise HomeAssistantError(
                        "User limit max must be above user "
                        "limit min"
                    )
        set_range_value(
            self.coordinator, self._device_id, self._line_key, clamped
        )
        self.async_write_ha_state()
        await self._async_refresh_backup()
