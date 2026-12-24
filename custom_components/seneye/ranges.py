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
canonical units: Celsius / pH / ppm / PAR / lux /
kelvin) so the constant line
sensors and the number entities always agree, whichever platform
Home Assistant sets up first. Anything not tweaked falls back to
the preset value.
"""

from __future__ import annotations

from .const import (
    CONF_GRAPH_RANGES,
    RANGE_LINE_PAIRS,
    RANGE_PAIRS_ALLOW_EQUAL,
    RANGE_PRESET_VALUES,
    graph_range_values_preset,
    validate_graph_ranges,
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


def seed_range_tweaks(coordinator, options) -> int:
    """Honour stored ``range_tweaks`` from older entries.

    An entry restored from the old settings backup can
    carry tweaked limits in its options
    (``{"preset": ..., "values": {device_id: {line:
    canonical}}}``); diagnostics summarised them but
    nothing applied them, so the tweaks silently reverted
    to preset values. Seed them into the coordinator
    (canonical, validated/clamped, pair-joint: an inverted
    pair is dropped whole, a single line crossing its
    preset sibling is dropped) when the stored preset is
    the preset whose values are in use (unconfirmed/Reef
    suggestion counts as Reef, matching number restore).
    The stored option is left in place (preserved), and a
    newer number restore-state tweak overwrites the seed
    on setup, so this only fills the gap restore-state
    cannot. Returns how many lines were seeded.
    """
    if not isinstance(options, dict):
        return 0
    tweaks = options.get("range_tweaks")
    if not isinstance(tweaks, dict):
        return 0
    values = tweaks.get("values")
    if not isinstance(values, dict):
        return 0
    stored_preset = validate_graph_ranges(tweaks.get("preset"))
    current_preset = validate_graph_ranges(
        options.get(CONF_GRAPH_RANGES)
    )
    same_values = stored_preset == current_preset or {
        stored_preset, current_preset
    } == {"unconfirmed", "reef"}
    if not same_values:
        return 0
    values_preset = graph_range_values_preset(current_preset)
    if values_preset is None:
        return 0
    preset_values = RANGE_PRESET_VALUES[values_preset]
    store = _values(coordinator)
    seeded = 0
    for device_id, lines in values.items():
        if not isinstance(lines, dict):
            continue
        device_id = str(device_id)
        checked = {}
        for line_key, raw in lines.items():
            if line_key not in preset_values:
                continue
            value = validate_range_value(line_key, raw)
            if value is not None:
                checked[line_key] = value
        for min_key, max_key in RANGE_LINE_PAIRS:
            allow_equal = (
                (min_key, max_key) in RANGE_PAIRS_ALLOW_EQUAL
            )
            low = checked.get(min_key, preset_values[min_key])
            high = checked.get(max_key, preset_values[max_key])
            if low > high or (low == high and not allow_equal):
                checked.pop(min_key, None)
                checked.pop(max_key, None)
        for line_key, value in checked.items():
            store[(device_id, line_key)] = value
            seeded += 1
    return seeded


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


def to_display(
    line_key: str,
    canonical: float,
    temperature_unit: str,
    nh4_unit: str = "ppb",
) -> float:
    """Canonical -> displayed unit, for static config values.

    Temperature entities are native Celsius with the pick
    as suggested/registry unit, so Home Assistant converts
    their states once and this function must NOT be used
    for their native values (that was the double
    conversion). It remains for values baked into static
    dashboard config (gauge segments, ``range_values``),
    which must read in the same picked unit the states
    display in -- that is the interface the card batch
    should assume: temperature/limit states in the picked
    unit, ``range_values`` in the picked unit, stored
    limits canonical Celsius. NH4 canonical is ppm and
    moves x1000 when its sensor displays ppb (the
    default); HA does not convert NH4, so its entities do
    use this for native values.
    """
    if line_key.startswith("temperature_") and temperature_unit == "°F":
        return canonical * 9 / 5 + 32
    if line_key.startswith("nh4_") and nh4_unit == "ppb":
        return canonical * 1000
    return canonical


def to_canonical(
    line_key: str,
    display: float,
    temperature_unit: str,
    nh4_unit: str = "ppb",
) -> float:
    """Displayed unit -> canonical (temperature / NH4 move)."""
    if line_key.startswith("temperature_") and temperature_unit == "°F":
        return (display - 32) * 5 / 9
    if line_key.startswith("nh4_") and nh4_unit == "ppb":
        return display / 1000
    return display
