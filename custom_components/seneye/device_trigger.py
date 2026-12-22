"""Device triggers for Seneye tanks.

Pick the tank in the automation editor and Home Assistant offers
ready-made triggers — no entity names to hunt:

- problem sensors turning on (disconnected, out of water, wrong
  slide, slide expired, stale readings),
- slide days left dropping below 7,
- a water reading crossing its safe range. The threshold is the
  tank's own range number entity (the same tweakable number that
  moves the dashboard graph lines), passed to Home Assistant's
  numeric_state trigger as an entity threshold, so tweaking the
  number moves the trigger too. Range triggers only exist while
  Graph ranges is on (that is what creates the number entities),
  and only for readings the tank actually reports.

Entities are resolved from the entity registry at attach time by
device + unique-id suffix, so renames never break a trigger.
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components.device_automation import (
    DEVICE_TRIGGER_BASE_SCHEMA,
)
from homeassistant.components.device_automation.exceptions import (
    InvalidDeviceAutomationConfig,
)
from homeassistant.components.homeassistant.triggers import (
    numeric_state as numeric_state_trigger,
    state as state_trigger,
)
from homeassistant.const import (
    CONF_ABOVE,
    CONF_BELOW,
    CONF_DEVICE_ID,
    CONF_DOMAIN,
    CONF_ENTITY_ID,
    CONF_FOR,
    CONF_PLATFORM,
    CONF_TYPE,
)
from homeassistant.core import CALLBACK_TYPE, HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.trigger import TriggerActionType, TriggerInfo
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN, RANGE_LINES

# Problem binary sensors: trigger type == entity key, fires on "on".
PROBLEM_TRIGGER_TYPES = (
    "disconnected",
    "out_of_water",
    "wrong_slide",
    "slide_expired",
    "stale_readings",
)

SLIDE_DAYS_LOW_TYPE = "slide_days_low"
# Fixed threshold: fires crossing below 7 days left. The warnings
# blueprint covers the 14/7/3 forecast tiers; this is the simple
# ready-made one.
SLIDE_DAYS_LOW_BELOW = 7

# Range triggers: type -> (reading key, "above"/"below", line key).
# The threshold entity is the line's number entity
# ("<line_key>_setting"), in the same unit as the reading.
RANGE_TRIGGER_TYPES: dict[str, tuple[str, str, str]] = {}
for _reading, _lines in RANGE_LINES.items():
    for _line in _lines:
        _direction = "below" if _line.endswith("_safe_min") else "above"
        RANGE_TRIGGER_TYPES[f"{_line}_crossed"] = (
            _reading,
            _direction,
            _line,
        )

TRIGGER_TYPES = (
    *PROBLEM_TRIGGER_TYPES,
    SLIDE_DAYS_LOW_TYPE,
    *RANGE_TRIGGER_TYPES,
)

TRIGGER_SCHEMA = DEVICE_TRIGGER_BASE_SCHEMA.extend(
    {
        vol.Required(CONF_TYPE): vol.In(TRIGGER_TYPES),
        vol.Optional(CONF_FOR): cv.positive_time_period_dict,
    }
)

# Every entity key a trigger can need, for registry matching.
_WANTED_KEYS = (
    *PROBLEM_TRIGGER_TYPES,
    "slide_days_left",
    *RANGE_LINES,
    *(f"{line}_setting" for lines in RANGE_LINES.values() for line in lines),
)


def _device_entities(hass: HomeAssistant, device_id: str) -> dict[str, str]:
    """Entity key -> entity_id for this tank's Seneye entities.

    Unique ids are "<entry>_<seneye device id>_<key>", so match on
    the "_<key>" suffix within the wanted set. Disabled entities
    are skipped by async_entries_for_device by default.
    """
    registry = er.async_get(hass)
    found: dict[str, str] = {}
    for entry in er.async_entries_for_device(registry, device_id):
        if entry.platform != DOMAIN:
            continue
        for key in _WANTED_KEYS:
            if entry.unique_id.endswith(f"_{key}"):
                found.setdefault(key, entry.entity_id)
                break
    return found


async def async_get_triggers(
    hass: HomeAssistant, device_id: str
) -> list[dict[str, Any]]:
    """List the triggers this tank supports right now."""
    entities = _device_entities(hass, device_id)
    triggers: list[dict[str, Any]] = []

    def add(trigger_type: str) -> None:
        triggers.append(
            {
                CONF_PLATFORM: "device",
                CONF_DEVICE_ID: device_id,
                CONF_DOMAIN: DOMAIN,
                CONF_TYPE: trigger_type,
            }
        )

    for trigger_type in PROBLEM_TRIGGER_TYPES:
        if trigger_type in entities:
            add(trigger_type)
    if "slide_days_left" in entities:
        add(SLIDE_DAYS_LOW_TYPE)
    for trigger_type, (reading, _direction, line) in (
        RANGE_TRIGGER_TYPES.items()
    ):
        # Both the reading and its range number must exist:
        # ranges off (or a reading this tank does not report)
        # means no honest threshold to cross.
        if reading in entities and f"{line}_setting" in entities:
            add(trigger_type)
    return triggers


async def async_attach_trigger(
    hass: HomeAssistant,
    config: ConfigType,
    action: TriggerActionType,
    automation_info: TriggerInfo,
) -> CALLBACK_TYPE:
    """Attach one device trigger via state/numeric_state."""
    trigger_type = config[CONF_TYPE]
    entities = _device_entities(hass, config[CONF_DEVICE_ID])

    def require(key: str) -> str:
        entity_id = entities.get(key)
        if entity_id is None:
            raise InvalidDeviceAutomationConfig(
                f"Seneye trigger {trigger_type}: entity for {key} "
                "not found (reading not reported, or Graph ranges "
                "is off)"
            )
        return entity_id

    if trigger_type in PROBLEM_TRIGGER_TYPES:
        state_config: dict[str, Any] = {
            state_trigger.CONF_PLATFORM: "state",
            state_trigger.CONF_ENTITY_ID: require(trigger_type),
            state_trigger.CONF_TO: "on",
        }
        if CONF_FOR in config:
            state_config[CONF_FOR] = config[CONF_FOR]
        state_config = state_trigger.TRIGGER_SCHEMA(state_config)
        return await state_trigger.async_attach_trigger(
            hass, state_config, action, automation_info,
            platform_type="device",
        )

    numeric_config: dict[str, Any] = {
        numeric_state_trigger.CONF_PLATFORM: "numeric_state",
    }
    if trigger_type == SLIDE_DAYS_LOW_TYPE:
        numeric_config[CONF_ENTITY_ID] = require("slide_days_left")
        numeric_config[CONF_BELOW] = SLIDE_DAYS_LOW_BELOW
    elif trigger_type in RANGE_TRIGGER_TYPES:
        reading, direction, line = RANGE_TRIGGER_TYPES[trigger_type]
        numeric_config[CONF_ENTITY_ID] = require(reading)
        # Entity threshold: the range number itself, so the
        # trigger follows tweaks and unit picks exactly like the
        # dashboard lines and the safety blueprint.
        numeric_config[CONF_ABOVE if direction == "above" else CONF_BELOW] = (
            require(f"{line}_setting")
        )
    else:  # pragma: no cover - schema already restricts types
        raise InvalidDeviceAutomationConfig(
            f"Unknown Seneye trigger type: {trigger_type}"
        )
    if CONF_FOR in config:
        numeric_config[CONF_FOR] = config[CONF_FOR]
    numeric_config = numeric_state_trigger.TRIGGER_SCHEMA(numeric_config)
    return await numeric_state_trigger.async_attach_trigger(
        hass, numeric_config, action, automation_info,
        platform_type="device",
    )
