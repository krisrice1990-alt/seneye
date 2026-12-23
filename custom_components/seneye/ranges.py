"""User-limit line values, shared by sensor and number platforms.

The preset pick and its confirmation flag live in the config
entry options (see const.py: unconfirmed suggestions never
judge). The line values themselves start at the preset; the
number entities on the device page let the user tweak them,
and those tweaks are
persisted by Home Assistant's restore-state (the number entity
stores its canonical value and preset name in its attributes, so
a preset switch resets tweaks while a restart or unit change
keeps them).

Current values live on the coordinator object
(``coordinator.range_values``, keyed by (device_id, line_key),
canonical units: Celsius / pH / ppm) so the constant line
sensors and the number entities always agree, whichever platform
Home Assistant sets up first. Anything not tweaked falls back to
the preset value.
"""

from __future__ import annotations

from .const import (
    RANGE_PRESET_VALUES,
    graph_range_values_preset,
    validate_range_value,
)


def _values(coordinator) -> dict:
    values = getattr(coordinator, "range_values", None)
    if not isinstance(values, dict):
        values = {}
        coordinator.range_values = values
    return values


def range_value(coordinator, device_id: str, line_key: str, preset: str) -> float:
    """Current canonical value for one range line."""
    stored = validate_range_value(
        line_key, _values(coordinator).get((device_id, line_key))
    )
    if stored is not None:
        return stored
    values_preset = graph_range_values_preset(preset)
    if values_preset is None:
        raise ValueError("Graph ranges are off; no limit values")
    return RANGE_PRESET_VALUES[values_preset][line_key]


def set_range_value(
    coordinator, device_id: str, line_key: str, value: float
) -> float:
    """Store a tweaked canonical value and tell entities to redraw."""
    clamped = validate_range_value(line_key, value)
    if clamped is None:
        raise ValueError(f"Bad range value for {line_key}: {value!r}")
    _values(coordinator)[(device_id, line_key)] = clamped
    notify = getattr(coordinator, "async_update_listeners", None)
    if callable(notify):
        notify()
    return clamped


def to_display(line_key: str, canonical: float, temperature_unit: str) -> float:
    """Canonical -> the unit the user picked (only temperature moves)."""
    if line_key.startswith("temperature_") and temperature_unit == "°F":
        return canonical * 9 / 5 + 32
    return canonical


def to_canonical(line_key: str, display: float, temperature_unit: str) -> float:
    """Picked unit -> canonical (only temperature moves)."""
    if line_key.startswith("temperature_") and temperature_unit == "°F":
        return (display - 32) * 5 / 9
    return display
