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
listener), which is why restore-state is used.
"""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.number import (
    NumberDeviceClass,
    NumberEntity,
    NumberMode,
)
from homeassistant.const import UnitOfTemperature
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
    CONF_NH4_UNIT,
    CONF_TEMPERATURE_UNIT,
    RANGE_LINE_BOUNDS,
    RANGE_LINE_NAMES,
    RANGE_LINE_PAIRS,
    RANGE_LINES,
    RANGE_PAIRS_ALLOW_EQUAL,
    RANGE_PRESET_VALUES,
    graph_range_values_preset,
    graph_ranges_confirmed,
    range_limit_attributes,
    validate_concentration_unit,
    validate_graph_ranges,
    validate_nh4_unit,
    validate_range_value,
    validate_temperature_unit,
)
from .coordinator import SeneyeCoordinator
from .entity import (
    SeneyeEntity,
    async_add_discovered_entities,
    current_model_allows,
    reading_is_available,
)
from .ranges import range_value, set_range_value, to_canonical, to_display

_LOGGER = logging.getLogger(__name__)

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
    nh4_unit = validate_nh4_unit(entry.options.get(CONF_NH4_UNIT))

    def build(device: SeneyeDevice) -> list[NumberEntity]:
        # Standard limit settings up front and visible (so
        # the device page is complete from the start), for
        # the readings this model has: no PAR settings on a
        # Home/Pond. Unknown model gets the full set, and
        # availability re-checks the current model.
        entities = []
        for reading_key, line_keys in RANGE_LINES.items():
            if not current_model_allows(
                device.type_code, reading_key
            ):
                continue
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
                    nh4_unit=nh4_unit,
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
        nh4_unit: str = "ppb",
    ) -> None:
        super().__init__(
            coordinator, entry, device_id, f"{line_key}_setting"
        )
        self._line_key = line_key
        self._preset = preset
        self._confirmed = confirmed
        self._reading_key = reading_key
        self._temperature_unit = temperature_unit
        self._nh4_unit = nh4_unit
        self._attr_name = RANGE_LINE_NAMES[line_key] + (
            "" if confirmed else " (unconfirmed)"
        )
        # Units mirror the reading exactly, so the number
        # reads the same as the graph axis it moves: NH4 in
        # its picked ppb/ppm, PAR/Lux/Kelvin in theirs.
        # Temperature is canonical Celsius native with the
        # pick as suggested unit and a temperature device
        # class, so Home Assistant converts it exactly once
        # -- the same single conversion as the reading and
        # the limit line. (Before, the number carried a
        # pre-converted Fahrenheit value HA never converted,
        # while the reading was converted to the system
        # unit, so comparisons mixed units.) Stored limits
        # are canonical and unchanged.
        if line_key.startswith("temperature_"):
            self._attr_device_class = (
                NumberDeviceClass.TEMPERATURE
            )
            self._attr_native_unit_of_measurement = (
                UnitOfTemperature.CELSIUS
            )
            self._attr_suggested_unit_of_measurement = (
                UnitOfTemperature.FAHRENHEIT
                if temperature_unit == "°F"
                else UnitOfTemperature.CELSIUS
            )
        elif line_key.startswith("ph_"):
            # pH is unitless (see sensor.py).
            self._attr_native_unit_of_measurement = None
        elif line_key.startswith("nh4_"):
            self._attr_native_unit_of_measurement = nh4_unit
        elif line_key.startswith("par_"):
            self._attr_native_unit_of_measurement = "µmol/s·m²"
        elif line_key.startswith("lux_"):
            self._attr_native_unit_of_measurement = "lx"
        elif line_key.startswith("kelvin_"):
            self._attr_native_unit_of_measurement = "K"
        else:
            self._attr_native_unit_of_measurement = concentration_unit
        low, high, step = RANGE_LINE_BOUNDS[line_key]
        # Native bounds/step are canonical for temperature
        # (HA converts the box to the suggested unit); NH4
        # bounds follow its displayed ppb/ppm unit.
        self._attr_native_min_value = to_display(
            line_key, low, "°C", nh4_unit
        )
        self._attr_native_max_value = to_display(
            line_key, high, "°C", nh4_unit
        )
        # NH4 canonical step is ppm; in ppb it is 1000x.
        if line_key.startswith("nh4_") and nh4_unit == "ppb":
            self._attr_native_step = step * 1000
        else:
            self._attr_native_step = step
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
        # Canonical Celsius for temperature (HA converts
        # once); NH4 in its displayed unit.
        return to_display(
            self._line_key,
            self._canonical(),
            "°C",
            self._nh4_unit,
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        # Restore payload: canonical value + preset it was set
        # under. A different preset on restore means reset.
        # Provenance rides along so cards/blueprints
        # can refuse to judge an unconfirmed suggestion.
        return {
            "canonical_value": self._canonical(),
            **range_limit_attributes(
                self._preset, self._confirmed, self._line_key
            ),
        }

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
        if restored is None:
            return
        for pair in RANGE_LINE_PAIRS:
            if self._line_key in pair:
                await self._async_restore_pair_value(pair, restored)
                return
        set_range_value(
            self.coordinator, self._device_id, self._line_key, restored
        )
    def _pending_pair_restores(self) -> dict:
        """Joint min/max restore state, shared via coordinator.

        (device_id, min_key, max_key) -> {"values": restored
        values seen so far, "previous": raw range_values
        entries from before the restore, None = preset}.
        """
        pending = getattr(
            self.coordinator, "_pending_range_pair_restores", None
        )
        if not isinstance(pending, dict):
            pending = {}
            self.coordinator._pending_range_pair_restores = pending
        return pending

    async def _async_restore_pair_value(
        self, pair: tuple[str, str], restored: float
    ) -> None:
        """Restore one min/max line, judging the pair jointly.

        Each entity restores alone, in either add order, so
        a valid shifted pair (e.g. 28-29 under a 24-27
        preset) must not be judged line-by-line against the
        preset sibling: the first line is held (or applied
        provisionally when it cannot invert the current
        sibling) and the pair is decided when both restored
        values are known. A valid pair is preserved whole;
        an inverted/equal pair is rejected whole, back to
        the values in place before the restore (preset or
        never half-applied. A single line
        whose sibling never restores stays unapplied if it
        would cross the current sibling. The decision is
        made synchronously before any await, so entities
        added concurrently cannot interleave halfway.
        """
        min_key, max_key = pair
        values = getattr(self.coordinator, "range_values", None)
        if not isinstance(values, dict):
            values = {}
            self.coordinator.range_values = values
        pending = self._pending_pair_restores()
        pending_key = (self._device_id, min_key, max_key)
        state = pending.setdefault(
            pending_key, {"values": {}, "previous": {}}
        )
        if self._line_key not in state["previous"]:
            state["previous"][self._line_key] = values.get(
                (self._device_id, self._line_key)
            )
        state["values"][self._line_key] = restored
        if min_key in state["values"] and max_key in state["values"]:
            del pending[pending_key]
            low = state["values"][min_key]
            high = state["values"][max_key]
            allow_equal = pair in RANGE_PAIRS_ALLOW_EQUAL
            if low > high or (low == high and not allow_equal):
                # Inverted pair: roll both lines back to
                # what was in place before the restore. If
                # even that pair was inverted (corrupt
                # store), reset both to the preset.
                values_preset = graph_range_values_preset(
                    self._preset
                )
                preset_values = (
                    RANGE_PRESET_VALUES[values_preset]
                    if values_preset is not None
                    else {}
                )
                previous = {}
                for line_key in pair:
                    raw = state["previous"].get(line_key)
                    checked = validate_range_value(line_key, raw)
                    previous[line_key] = (
                        checked
                        if checked is not None
                        else preset_values.get(line_key)
                    )
                keep_previous = (
                    previous[min_key] is not None
                    and previous[max_key] is not None
                    and (
                        previous[min_key] < previous[max_key]
                        or (
                            allow_equal
                            and previous[min_key]
                            == previous[max_key]
                        )
                    )
                )
                for line_key in pair:
                    raw = state["previous"].get(line_key)
                    if keep_previous and raw is not None:
                        values[(self._device_id, line_key)] = raw
                    else:
                        values.pop(
                            (self._device_id, line_key), None
                        )
                notify = getattr(
                    self.coordinator,
                    "async_update_listeners",
                    None,
                )
                if callable(notify):
                    notify()
                _LOGGER.warning(
                    "Seneye restored user limit pair would "
                    "invert; resetting both lines to the "
                    "values in place before the restore"
                )
                return
            set_range_value(
                self.coordinator, self._device_id, min_key, low
            )
            set_range_value(
                self.coordinator, self._device_id, max_key, high
            )
            return
        # Only one line of the pair has restored so far.
        sibling_key = max_key if self._line_key == min_key else min_key
        sibling = range_value(
            self.coordinator,
            self._device_id,
            sibling_key,
            self._preset,
        )
        allow_equal = pair in RANGE_PAIRS_ALLOW_EQUAL
        crosses = (
            restored > sibling
            or (restored == sibling and not allow_equal)
            if self._line_key == min_key
            else restored < sibling
            or (restored == sibling and not allow_equal)
        )
        if crosses:
            # May still be half of a valid shifted pair:
            # hold it unapplied until the sibling restores
            # and the pair can be judged jointly. If the
            # sibling never restores, the preset/current
            # sibling-safe value stays in place.
            _LOGGER.info(
                "Seneye restored user limit %s would invert "
                "its pair on its own; holding it for joint "
                "restore with its pair",
                "min" if self._line_key == min_key else "max",
            )
            return
        set_range_value(
            self.coordinator, self._device_id, self._line_key, restored
        )

    async def async_set_native_value(self, value: float) -> None:
        # HA hands temperature values back in native
        # Celsius (it converted the displayed pick); NH4
        # arrives in its displayed ppb/ppm unit.
        canonical = to_canonical(
            self._line_key,
            float(value),
            "°C",
            self._nh4_unit,
        )
        clamped = validate_range_value(self._line_key, canonical)
        if clamped is None:
            raise HomeAssistantError("That range value is not a number")
        # Min/warning must not cross max, or the lines cross
        # and the user-limit zone reads backwards. Warning
        # may sit exactly on the max (zero-width amber zone).
        for pair in RANGE_LINE_PAIRS:
            min_key, max_key = pair
            allow_equal = pair in RANGE_PAIRS_ALLOW_EQUAL
            if self._line_key == min_key:
                sibling = range_value(
                    self.coordinator, self._device_id, max_key, self._preset
                )
                if clamped > sibling or (
                    clamped == sibling and not allow_equal
                ):
                    raise HomeAssistantError(
                        f"{RANGE_LINE_NAMES[min_key]} must be "
                        f"below {RANGE_LINE_NAMES[max_key]}"
                    )
            elif self._line_key == max_key:
                sibling = range_value(
                    self.coordinator, self._device_id, min_key, self._preset
                )
                if clamped < sibling or (
                    clamped == sibling and not allow_equal
                ):
                    raise HomeAssistantError(
                        f"{RANGE_LINE_NAMES[max_key]} must be "
                        f"above {RANGE_LINE_NAMES[min_key]}"
                    )
        set_range_value(
            self.coordinator, self._device_id, self._line_key, clamped
        )
        # A user tweak supersedes any half-restored pair:
        # a sibling restore arriving later is then judged
        # against this newer value, never rolled back over it.
        for min_key, max_key in RANGE_LINE_PAIRS:
            if self._line_key in (min_key, max_key):
                self._pending_pair_restores().pop(
                    (self._device_id, min_key, max_key), None
                )
        self.async_write_ha_state()
