"""Automatic Seneye dashboard, built by the integration itself.

The user picks a dashboard form in the integration options and the
integration creates/updates a storage-mode Lovelace dashboard with
their real entity IDs filled in. No YAML for the user to figure out.

How it talks to Lovelace (internal API, feature-detected, guarded):
``hass.data["lovelace"]`` holds Lovelace's data object, whose
``dashboards`` dict maps url_path to the dashboard object
(``async_load``/``async_save`` for its config). Creating/deleting a
dashboard goes through Lovelace's own DashboardsCollection, which
HA does not expose directly; it is recovered from the registered
``lovelace/dashboards/create`` websocket handler. Every step is
guarded: any failure is logged and sensor setup carries on.

Take-control safe: the generated config carries a marker with a
hash of what we generated. If the user edits the dashboard and
it still has content, the hash no longer matches and we never
overwrite or delete it again. Deleting every view/card is the
rebuild request: a proven-ours empty config is regenerated
from the stored options (straight away on the Lovelace update
event, else by the next poll/reload). Picking "none" is the
explicit opt-out: it deletes the dashboard while it is still
exactly the one we generated, or proven ours and empty. The url_path carries only the
first 8 characters of the entry id, so it proves nothing by
itself: an empty dashboard there (no saved config, hence no
marker) is repaired/deleted only when a creation-ownership
record in HA storage ties that exact Lovelace item id to this
entry's full id. Anything unproven is left alone and surfaced
as a repair issue, never taken over.
"""

from __future__ import annotations

import asyncio
import hashlib
import inspect
import json
import logging
from dataclasses import dataclass, field, replace
from typing import Any

from .const import (
    CONF_DASHBOARD_ACCENT,
    CONF_DASHBOARD_ACCENT_MODE,
    CONF_DASHBOARD_ALERT_BANNER,
    CONF_DASHBOARD_BUTTONS,
    CONF_DASHBOARD_CARD_SET,
    CONF_DASHBOARD_BIG_SPECTRUM,
    CONF_DASHBOARD_CARD_ORDER,
    CONF_DASHBOARD_CARDS,
    CONF_DASHBOARD_GRAPH_HOURS,
    CONF_DASHBOARD_GRAPH_STYLE,
    CONF_DASHBOARD_GAUGES,
    CONF_DASHBOARD_FEED_ENTITY,
    CONF_DASHBOARD_HEATER_ENTITY,
    CONF_DASHBOARD_FEED_TANK,
    CONF_DASHBOARD_HEATER_TANK,
    CONF_DASHBOARD_PHOTO_TANK,
    CONF_DASHBOARD_HEADER,
    CONF_DASHBOARD_LANGUAGE,
    CONF_DASHBOARD_LAYOUT,
    CONF_DASHBOARD_LONG_TERM_STATS,
    CONF_DASHBOARD_PHOTO,
    CONF_DASHBOARD_PRESET,
    CONF_DASHBOARD_READINGS,
    CONF_DASHBOARD_RANGE_LINES,
    CONF_DASHBOARD_SLIDE_COUNTDOWN,
    CONF_DASHBOARD_SPECTRUM_CURVE,
    CONF_DASHBOARD_TANK_COMPARE,
    CONF_DASHBOARD_THEME,
    CONF_DASHBOARD_CARD_LOOK,
    CONF_DASHBOARD_TILE_SIZE,
    CONF_GRAPH_RANGES,
    CONF_NH4_UNIT,
    CONF_SPECTRUM,
    CONF_TEMPERATURE_UNIT,
    DEFAULT_DASHBOARD_CARDS,
    DEFAULT_DASHBOARD_CARD_LOOK,
    DEFAULT_DASHBOARD_CARD_SET,
    DEFAULT_DASHBOARD_LANGUAGE,
    DEFAULT_DASHBOARD_LAYOUT,
    DEFAULT_DASHBOARD_PRESET,
    DEFAULT_DASHBOARD_READINGS,
    DEFAULT_DASHBOARD_THEME,
    DEFAULT_DASHBOARD_TILE_SIZE,
    DOMAIN,
    RANGE_ALERT_KEYS,
    RANGE_LINES,
    RANGE_WARNING_KEYS,
    dashboard_tank_scoped,
    effective_dashboard_card_set,
    entity_unique_id,
    entry_identity,
    effective_dashboard_form,
    graph_ranges_confirmed,
    validate_dashboard_accent,
    validate_dashboard_accent_mode,
    validate_dashboard_buttons,
    validate_dashboard_card_look,
    validate_dashboard_card_order,
    validate_dashboard_cards,
    validate_dashboard_graph_hours,
    validate_dashboard_graph_style,
    validate_dashboard_feed_entity,
    CONF_DASHBOARD_HEATER_ALARM_ENTITY,
    CONF_DASHBOARD_HEATER_PROBE_ENTITY,
    CONF_DASHBOARD_HEATER_SWITCH_ENTITY,
    CONF_DASHBOARD_HEATER_TARGET_ENTITY,
    validate_dashboard_heater_alarm_entity,
    validate_dashboard_heater_entity,
    validate_dashboard_heater_probe_entity,
    validate_dashboard_heater_switch_entity,
    validate_dashboard_heater_target_entity,
    validate_dashboard_header,
    validate_dashboard_language,
    validate_dashboard_layout,
    validate_dashboard_photo,
    validate_dashboard_preset,
    validate_dashboard_range_lines,
    validate_dashboard_readings,
    validate_dashboard_theme,
    validate_dashboard_tank_pick,
    validate_dashboard_tile_size,
    validate_dashboard_toggle,
    validate_graph_ranges,
    validate_nh4_unit,
    validate_spectrum,
    validate_temperature_unit,
    call_in_loop_threadsafe,
    loop_defer_needed,
    schedule_background_task,
)
from .ranges import range_value, to_display

_LOGGER = logging.getLogger(__name__)

DASHBOARD_TITLE = "Seneye"
DASHBOARD_ICON = "mdi:fishbowl-outline"
_MARKER = "seneye_managed"

# v0.5.26 dashboard layout picks. These live here (not
# const.py) with their validators; config_flow imports
# them so the option keys have one source of truth.
# Exact stored keys: show_unused_tanks (bool, default
# False), dashboard_columns ("auto"/"2"/"3"/"4",
# default "auto"), dashboard_graph_stats (bool,
# default False; generated graph cards then carry
# show_stats: true for the card to render).
CONF_SHOW_UNUSED_TANKS = "show_unused_tanks"
CONF_DASHBOARD_COLUMNS = "dashboard_columns"
CONF_DASHBOARD_GRAPH_STATS = "dashboard_graph_stats"
DASHBOARD_COLUMNS_CHOICES = ("auto", "2", "3", "4")
DASHBOARD_COLUMNS_LABELS = {
    "auto": "Auto — up to 3 across, fits the screen (default)",
    "2": "2 columns",
    "3": "3 columns",
    "4": "4 columns",
}


def _validate_bool_option(value: object) -> bool:
    """Stored bool pick; anything unrecognised is False.

    The options toggle sends a real boolean and that is
    what is stored. Older/hand-edited on/true strings
    are accepted; corrupt values never turn a pick on.
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in ("on", "true", "yes")
    return value == 1 and not isinstance(value, bool)


def validate_show_unused_tanks(value: object) -> bool:
    return _validate_bool_option(value)


def validate_dashboard_graph_stats(value: object) -> bool:
    return _validate_bool_option(value)


def validate_dashboard_columns(value: object) -> str:
    """Safe dashboard_columns pick: auto/2/3/4."""
    if isinstance(value, int) and not isinstance(value, bool):
        value = str(value)
    if isinstance(value, str):
        value = value.strip().lower()
    return (
        value
        if value in DASHBOARD_COLUMNS_CHOICES
        else "auto"
    )

# Reading key -> card title, in seneye.me order.
READING_TITLES = {
    "temperature": "Temperature",
    "ph": "pH",
    "nh3": "Ammonia (NH3)",
    "nh4": "Ammonium (NH4)",
    "o2": "Oxygen (O2)",
    "light": "Light",
    "lux": "Lux",
    "par": "PAR",
    "kelvin": "Kelvin",
}
WATER_KEYS = ("temperature", "ph", "nh3", "nh4", "o2")
LIGHT_KEYS = ("light", "lux", "par", "kelvin")
PROBLEM_KEYS = (
    "disconnected",
    "out_of_water",
    "wrong_slide",
    "slide_expired",
    "stale_readings",
)
STATUS_KEYS = (
    "status", "slide_serial", "slide_days_left",
    "slide_expires", "last_reading",
)
# Light spectrum from seneye.me: curve picture + B/G/R sensors.
SPECTRUM_KEYS = ("light_blue", "light_green", "light_red")
# Distinct LUX-widget spectrum, when the board exposes both.
LUX_SPECTRUM_KEYS = (
    "lux_light_blue",
    "lux_light_green",
    "lux_light_red",
)
_SPECTRUM_COLORS = {
    "light_red": "#ef5350",
    "light_green": "#66bb6a",
    "light_blue": "#42a5f5",
    "lux_light_red": "#ef5350",
    "lux_light_green": "#66bb6a",
    "lux_light_blue": "#42a5f5",
}
_SPECTRUM_NAMES = {
    "light_red": "Red",
    "light_green": "Green",
    "light_blue": "Blue",
    "lux_light_red": "Red",
    "lux_light_green": "Green",
    "lux_light_blue": "Blue",
}

# Model metric sets (reporter-confirmed live): Reef reports
# PAR/Lux/Kelvin and has no Light reading; Home/Pond report
# Light and have no PAR. Lux/Kelvin on Home/Pond count only
# when that tank actually reports them (a reported entity
# in the device dict, which is built from reported
# readings — standard hidden entities never enter it).
# The light_red/green/blue spectrum entities on a Home/Pond
# are its Lux spectrum, so they stay; the card labels them
# Lux there, never PAR.
_MODEL_BY_TYPE_CODE = {"1": "home", "2": "pond", "3": "reef"}


def _model_key(device: dict) -> str | None:
    """reef/home/pond for a device dict, or None if unknown."""
    type_code = str(device.get("type_code") or "")
    if type_code in _MODEL_BY_TYPE_CODE:
        return _MODEL_BY_TYPE_CODE[type_code]
    model = str(device.get("model") or "").lower()
    for key in ("reef", "pond", "home"):
        if key in model:
            return key
    return None


def _supported_key(device: dict, key: str) -> bool:
    """Whether this tank's model has metric ``key``.

    Unknown model = no filter. Home/Pond lux/kelvin are
    supported only with a reported entity for them, so a
    ticked-but-unreported metric is never offered/shown.
    """
    model = _model_key(device)
    if model is None:
        return True
    if model == "reef":
        # No Light, and no distinct Lux spectrum: the Reef
        # primary spectrum is PAR and the duplicate Lux set
        # is not created (stale registry entries are removed
        # at setup), so it must never be expected or shown.
        return key != "light" and not key.startswith(
            "lux_light_"
        ) and key != "lux_spectrum_curve"
    if key in ("par", "pur"):
        return False
    if key in ("lux", "kelvin"):
        return key in device.get("entities", {})
    if key.startswith("lux_light_") or (
        key == "lux_spectrum_curve"
    ):
        # Distinct Lux channels count only when those
        # channels themselves were reported, never just
        # because Lux was (matches the card editor). On a
        # Home/Pond the Lux spectrum is the primary set, so
        # the distinct set is never supported there either.
        return False
    return True


def _model_devices(devices: list[dict]) -> list[dict]:
    """Device copies with unsupported-model entities removed.

    A stale Light entity on a Reef (or PAR on a Home/Pond)
    must not reach any dashboard form, card or built-in.
    """
    cleaned = []
    for device in devices:
        entities = {
            key: entity_id
            for key, entity_id in device.get("entities", {}).items()
            if _supported_key(device, key)
        }
        cleaned.append({**device, "entities": entities})
    return cleaned


# Entity-map keys that are not readings a generic tile/graph
# should claim: known readings, status/problem, spectrum,
# user-limit lines and card buttons. Anything else in the
# map is a generic reading Seneye reported under a key this
# integration does not know: it gets a plain sensor (no unit
# invented) and, per the README, a dashboard graph/tile too.
_KNOWN_ENTITY_KEYS = frozenset(
    list(READING_TITLES)
    + list(STATUS_KEYS)
    + list(PROBLEM_KEYS)
    + list(SPECTRUM_KEYS)
    + list(LUX_SPECTRUM_KEYS)
    + ["spectrum_curve", "lux_spectrum_curve"]
    + [line for lines in RANGE_LINES.values() for line in lines]
    + ["maintenance_switch", "activate_slide"]
)


def _is_unused_tank(device: dict) -> bool:
    """Clearly unused tank: no slide, no real readings.

    Conservative by design; every condition must hold:

    - reading evidence is present in the device dict
      (``reading_values``, stamped by the sync path from
      the coordinator device). A dict built without
      evidence (direct/legacy callers) is never hidden.
    - no slide evidence at all: no slide serial, no
      slide expiry, and no positive slide-days-left. An
      expired slide still has a serial/expiry, so a used
      tank whose slide ran out is never hidden.
    - no spectrum data for the tank.
    - readings are either never reported (every value
      None/empty and no last-reading time) or exactly
      Seneye's placeholder pattern for a tank with no
      monitor: temperature 20, pH 8, and every other
      reported reading 0 (at least one such other
      reading, so a real tank sitting at exactly
      20/pH 8 with only those two readings is not
      hidden). Any other value anywhere — one real
      reading — means used.

    Hiding is dashboard-only: entities and data stay,
    and the tank appears by itself once it reports a
    slide or a real reading (the sync signature carries
    this classification, so that change rebuilds).
    """
    values = device.get("reading_values")
    if not isinstance(values, dict):
        return False
    if device.get("has_spectrum_data"):
        return False
    if str(device.get("slide_serial") or "").strip():
        return False
    if device.get("slide_expires"):
        return False
    days = device.get("slide_days_left")
    if (
        isinstance(days, (int, float))
        and not isinstance(days, bool)
        and days > 0
    ):
        return False
    numeric: dict[str, float | None] = {}
    for key, value in values.items():
        if isinstance(value, bool) or value is None:
            numeric[key] = None
        elif isinstance(value, (int, float)):
            numeric[key] = float(value)
        else:
            # Unrecognised evidence: never hide on it.
            return False
    if not numeric or all(
        value is None for value in numeric.values()
    ):
        return not device.get("has_last_reading")
    if numeric.get("temperature") != 20.0:
        return False
    if numeric.get("ph") != 8.0:
        return False
    others = [
        value
        for key, value in numeric.items()
        if key not in ("temperature", "ph")
    ]
    return bool(others) and all(
        value is None or value == 0.0 for value in others
    )


def _unused_evidence(device, spectrum_reading=None) -> dict:
    """Unused-tank evidence from a coordinator device.

    The dashboard builder only ever sees device dicts,
    so the sync path stamps this evidence into them;
    the sync signature uses the same evidence so a tank
    gaining a slide/real readings (or becoming unused)
    rebuilds the dashboard.
    """
    readings = getattr(device, "readings", None) or {}
    values = {}
    for key, reading in readings.items():
        curr = getattr(reading, "curr", None)
        values[str(key)] = (
            float(curr)
            if isinstance(curr, (int, float))
            and not isinstance(curr, bool)
            else None
        )
    slide_expires = getattr(device, "slide_expires", None)
    days_fn = getattr(device, "slide_days_left", None)
    try:
        days = days_fn() if callable(days_fn) else None
    except Exception:
        days = None
    return {
        "reading_values": values,
        "slide_serial": getattr(device, "slide_serial", None),
        "slide_expires": (
            slide_expires.isoformat()
            if hasattr(slide_expires, "isoformat")
            else slide_expires
        ),
        "slide_days_left": days,
        "has_last_reading": (
            getattr(device, "last_experiment", None) is not None
        ),
        "has_spectrum_data": bool(
            spectrum_reading is not None
            and any(
                getattr(spectrum_reading, channel, None)
                is not None
                for channel in ("red", "green", "blue")
            )
        ),
    }


def generic_reading_keys(device: dict) -> list[str]:
    """Generic (unknown-key) reading keys present for a tank."""
    return sorted(
        key
        for key in device.get("entities", {})
        if key not in _KNOWN_ENTITY_KEYS
    )


def generic_reading_title(key: str) -> str:
    """Plain title from the reported key; no unit invented."""
    return (
        key.replace("_", " ").replace("-", " ").strip().title()
        or key
    )


def _reading_title(key: str) -> str:
    return READING_TITLES.get(key) or generic_reading_title(key)


@dataclass(frozen=True)
class DashboardSettings:
    """Dashboard picks from options, one source of truth each.

    cards is the master presentation pick: unticking a
    reading/status/spectrum hides its graph, tile, gauge,
    compare series, trend and spectrum presentation. The one
    exception is the out-of-limits warning (banner, default
    on): unticking a reading's card never silences its
    warning, and the warning is presented exactly once per
    tank. Extra cards only add a presentation for ticked
    data: gauges, slide_countdown, big_spectrum,
    long_term_stats and tank_compare are all opt-in
    (off by default since v0.5.20; a stored pick wins).
    range_lines controls limit *lines* on graphs (built-in
    and in-card) only; judging is the banner/gauges/tile
    colours' own picks. Card-look picks apply to the shipped
    Seneye cards; the HA built-in forms honour only the
    photo (a picture card), the heater controller entity
    (a tile under the temperature; hand-mapped heater
    pieces ride the shipped cards only) and the dashboard
    picks above.
    Spectrum has one default presentation per form (in-card
    curve on shipped cards, the curve picture on built-in
    forms); big_spectrum (opt-in) adds the extra
    picture/tiles/RGB-history presentation.
    """

    form: str = "card"
    hours: int = 24
    cards: tuple[str, ...] = field(
        default_factory=lambda: DEFAULT_DASHBOARD_CARDS
    )
    order: str = "status"
    header: str = "on"
    range_lines: str = "all"
    banner: bool = True
    gauges: bool = False
    slide_countdown: bool = False
    long_term_stats: bool = False
    tank_compare: bool = False
    big_spectrum: bool = False
    # In-card RAW Spectrum curve/bars on generated
    # top/light cards: off by default (v0.5.32); the
    # panel RAW RGB/RAW graphs are unaffected.
    spectrum_curve: bool = False
    # Card appearance picks (v0.5.0): every card editor option
    # is also an integration setting, so the generated
    # dashboard can be changed without editing the card.
    # Defaults: English, dark, no preset label, medium tiles,
    # full layout, all readings, buttons on, no photo/feed/heater.
    # accent "" = auto (preset colour, else neutral teal);
    # "theme" follows the HA theme accent live; a hex
    # accent is a deliberate custom pick that wins.
    accent: str = ""
    accent_mode: str = "auto"
    theme: str = DEFAULT_DASHBOARD_THEME
    preset: str = DEFAULT_DASHBOARD_PRESET
    language: str = DEFAULT_DASHBOARD_LANGUAGE
    tile_size: str = DEFAULT_DASHBOARD_TILE_SIZE
    layout: str = DEFAULT_DASHBOARD_LAYOUT
    photo: str = ""
    readings: tuple[str, ...] = field(
        default_factory=lambda: DEFAULT_DASHBOARD_READINGS
    )
    buttons: bool = True
    feed_entity: str = ""
    heater_entity: str = ""
    # Hand-mapped heater pieces (no climate entity); the
    # shipped cards build the same row from these. The
    # built-in forms show a tile only for the climate pick:
    # the pieces have no single entity to tile.
    heater_switch_entity: str = ""
    heater_probe_entity: str = ""
    heater_target_entity: str = ""
    heater_alarm_entity: str = ""
    # Which tank the heater/feed/photo picks belong to
    # (Seneye device id). Empty = not picked: shown only
    # with a single tank, never stamped on every tank of
    # a multi-tank dashboard (see const.dashboard_tank_scoped).
    heater_tank: str = ""
    feed_tank: str = ""
    photo_tank: str = ""
    # Card set pick: full (default) / set / compact.
    # card_set_explicit: the pick came from stored options
    # (or a direct caller set it), so it wins over a stale
    # form value instead of being overridden by it.
    card_set: str = DEFAULT_DASHBOARD_CARD_SET
    card_set_explicit: bool = False
    card_look: str = DEFAULT_DASHBOARD_CARD_LOOK
    # Graphs section under the top card on shipped-card
    # forms: panel (one graph card per reading, default) /
    # single (one card, chips) / off. Built-in forms keep
    # their own graphs and ignore this. When a panel or
    # single graph card is generated it replaces the old
    # built-in extra sections (gauges, slide countdown,
    # 30-day trends, big spectrum) on shipped-card forms,
    # even when a stored pre-panel toggle still says on:
    # those extras beside the panel were the duplicate
    # "(30 days)"/"(your limits)"/RAW cards hanging on
    # after v0.5.25. The extras still apply on the
    # built-in forms and when the graph style is off.
    # The warning banner is never suppressed.
    graph_style: str = "panel"
    # Hide clearly unused tanks (no slide, never or
    # placeholder readings only) from the generated
    # dashboard by default; True shows them, marked
    # unused. Entities/data are never deleted either way.
    show_unused_tanks: bool = False
    # Sections-view columns: auto/2/3/4 (see
    # _sections_view). Auto caps at three graph cards
    # across; HA fits fewer on narrower screens.
    dashboard_columns: str = "auto"
    # Graph panel/single cards carry show_stats: true.
    graph_stats: bool = False

    @classmethod
    def from_options(cls, options: dict | None) -> "DashboardSettings":
        options = options or {}
        accent_mode = validate_dashboard_accent_mode(
            options.get(CONF_DASHBOARD_ACCENT_MODE),
            options.get(CONF_DASHBOARD_ACCENT),
        )
        return cls(
            form=effective_dashboard_form(options),
            hours=validate_dashboard_graph_hours(
                options.get(CONF_DASHBOARD_GRAPH_HOURS)
            ),
            cards=validate_dashboard_cards(
                options.get(CONF_DASHBOARD_CARDS)
            ),
            order=validate_dashboard_card_order(
                options.get(CONF_DASHBOARD_CARD_ORDER)
            ),
            header=validate_dashboard_header(
                options.get(CONF_DASHBOARD_HEADER)
            ),
            range_lines=validate_dashboard_range_lines(
                options.get(CONF_DASHBOARD_RANGE_LINES)
            ),
            banner=validate_dashboard_toggle(
                CONF_DASHBOARD_ALERT_BANNER,
                options.get(CONF_DASHBOARD_ALERT_BANNER),
            )
            == "on",
            gauges=validate_dashboard_toggle(
                CONF_DASHBOARD_GAUGES,
                options.get(CONF_DASHBOARD_GAUGES),
            )
            == "on",
            slide_countdown=validate_dashboard_toggle(
                CONF_DASHBOARD_SLIDE_COUNTDOWN,
                options.get(CONF_DASHBOARD_SLIDE_COUNTDOWN),
            )
            == "on",
            long_term_stats=validate_dashboard_toggle(
                CONF_DASHBOARD_LONG_TERM_STATS,
                options.get(CONF_DASHBOARD_LONG_TERM_STATS),
            )
            == "on",
            tank_compare=validate_dashboard_toggle(
                CONF_DASHBOARD_TANK_COMPARE,
                options.get(CONF_DASHBOARD_TANK_COMPARE),
            )
            == "on",
            big_spectrum=validate_dashboard_toggle(
                CONF_DASHBOARD_BIG_SPECTRUM,
                options.get(CONF_DASHBOARD_BIG_SPECTRUM),
            )
            == "on",
            spectrum_curve=validate_dashboard_toggle(
                CONF_DASHBOARD_SPECTRUM_CURVE,
                options.get(CONF_DASHBOARD_SPECTRUM_CURVE),
            )
            == "on",
            accent=(
                "theme"
                if accent_mode == "theme"
                else validate_dashboard_accent(
                    options.get(CONF_DASHBOARD_ACCENT)
                )
                if accent_mode == "custom"
                else ""
            ),
            accent_mode=accent_mode,
            theme=validate_dashboard_theme(
                options.get(CONF_DASHBOARD_THEME)
            ),
            preset=validate_dashboard_preset(
                options.get(CONF_DASHBOARD_PRESET)
            ),
            language=validate_dashboard_language(
                options.get(CONF_DASHBOARD_LANGUAGE)
            ),
            tile_size=validate_dashboard_tile_size(
                options.get(CONF_DASHBOARD_TILE_SIZE)
            ),
            layout=validate_dashboard_layout(
                options.get(CONF_DASHBOARD_LAYOUT)
            ),
            photo=validate_dashboard_photo(
                options.get(CONF_DASHBOARD_PHOTO)
            ),
            readings=validate_dashboard_readings(
                options.get(CONF_DASHBOARD_READINGS)
            ),
            buttons=validate_dashboard_buttons(
                options.get(CONF_DASHBOARD_BUTTONS)
            )
            == "on",
            feed_entity=validate_dashboard_feed_entity(
                options.get(CONF_DASHBOARD_FEED_ENTITY)
            ),
            heater_entity=validate_dashboard_heater_entity(
                options.get(CONF_DASHBOARD_HEATER_ENTITY)
            ),
            heater_switch_entity=(
                validate_dashboard_heater_switch_entity(
                    options.get(
                        CONF_DASHBOARD_HEATER_SWITCH_ENTITY
                    )
                )
            ),
            heater_probe_entity=(
                validate_dashboard_heater_probe_entity(
                    options.get(
                        CONF_DASHBOARD_HEATER_PROBE_ENTITY
                    )
                )
            ),
            heater_target_entity=(
                validate_dashboard_heater_target_entity(
                    options.get(
                        CONF_DASHBOARD_HEATER_TARGET_ENTITY
                    )
                )
            ),
            heater_alarm_entity=(
                validate_dashboard_heater_alarm_entity(
                    options.get(
                        CONF_DASHBOARD_HEATER_ALARM_ENTITY
                    )
                )
            ),
            heater_tank=validate_dashboard_tank_pick(
                options.get(CONF_DASHBOARD_HEATER_TANK)
            ),
            feed_tank=validate_dashboard_tank_pick(
                options.get(CONF_DASHBOARD_FEED_TANK)
            ),
            photo_tank=validate_dashboard_tank_pick(
                options.get(CONF_DASHBOARD_PHOTO_TANK)
            ),
            card_set=effective_dashboard_card_set(options),
            card_set_explicit=(
                options.get(CONF_DASHBOARD_CARD_SET)
                in ("full", "set", "compact")
            ),
            card_look=validate_dashboard_card_look(
                options.get(CONF_DASHBOARD_CARD_LOOK)
            ),
            graph_style=validate_dashboard_graph_style(
                options.get(CONF_DASHBOARD_GRAPH_STYLE)
            ),
            show_unused_tanks=validate_show_unused_tanks(
                options.get(CONF_SHOW_UNUSED_TANKS)
            ),
            dashboard_columns=validate_dashboard_columns(
                options.get(CONF_DASHBOARD_COLUMNS)
            ),
            graph_stats=validate_dashboard_graph_stats(
                options.get(CONF_DASHBOARD_GRAPH_STATS)
            ),
        )

    def shows(self, key: str) -> bool:
        return key in self.cards

    def shows_generic(self) -> bool:
        """Generic readings have no tick of their own.

        They show by default; unticking every card is the
        master off switch that hides them too.
        """
        return bool(self.cards)

    def overlays_lines(self, reading_key: str) -> bool:
        if self.range_lines == "none":
            return False
        return True


def dashboard_url_path(entry_id: str) -> str:
    """One dashboard per config entry; url_paths need a hyphen."""
    return f"seneye-{str(entry_id)[:8].lower()}"


# User-limit line colours on the graphs (reporter ask):
# confirmed min line green, max line red, warning line
# orange; an unconfirmed suggestion draws grey and is
# named as such, never as a safe zone.
_RANGE_MIN_COLOR = "#43a047"
_RANGE_MAX_COLOR = "#e53935"
_RANGE_WARNING_COLOR = "#fb8c00"
_RANGE_LINE_UNCONFIRMED_COLOR = "#9e9e9e"


def _history_card(
    title: str,
    entity_id: str,
    hours: int = 24,
    range_entities: tuple[tuple[str, str], ...] = (),
    range_confirmed: bool = False,
) -> dict:
    """24h graph, with user-limit lines overlaid when present.

    The history-graph card has no threshold/shaded-band option,
    so each limit line is a constant sensor entity in the same
    unit. ``range_entities`` is (line_key, entity_id) pairs
    already resolved from the registry; empty when graph
    ranges are off. Unconfirmed suggestions are named and
    coloured as unconfirmed, never as a safe zone.
    """
    entities = [{"entity": entity_id, "name": title}]
    for line_key, line_entity_id in range_entities:
        suffix = line_key.rsplit("_", 1)[1]
        if suffix == "warning":
            name = (
                "Your warning"
                if range_confirmed
                else "Unconfirmed warning (not judging)"
            )
            color = (
                _RANGE_WARNING_COLOR
                if range_confirmed
                else _RANGE_LINE_UNCONFIRMED_COLOR
            )
        else:
            name = (
                f"Your limit {suffix}"
                if range_confirmed
                else f"Unconfirmed limit {suffix} (not judging)"
            )
            color = (
                _RANGE_MAX_COLOR
                if suffix == "max"
                else _RANGE_MIN_COLOR
            ) if range_confirmed else (
                _RANGE_LINE_UNCONFIRMED_COLOR
            )
        entities.append(
            {"entity": line_entity_id, "name": name, "color": color}
        )
    return {
        "type": "history-graph",
        "title": title,
        "hours_to_show": hours,
        "refresh_interval": 300,
        "entities": entities,
    }


def _range_entities(device: dict, reading_key: str):
    entities = device["entities"]
    return tuple(
        (line_key, entities[line_key])
        for line_key in RANGE_LINES.get(reading_key, ())
        if line_key in entities
    )


def _status_card(device: dict) -> dict | None:
    entities = device["entities"]
    rows = [
        entities[key]
        for key in STATUS_KEYS + PROBLEM_KEYS
        if key in entities
    ]
    if not rows:
        return None
    return {
        "type": "entities",
        "title": f"{device['name']} status",
        "entities": rows,
    }


def _reading_card(
    device: dict, key: str, settings: DashboardSettings
) -> dict:
    """Current reading in the header, graph under it.

    A history-graph title is static text, it cannot show the
    live value (tester ask, 2026-12-22). A tile card on top of
    the graph in a vertical stack is the built-in way: tile
    shows name + current state, graph keeps its own title off
    so the header is not doubled. Header off: plain titled
    graph, no tile.
    """
    entities = device["entities"]
    graph = _history_card(
        _reading_title(key),
        entities[key],
        settings.hours,
        _range_entities(device, key)
        if settings.overlays_lines(key)
        else (),
        range_confirmed=bool(device.get("range_confirmed")),
    )
    if settings.header != "on":
        return graph
    del graph["title"]
    return {
        "type": "vertical-stack",
        "cards": [
            {
                "type": "tile",
                "entity": entities[key],
                "name": _reading_title(key),
            },
            graph,
        ],
    }


def _shown_reading(
    device: dict, key: str, settings: DashboardSettings
) -> bool:
    """Whether a reading's presentation shows (master tick).

    Known readings follow their tick; generic readings show
    unless every card is unticked.
    """
    if key in READING_TITLES:
        return settings.shows(key)
    return settings.shows_generic()


def _scoped(pick: str, device: dict | None) -> bool:
    """Whether a heater/feed/photo pick belongs to a tank.

    ``device`` carries its Seneye device_id and the tank
    count (stamped by build_dashboard_config); a direct
    caller with one device dict gets single-tank behaviour.
    """
    if device is None:
        return True
    return dashboard_tank_scoped(
        pick, device.get("device_id"),
        device.get("_tank_count", 1),
    )


def _heater_card(
    settings: DashboardSettings, device: dict | None = None
) -> dict | None:
    """Heater controller tile, or None.

    The tile shows the climate entity's state under the
    temperature; tapping it opens that entity's own
    controls. No pick = no card at all, in any form. The
    tile only ever appears on the heater's own tank: with
    several tanks and no tank picked it appears nowhere
    until the user picks which tank it belongs to.
    """
    if not settings.heater_entity:
        return None
    if not _scoped(settings.heater_tank, device):
        return None
    return {
        "type": "tile",
        "entity": settings.heater_entity,
        "name": "Heater",
    }


def _reading_cards(
    device: dict, keys, settings: DashboardSettings
) -> list[dict]:
    entities = device["entities"]
    cards: list[dict] = []
    for key in keys:
        if key not in entities or not _shown_reading(
            device, key, settings
        ):
            continue
        cards.append(_reading_card(device, key, settings))
        if key == "temperature":
            # Built-in forms only (the shipped cards carry
            # heater_entity in their own config instead):
            # the heater tile sits right under the
            # temperature card, once per tank view. If the
            # temperature reading is unticked or missing,
            # there is no temperature card to sit under, so
            # no heater tile either.
            heater = _heater_card(settings, device)
            if heater is not None:
                cards.append(heater)
    return cards


def _photo_card(device: dict, settings: DashboardSettings):
    """Tank photo as a built-in picture card, or None.

    The photo pick is honoured in every form: shipped cards
    carry it in their header, HA built-in forms get this
    picture card at the top of the tank view (once per tank).
    """
    if not settings.photo or not _scoped(
        settings.photo_tank, device
    ):
        return None
    return {
        "type": "picture",
        "image": settings.photo,
        "title": device["name"],
    }


def _spectrum_title(device: dict) -> str:
    """Primary spectrum title from its source widget.

    "PAR spectrum" only when the PAR widget supplied the
    point, "Lux spectrum" only when the LUX widget did (a
    Home/Pond spectrum is Lux by model). Unknown source is
    the neutral "Light spectrum" — never a guessed PAR.
    """
    source = str(device.get("spectrum_source") or "").lower()
    if source == "par":
        return "RAW Spectrum (PAR)"
    if source == "lux" or _model_key(device) in ("home", "pond"):
        return "RAW Spectrum (Lux)"
    return "RAW Spectrum"


def _spectrum_history_card(entities, keys, title, settings):
    rgb = [key for key in keys if key in entities]
    if not rgb:
        return None
    return {
        "type": "history-graph",
        "title": f"{title} RGB",
        "hours_to_show": settings.hours,
        "refresh_interval": 300,
        "entities": [
            {
                "entity": entities[key],
                "name": _SPECTRUM_NAMES[key],
                "color": _SPECTRUM_COLORS[key],
            }
            for key in rgb
        ],
    }


def _spectrum_note_card(device: dict) -> dict:
    """Honest placeholder when there is no spectrum curve.

    The spectrum section must never silently vanish from a
    dashboard that has it ticked: say there is no data yet
    and why (fetch pending, board not matched by identity,
    spectrum off, stale point), with where to look.
    """
    reason = str(device.get("spectrum_status") or "").strip()
    if not reason or reason == "ok":
        reason = "no spectrum point for this tank yet"
    return {
        "type": "markdown",
        "content": (
            "## RAW Spectrum\n\n"
            "No spectrum data yet — " + reason + ".\n\n"
            "Spectrum comes from the seneye.me website "
            "(the official API sends no colour data) and is "
            "matched to a tank by tank name or device id "
            "only, never guessed. See the spectrum sensors "
            "on the device page or download diagnostics "
            "from **Settings -> Devices & services -> "
            "Seneye** if this stays."
        ),
    }


def _spectrum_cards(
    device: dict, settings: DashboardSettings
) -> list[dict]:
    """Built-in spectrum presentation, one graph only.

    Big spectrum (opt-in, off by default since
    v0.5.20) is the full presentation:
    curve picture + B/G/R tiles + RGB history for the one
    shown spectrum (PAR preferred when both widgets
    supplied data, Lux when that is all the tank reports;
    Home/Pond Lux only). On a Reef the duplicate distinct
    Lux sensors/picture are not created at all (v0.5.19);
    a stale set in the entity dict is never shown beside
    the PAR spectrum. With it off, the curve picture only. If a widget has B/G/R sensors but
    no curve picture entity yet, its RGB history is the
    sole presentation instead of nothing. The shipped-card
    forms draw the curve in-card and call this for the
    big-spectrum extra. No spectrum entities/data at all
    still returns an honest note card with the reason —
    the section never silently vanishes while ticked —
    but the note never sits beside a picture/RGB
    history that did generate (a stale point is still
    data on screen, not "no spectrum data yet").

    Seneye sends only B/G/R percentages, so a curve through
    those three reported points is all that is ever drawn
    -- no weighting shape presented as measured.
    """
    if not settings.shows("spectrum"):
        return []
    entities = device["entities"]
    # Home/Pond spectrum is Lux only: a PAR-widget point is
    # never shown for them under any title.
    if _model_key(device) in ("home", "pond") and str(
        device.get("spectrum_source") or ""
    ).lower() == "par":
        return [_spectrum_note_card(device)]
    title = _spectrum_title(device)
    # A Lux-primary spectrum plus stale distinct-Lux entities
    # would show the same Lux data twice: the primary already
    # is the Lux spectrum, so the duplicate set is dropped.
    if title == "RAW Spectrum (Lux)" and device.get("spectrum_source"):
        entities = {
            key: value
            for key, value in entities.items()
            if not key.startswith("lux_light_")
            and key != "lux_spectrum_curve"
        }
    # One spectrum section: the primary (PAR on a Reef) when
    # its picture/sensors exist, else the distinct Lux set
    # (unknown-model tanks only; Reef has no Lux set).
    if "spectrum_curve" in entities or any(
        key in entities for key in SPECTRUM_KEYS
    ):
        widgets = [(title, "spectrum_curve", SPECTRUM_KEYS)]
    else:
        widgets = [
            ("RAW Spectrum (Lux)", "lux_spectrum_curve",
             LUX_SPECTRUM_KEYS)
        ]
    cards: list[dict] = []
    if settings.big_spectrum:
        stack: list[dict] = []
        for widget_title, picture_key, rgb_keys in widgets:
            if picture_key in entities:
                stack.append(
                    {
                        "type": "picture-entity",
                        "entity": entities[picture_key],
                        "name": widget_title,
                        "show_state": False,
                        "show_name": True,
                    }
                )
            tiles = [
                {
                    "type": "tile",
                    "entity": entities[key],
                    "name": _SPECTRUM_NAMES[key],
                }
                for key in rgb_keys
                if key in entities
            ]
            if tiles:
                stack.append(
                    {"type": "horizontal-stack", "cards": tiles}
                )
        if stack:
            cards.append(
                {"type": "vertical-stack", "cards": stack}
            )
        for widget_title, _picture_key, rgb_keys in widgets:
            history = _spectrum_history_card(
                entities, rgb_keys, widget_title, settings
            )
            if history is not None:
                cards.append(history)
        # Note only when nothing could be shown. A stale
        # point still has entities/data on screen; adding
        # "No spectrum data yet" beside the picture/RGB
        # history was the empty card hanging on next to
        # the real spectrum (reporter, v0.5.25 panel).
        if not cards:
            cards.append(_spectrum_note_card(device))
        return cards
    for widget_title, picture_key, rgb_keys in widgets:
        if picture_key in entities:
            cards.append(
                {
                    "type": "picture-entity",
                    "entity": entities[picture_key],
                    "name": widget_title,
                    "show_state": False,
                    "show_name": True,
                }
            )
        else:
            history = _spectrum_history_card(
                entities, rgb_keys, widget_title, settings
            )
            if history is not None:
                cards.append(history)
    if not cards:
        cards.append(_spectrum_note_card(device))
    return cards


# --- Extra cards (v0.4.0 toggles) ---------------------------------
#
# Banner and gauges judge readings against the user's limits,
# so both need confirmed limits: Graph ranges Off or an
# unconfirmed preset means no judgement (nothing honest to
# judge against), and the options text says so. Unconfirmed
# still shows a plain note card (when the banner pick is on)
# so the missing judgement is never silent. The banner
# compares live against the line sensor entities, so tweaking
# a limit number moves the banner threshold with no rebuild.
# Gauge segments are static card config, so a limit tweak
# rebuilds the dashboard (limit values are part of the sync
# signature below). Gauge colours come from the user's own
# bounds — green/red, plus the NH3 amber warning zone
# between its warning and max. The
# gauge axis padding beyond the bounds is a display scale
# only, disclosed in the README; it judges nothing.

_GAUGE_RED = "#db4437"
_GAUGE_YELLOW = "#f4b400"
_GAUGE_GREEN = "#43a047"
# Water readings with user limits to gauge against. NH4 has
# no gauge: its scale changes with the ppb/ppm pick.
GAUGE_KEYS = ("temperature", "ph", "nh3", "o2")


def _range_display_values(device: dict) -> dict:
    """Limit values in display units for gauge segments.

    Real sync supplies them (confirmed preset + user tweaks,
    converted to the picked temperature unit). No fallback:
    a device dict built without them gets no gauges, never
    Reef preset segments.
    """
    values = device.get("range_values")
    if isinstance(values, dict) and values:
        return values
    return {}


def _banner_card(device: dict, settings: DashboardSettings):
    """Out-of-limits warning, only visible when a reading is out.

    One conditional card: an OR of numeric_state conditions,
    each comparing a reading against its user-limit entity
    (HA conditions accept a sensor entity as the threshold),
    over a markdown card whose template lists whichever
    readings are out, with live values and units. Inside the
    limits, the card renders nothing. Independent of the
    cards-shown and range-lines picks: hiding a graph never
    hides the warning for it.

    Unconfirmed limits judge nothing: instead of a warning
    that could fire (or stay silent) against a preset nobody
    chose, a plain note says the limits are unconfirmed and
    where to confirm them.
    """
    if not settings.banner:
        return None
    entities = device["entities"]
    if not device.get("range_confirmed"):
        if not any(
            line_key in entities
            for line_keys in RANGE_LINES.values()
            for line_key in line_keys
        ):
            return None
        return {
            "type": "markdown",
            "content": (
                "## ? "
                + device["name"]
                + " user limits unconfirmed\n\n"
                "The limit lines are an unconfirmed preset "
                "suggestion, so readings are **not judged** "
                "against them — no out-of-limits warning "
                "will show. Confirm Reef, Freshwater or Off "
                "in **Settings → Devices & services → "
                "Seneye → Configure → Safety ranges**."
            ),
        }
    conditions = []
    lines = [
        "## ⚠️ "
        + device["name"]
        + " outside your user limits"
    ]
    # Water readings only, min/max only: light readings
    # below their min at night and NH3/NH4 in their warning
    # zone never raise the banner.
    for key in RANGE_ALERT_KEYS:
        line_keys = RANGE_LINES[key]
        if key not in entities:
            continue
        for line_key in line_keys:
            if line_key in RANGE_WARNING_KEYS:
                continue
            if line_key not in entities:
                continue
            reading = entities[key]
            line = entities[line_key]
            is_min = line_key.endswith("_safe_min")
            conditions.append(
                {
                    "condition": "numeric_state",
                    "entity_id": reading,
                    "below" if is_min else "above": line,
                }
            )
            word = "low" if is_min else "high"
            bound = "your limit min" if is_min else "your limit max"
            sign = "<" if is_min else ">"
            lines.append(
                "{% set v = states('" + reading + "') | float(none) %}"
                "{% set t = states('" + line + "') | float(none) %}"
                "{% if v is not none and t is not none and v "
                + sign
                + " t %}"
                "**" + _reading_title(key) + " " + word + ":** {{ v }} "
                "{{ state_attr('" + reading
                + "', 'unit_of_measurement') or '' }} "
                "(" + bound + " {{ t }})"
                "{% endif %}"
            )
    if not conditions:
        return None
    return {
        "type": "conditional",
        "conditions": [{"condition": "or", "conditions": conditions}],
        "card": {
            "type": "markdown",
            "content": "\n\n".join(lines),
        },
    }


def _gauge_card(device: dict, key: str):
    """Dial for one water reading, green inside your limits.

    Segments are static config built from the current limit
    values (confirmed preset + tweaks); a tweak rebuilds the
    dashboard so the colours follow. Needs confirmed limits
    and the line entities present: Off or unconfirmed, no
    gauges. Green/red only, at the user's bounds; the axis
    extends past the bounds as a disclosed display scale so
    an out-of-limits needle still moves.
    """
    if not device.get("range_confirmed"):
        return None
    entities = device["entities"]
    line_keys = RANGE_LINES[key]
    if key not in entities or any(
        line_key not in entities for line_key in line_keys
    ):
        return None
    values = _range_display_values(device)
    if any(line_key not in values for line_key in line_keys):
        return None
    if key in ("temperature", "ph"):
        low = float(values[line_keys[0]])
        high = float(values[line_keys[1]])
        # A tweaked min == max (or inverted) must not make a
        # zero-width axis HA cannot draw.
        span = max(high - low, 1.0)
        axis_min = round(low - span * 0.6, 3)
        axis_max = round(max(high, low) + span * 0.6, 3)
        segments = [
            {"from": axis_min, "color": _GAUGE_RED},
            {"from": low, "color": _GAUGE_GREEN},
            {"from": high, "color": _GAUGE_RED},
        ]
    elif key == "nh3":
        warning = max(float(values[line_keys[0]]), 0.0)
        high = max(float(values[line_keys[1]]), warning)
        axis_min = 0
        # Limit max tweaked to 0 must not make min == max == 0.
        axis_max = round(max(high * 2, 0.01), 4)
        segments = [
            {"from": 0, "color": _GAUGE_GREEN},
            {"from": warning, "color": _GAUGE_YELLOW},
            {"from": high, "color": _GAUGE_RED},
        ]
    else:  # o2: inside the limit above the minimum
        low = max(float(values[line_keys[0]]), 0.0)
        axis_min = 0
        # Limit min tweaked to 0 must not make min == max == 0.
        axis_max = round(max(low * 1.6, 1.0), 3)
        segments = [
            {"from": 0, "color": _GAUGE_RED},
            {"from": low, "color": _GAUGE_GREEN},
        ]
    return {
        "type": "gauge",
        "entity": entities[key],
        "name": f"{_reading_title(key)} (your limits)",
        "min": axis_min,
        "max": axis_max,
        "needle": True,
        "segments": segments,
    }


def _gauge_cards(device: dict, settings: DashboardSettings) -> list[dict]:
    # Gauges are a presentation of ticked readings: unticking
    # a reading hides its gauge too (the warning banner is
    # the one safety exception). Stated in options/README.
    if not settings.gauges:
        return []
    return [
        card
        for key in GAUGE_KEYS
        if settings.shows(key)
        for card in [_gauge_card(device, key)]
        if card is not None
    ]


def _slide_countdown_card(device: dict, settings: DashboardSettings):
    """Big slide days-left dial, one colour scheme everywhere.

    Same scheme as the card bar/ring: red at 0/expired,
    yellow 1-7 days, green 8+. The 30-day full scale is an
    assumed slide life (Seneye reports days left/expiry, not
    a start date), labelled in the name; a slide reporting
    more days widens the axis instead of pegging silently.
    Slide data follows the Status tick: unticking Status
    hides the countdown dial too.
    """
    if not settings.slide_countdown or not settings.shows("status"):
        return None
    entities = device["entities"]
    if "slide_days_left" not in entities:
        return None
    days = device.get("slide_days_left")
    axis_max = 30
    if isinstance(days, (int, float)) and not isinstance(days, bool):
        axis_max = max(30, int(days))
    return {
        "type": "gauge",
        "entity": entities["slide_days_left"],
        "name": "Slide countdown (assumed 30-day life)",
        "min": 0,
        "max": axis_max,
        "needle": True,
        "segments": [
            {"from": 0, "color": _GAUGE_RED},
            {"from": 1, "color": _GAUGE_YELLOW},
            {"from": 8, "color": _GAUGE_GREEN},
        ],
    }


def _long_term_stats_cards(
    device: dict, keys, settings: DashboardSettings
) -> list[dict]:
    """30-day statistics graphs (mean/min/max per day).

    Only shown readings, all of which are state_class
    measurement, so HA keeps long-term statistics for them.
    """
    if not settings.long_term_stats:
        return []
    entities = device["entities"]
    return [
        {
            "type": "statistics-graph",
            "title": f"{_reading_title(key)} (30 days)",
            "entities": [
                {"entity": entities[key], "name": _reading_title(key)}
            ],
            "days_to_show": 30,
            "period": "day",
            "chart_type": "line",
            "stat_types": ["mean", "min", "max"],
        }
        for key in keys
        if key in entities and _shown_reading(device, key, settings)
    ]


def _compare_view(devices: list[dict], settings: DashboardSettings):
    """All tanks on shared temperature + pH graphs.

    Only with more than one tank; a single tank is a no-op.
    Compare is a presentation of ticked readings: unticking
    Temperature or pH removes that compare graph, unticking
    both removes the Compare tab.
    """
    if not settings.tank_compare or len(devices) < 2:
        return None
    cards = []
    for key in ("temperature", "ph"):
        if not settings.shows(key):
            continue
        entities = [
            {"entity": device["entities"][key], "name": device["name"]}
            for device in devices
            if key in device["entities"]
        ]
        if len(entities) >= 2:
            cards.append(
                {
                    "type": "history-graph",
                    "title": f"{_reading_title(key)} compare",
                    "hours_to_show": settings.hours,
                    "refresh_interval": 300,
                    "entities": entities,
                }
            )
    if not cards:
        return None
    return {
        "title": "Compare",
        "path": "compare",
        "icon": "mdi:chart-line",
        "cards": cards,
    }


def _extra_top_cards(
    device: dict, settings: DashboardSettings
) -> list[dict]:
    """Banner, gauges, countdown: top of the tank view."""
    cards = []
    banner = _banner_card(device, settings)
    if banner is not None:
        cards.append(banner)
    cards.extend(_gauge_cards(device, settings))
    countdown = _slide_countdown_card(device, settings)
    if countdown is not None:
        cards.append(countdown)
    return cards


def _seneye_style_views(
    devices: list[dict], settings: DashboardSettings
) -> list[dict]:
    views = []
    for index, device in enumerate(devices):
        status = (
            _status_card(device) if settings.shows("status") else None
        )
        spectrum = (
            _spectrum_cards(device, settings)
            if settings.shows("spectrum")
            else []
        )
        water = _reading_cards(device, WATER_KEYS, settings)
        light = _reading_cards(device, LIGHT_KEYS, settings)
        generic = _reading_cards(
            device, generic_reading_keys(device), settings
        )
        if settings.order == "water":
            cards = (
                water + generic + ([status] if status else [])
                + spectrum + light
            )
        elif settings.order == "light":
            cards = (
                spectrum + light + ([status] if status else [])
                + water + generic
            )
        else:
            # Status, spectrum, then every reading in
            # seneye.me order, generic readings after them.
            cards = (
                ([status] if status else [])
                + spectrum
                + _reading_cards(device, READING_TITLES, settings)
                + generic
            )
        # Extras: banner/gauges/countdown on top whatever the
        # order pick (a warning buried under graphs is no
        # warning); photo under them; 30-day stats last.
        photo = _photo_card(device, settings)
        cards = (
            _extra_top_cards(device, settings)
            + ([photo] if photo else [])
            + cards
            + _long_term_stats_cards(
                device,
                list(READING_TITLES) + generic_reading_keys(device),
                settings,
            )
        )
        views.append(
            {
                "title": device["name"],
                "path": f"tank-{index}",
                "icon": DASHBOARD_ICON,
                "cards": cards,
            }
        )
    return views


def _compact_views(
    devices: list[dict], settings: DashboardSettings
) -> list[dict]:
    # Compact has no spectrum presentation by default (tiles
    # + one graph is the form); Big spectrum is the opt-in
    # that brings the spectrum extra into Compact too, and
    # it still needs the spectrum tick. Header off drops the
    # tile over the temperature graph; the tile grid itself
    # always shows current values.
    views = []
    for index, device in enumerate(devices):
        entities = device["entities"]

        def tiles(keys):
            return [
                {
                    "type": "tile",
                    "entity": entities[key],
                    "name": _reading_title(key),
                }
                for key in keys
                if key in entities
                and _shown_reading(device, key, settings)
            ]

        def grid(title, tile_cards):
            return {
                "type": "grid",
                "title": title,
                "columns": 2,
                "square": False,
                "cards": tile_cards,
            }

        status = (
            _status_card(device) if settings.shows("status") else None
        )
        temp_graph = (
            [_reading_card(device, "temperature", settings)]
            if "temperature" in entities
            and settings.shows("temperature")
            else []
        )
        if temp_graph:
            heater = _heater_card(settings, device)
            if heater is not None:
                temp_graph.append(heater)
        generic_tiles = tiles(generic_reading_keys(device))
        if settings.order == "water":
            cards = []
            if tiles(WATER_KEYS) or generic_tiles:
                cards.append(grid(
                    device["name"],
                    tiles(WATER_KEYS) + generic_tiles,
                ))
            cards.extend(temp_graph)
            if tiles(LIGHT_KEYS):
                cards.append(grid("Light", tiles(LIGHT_KEYS)))
            if status:
                cards.append(status)
        elif settings.order == "light":
            cards = []
            if tiles(LIGHT_KEYS):
                cards.append(grid("Light", tiles(LIGHT_KEYS)))
            if tiles(WATER_KEYS) or generic_tiles:
                cards.append(grid(
                    device["name"],
                    tiles(WATER_KEYS) + generic_tiles,
                ))
            cards.extend(temp_graph)
            if status:
                cards.append(status)
        else:
            cards = []
            if tiles(READING_TITLES) or generic_tiles:
                cards.append(grid(
                    device["name"],
                    tiles(READING_TITLES) + generic_tiles,
                ))
            if status:
                cards.append(status)
            cards.extend(temp_graph)
        spectrum = (
            _spectrum_cards(device, settings)
            if settings.big_spectrum and settings.shows("spectrum")
            else []
        )
        photo = _photo_card(device, settings)
        cards = (
            _extra_top_cards(device, settings)
            + ([photo] if photo else [])
            + cards
            + spectrum
            + _long_term_stats_cards(
                device,
                list(READING_TITLES) + generic_reading_keys(device),
                settings,
            )
        )
        views.append(
            {
                "title": device["name"],
                "path": f"tank-{index}",
                "icon": DASHBOARD_ICON,
                "cards": cards,
            }
        )
    return views


def _statistics_card(title: str, entity_id: str) -> dict:
    return {
        "type": "statistics-graph",
        "title": f"{title} (7 days)",
        "entities": [{"entity": entity_id, "name": title}],
        "days_to_show": 7,
        "period": "hour",
        "chart_type": "line",
        "stat_types": ["mean"],
    }


def _grouped_views(
    devices: list[dict], settings: DashboardSettings
) -> list[dict]:
    # Order picks which view comes first; "water" also moves the
    # status card below the water graphs. Graph hours applies to
    # the history graphs only, not the 7-day statistics graphs.
    views = []
    for index, device in enumerate(devices):
        entities = device["entities"]
        status = (
            _status_card(device) if settings.shows("status") else None
        )
        generic_keys = generic_reading_keys(device)
        water_readings = _reading_cards(
            device, list(WATER_KEYS) + generic_keys, settings
        )
        # Long-term stats replaces the 7-day trends in Grouped
        # (30-day cards under the readings would duplicate them).
        if settings.long_term_stats:
            water_stats = _long_term_stats_cards(
                device, list(WATER_KEYS) + generic_keys, settings
            )
        else:
            water_stats = [
                _statistics_card(_reading_title(key), entities[key])
                for key in list(WATER_KEYS) + generic_keys
                if key in entities
                and _shown_reading(device, key, settings)
            ]
        if settings.order == "water":
            water_cards = water_readings + water_stats
            if status:
                water_cards.append(status)
        else:
            water_cards = (
                ([status] if status else [])
                + water_readings
                + water_stats
            )
        photo = _photo_card(device, settings)
        water_cards = (
            _extra_top_cards(device, settings)
            + ([photo] if photo else [])
            + water_cards
        )
        water_view = {
            "title": f"{device['name']} water",
            "path": f"tank-{index}-water",
            "icon": "mdi:water",
            "cards": water_cards,
        }
        light_cards = _reading_cards(device, LIGHT_KEYS, settings)
        if settings.shows("spectrum"):
            light_cards.extend(_spectrum_cards(device, settings))
        if settings.long_term_stats:
            light_cards.extend(
                _long_term_stats_cards(device, LIGHT_KEYS, settings)
            )
        else:
            light_cards.extend(
                _statistics_card(_reading_title(key), entities[key])
                for key in LIGHT_KEYS
                if key in entities and settings.shows(key)
            )
        light_view = None
        if light_cards:
            light_view = {
                "title": f"{device['name']} light",
                "path": f"tank-{index}-light",
                "icon": "mdi:lightbulb-outline",
                "cards": light_cards,
            }
        if settings.order == "light" and light_view is not None:
            views.append(light_view)
            views.append(water_view)
        else:
            views.append(water_view)
            if light_view is not None:
                views.append(light_view)
    return views


def _buttons_host(device: dict, settings: DashboardSettings) -> bool:
    """Whether card buttons have anything to render."""
    entities = device["entities"]
    return settings.buttons and bool(
        "maintenance_switch" in entities
        or "activate_slide" in entities
        or (
            settings.feed_entity
            and _scoped(settings.feed_tank, device)
        )
    )


def _custom_card(
    device: dict,
    settings: DashboardSettings,
    card_type: str = "custom:seneye-card",
    readings: tuple[str, ...] | None = None,
    show_alert: bool | None = None,
    layout: str | None = None,
    extra: dict | None = None,
    include_photo: bool = True,
) -> dict:
    """One shipped card's config with the real entity map filled in.

    Unticked readings/status/spectrum are left out of the
    map and told explicitly (readings pick, show_status/
    show_spectrum false) so a hidden section stays hidden
    instead of placeholdering as not set up, while a
    shown-but-missing entity placeholders with its real
    reason. The one exception is the warning: on an
    alert-bearing card (full/readings/compact) with the
    banner pick on, the warning readings and their limit
    entities are handed over even when unticked, so hiding
    a graph/tile never silences its out-of-limits warning.
    Generic readings ride along on reading cards. The map
    otherwise holds only what this kind renders (compact:
    no button/problem/slide/spectrum entities; status: no
    readings/ranges/spectrum). ``readings`` narrows the
    tile pick per card; ``extra`` carries card-specific
    keys such as the graph card's reading. The photo goes
    on one card per tank (``include_photo``), never repeated
    down a card set.
    """
    kind = {
        "custom:seneye-card": "full",
        "custom:seneye-readings-card": "readings",
        "custom:seneye-light-card": "light",
        "custom:seneye-status-card": "status",
        "custom:seneye-compact-card": "compact",
        "custom:seneye-graph-card": "graph",
    }.get(card_type, "full")
    effective_layout = layout or settings.layout
    entities = device["entities"]
    generic = generic_reading_keys(device)
    card_entities: dict[str, str] = {}
    if kind in ("full", "readings", "light", "compact", "graph"):
        for key in WATER_KEYS + LIGHT_KEYS:
            if kind == "light" and key in WATER_KEYS:
                continue
            if kind == "readings" and key in LIGHT_KEYS:
                continue
            if (
                key in entities
                and settings.shows(key)
                and _supported_key(device, key)
            ):
                card_entities[key] = entities[key]
        if kind in ("full", "readings", "compact", "graph"):
            if settings.shows_generic():
                for key in generic:
                    card_entities[key] = entities[key]
    # Warning entities are independent of the cards tick.
    alert_bearing = kind in ("full", "readings", "compact")
    if settings.banner and alert_bearing:
        for key in RANGE_ALERT_KEYS:
            if key in entities and _supported_key(device, key):
                card_entities[key] = entities[key]
    if settings.shows("status") and kind in ("full", "status"):
        for key in STATUS_KEYS + PROBLEM_KEYS:
            if key in entities:
                card_entities[key] = entities[key]
    elif settings.shows("status") and kind == "compact":
        # The strip reads only the status entity for its pill;
        # no slide/problem entities, so no slide section.
        if "status" in entities:
            card_entities["status"] = entities["status"]
    if settings.shows("spectrum") and (
        (kind in ("full", "light")
         and effective_layout != "compact")
        # The graph card's RAW/RGB chips read the same
        # spectrum entities; unticking RAW Spectrum in
        # Dashboard cards hides both chips with it.
        or kind == "graph"
    ):
        for key in SPECTRUM_KEYS + LUX_SPECTRUM_KEYS:
            if key in entities and _supported_key(device, key):
                card_entities[key] = entities[key]
    # Card action buttons render on full/status only.
    if kind in ("full", "status"):
        for key in ("maintenance_switch", "activate_slide"):
            if key in entities:
                card_entities[key] = entities[key]
    if kind in ("full", "readings", "light", "compact", "graph"):
        for reading_key, line_keys in RANGE_LINES.items():
            if kind == "light" and reading_key not in LIGHT_KEYS:
                continue
            if kind == "readings" and reading_key in LIGHT_KEYS:
                continue
            # Limit entities feed the warning (banner pick,
            # alert-bearing kinds, water readings), tile
            # colours and the in-card graph lines. A shown
            # reading always carries its limits so its tile
            # can judge; range-lines "none" hides the graph
            # lines via show_range_lines below, not the
            # judgement.
            judgement_on = settings.overlays_lines(
                reading_key
            ) or (settings.banner and alert_bearing)
            if not (
                (
                    settings.banner
                    and alert_bearing
                    and reading_key in RANGE_ALERT_KEYS
                )
                or (settings.shows(reading_key) and judgement_on)
            ):
                continue
            for line_key in line_keys:
                if line_key in entities:
                    card_entities[line_key] = entities[line_key]
    card = {
        "type": card_type,
        # Generated-card marker: the card editor must not
        # auto-fill (and thereby resurrect deliberately
        # omitted entities/readings or dirty the config)
        # when this card is merely opened. The editor drops
        # the marker on the user's first real change.
        "seneye_generated": True,
        "name": device["name"],
        "language": settings.language,
        "theme": settings.theme,
        "tile_size": settings.tile_size,
        "layout": effective_layout,
        "entities": card_entities,
        # Alert strip only where readings render; status,
        # light and graph never duplicate it. The caller
        # adds the conditional banner instead when no
        # alert-bearing card is present, so the warning is
        # presented exactly once per tank.
        "show_alert": (
            (settings.banner if show_alert is None else show_alert)
            if alert_bearing
            else False
        ),
    }
    # Accent: omitted in auto mode so the preset colour
    # (or neutral teal) applies; "theme" follows the HA
    # theme accent; a custom colour wins.
    if settings.accent:
        card["accent"] = settings.accent
    if settings.range_lines == "none" and kind in (
        "full", "readings", "light", "compact", "graph"
    ):
        card["show_range_lines"] = False
    # No preset label unless the user picked one: never a
    # Reef label on a tank nobody labelled.
    if settings.preset != "none":
        card["preset"] = settings.preset
    if kind in ("full", "status"):
        card["show_buttons"] = settings.buttons
    if kind in ("full", "status", "compact") and not settings.shows(
        "status"
    ):
        card["show_status"] = False
    if (
        kind in ("full", "light")
        and (
            not settings.shows("spectrum")
            # Generated top/light card: no RAW Spectrum
            # curve/bars unless the Dashboard spectrum
            # curve pick is on (off by default, v0.5.32).
            # Spectrum entities stay in the map so the
            # card editor tick can turn it back on, and
            # graph cards keep their RAW/RGB chips.
            or not settings.spectrum_curve
            or effective_layout == "compact"
        )
    ) or (kind == "graph" and not settings.shows("spectrum")):
        card["show_spectrum"] = False
    # Readings pick + order: omitted only at the true
    # default (every supported reading shown, seneye.me
    # order, no generic readings) so the card keeps its
    # water tiles + light row grouping. Any hidden/unticked
    # reading, or a generic reading, makes the pick
    # explicit. An explicitly empty tile pick is honoured:
    # no tiles, generic included.
    tile_generic = (
        generic
        if settings.shows_generic() and settings.readings
        else []
    )
    if readings is not None:
        card["readings"] = [
            key
            for key in readings
            if settings.shows(key) and _supported_key(device, key)
        ] + (tile_generic if kind == "readings" else [])
    elif kind == "full":
        desired = [
            key
            for key in settings.readings
            if settings.shows(key) and _supported_key(device, key)
        ] + tile_generic
        default_desired = [
            key
            for key in DEFAULT_DASHBOARD_READINGS
            if _supported_key(device, key)
        ]
        if desired != default_desired:
            card["readings"] = desired
    elif kind == "compact":
        if settings.readings != DEFAULT_DASHBOARD_READINGS:
            card["readings"] = [
                key
                for key in settings.readings
                if settings.shows(key)
                and _supported_key(device, key)
            ] + tile_generic
        else:
            strip = [
                key
                for key in ("temperature", "ph", "nh3", "o2")
                if settings.shows(key)
            ]
            if not strip:
                # Only light readings ticked: the strip shows
                # those rather than an empty shell.
                strip = [
                    key
                    for key in settings.readings
                    if settings.shows(key)
                    and _supported_key(device, key)
                ]
            strip = strip + tile_generic
            if strip != ["temperature", "ph", "nh3", "o2"]:
                card["readings"] = strip
    # The card/editor filter unsupported metrics by model
    # even if the config is later hand-edited.
    model = _model_key(device)
    if model is not None:
        card["model"] = model
    if settings.card_look != DEFAULT_DASHBOARD_CARD_LOOK:
        card["look"] = settings.card_look
    if (
        settings.photo
        and include_photo
        and _scoped(settings.photo_tank, device)
    ):
        card["photo"] = settings.photo
    if (
        settings.feed_entity
        and kind in ("full", "status")
        and _scoped(settings.feed_tank, device)
    ):
        card["feed_entity"] = settings.feed_entity
    if kind in ("full", "readings", "compact") and _scoped(
        settings.heater_tank, device
    ):
        if settings.heater_entity:
            card["heater_entity"] = settings.heater_entity
        for key, value in (
            ("heater_switch_entity",
             settings.heater_switch_entity),
            ("heater_probe_entity",
             settings.heater_probe_entity),
            ("heater_target_entity",
             settings.heater_target_entity),
            ("heater_alarm_entity",
             settings.heater_alarm_entity),
        ):
            if value:
                card[key] = value
    if extra:
        card.update(extra)
    return card


def _card_set_cards(
    device: dict,
    settings: DashboardSettings,
    spectrum_bars: bool = False,
) -> list[dict]:
    """Top cards per tank for the card-set pick.

    full: the one all-in-one card (default). set: readings,
    light and status cards stacked, each only when
    its content is shown. compact: the one-line strip.
    Nothing shown = no shell card at all (unticking every
    card must not leave an empty full card behind); the
    caller still adds the warning banner, extras and
    graphs their own picks call for. History graphs below
    are added by the caller either way. The photo rides
    the first card only. ``spectrum_bars``: the graphs
    section below already carries the RAW graph, so the
    top card's spectrum area is compact horizontal B/G/R
    bars instead of a second RAW curve (reporter ask:
    the top card straight across the top, RAW graph not
    in it).
    """
    entities = device["entities"]
    generic = (
        generic_reading_keys(device)
        if settings.readings and settings.shows_generic()
        else []
    )
    picked = settings.readings
    shown_picked = [
        key
        for key in picked
        if settings.shows(key) and _supported_key(device, key)
    ]
    cards: list[dict] = []
    if settings.card_set == "compact":
        if shown_picked or generic or settings.shows("status"):
            cards.append(
                _custom_card(
                    device,
                    settings,
                    card_type="custom:seneye-compact-card",
                    layout="compact",
                    include_photo=False,
                )
            )
    elif settings.card_set != "set":
        has_content = bool(
            shown_picked
            or generic
            or settings.shows("status")
            or (
                settings.shows("spectrum")
                and settings.spectrum_curve
                and settings.layout != "compact"
            )
            or (
                bool(settings.cards)
                and _buttons_host(device, settings)
            )
        )
        if has_content:
            cards.append(
                _custom_card(
                    device,
                    settings,
                    include_photo=False,
                    extra=(
                        {"spectrum_style": "bars"}
                        if spectrum_bars
                        else None
                    ),
                )
            )
    else:
        water = tuple(key for key in picked if key in WATER_KEYS)
        if any(settings.shows(key) for key in water) or generic:
            if any(
                key in shown_picked for key in water
            ) or generic:
                cards.append(
                    _custom_card(
                        device,
                        settings,
                        card_type="custom:seneye-readings-card",
                        readings=water,
                        include_photo=False,
                    )
                )
        light = tuple(
            key
            for key in picked
            if key in LIGHT_KEYS and _supported_key(device, key)
        )
        light_shown = [
            key for key in light if settings.shows(key)
        ]
        # Spectrum ticked keeps the light card even before
        # spectrum data lands: it says "No spectrum data
        # yet" in place of the curve instead of hiding it.
        if light_shown or (
            settings.shows("spectrum")
            and settings.spectrum_curve
        ):
            cards.append(
                _custom_card(
                    device,
                    settings,
                    card_type="custom:seneye-light-card",
                    readings=light,
                    show_alert=False,
                    include_photo=False,
                    extra=(
                        {"spectrum_style": "bars"}
                        if spectrum_bars
                        else None
                    ),
                )
            )
        # Status unticked + buttons on keeps the status card
        # as the buttons host only: show_status false and no
        # status/slide/problem entities (see _custom_card),
        # stated in options/README.
        if settings.shows("status") or (
            bool(settings.cards)
            and _buttons_host(device, settings)
        ):
            cards.append(
                _custom_card(
                    device,
                    settings,
                    card_type="custom:seneye-status-card",
                    include_photo=False,
                )
            )
        # No graph card in the set itself since v0.5.25:
        # the graphs section below the top cards (graph
        # style panel/single/off) is the one graphs
        # presentation, so the set never duplicates it.
    if (
        cards
        and settings.photo
        and _scoped(settings.photo_tank, device)
    ):
        cards[0]["photo"] = settings.photo
    return cards


def _graph_parameters(
    device: dict, settings: DashboardSettings
) -> list[str]:
    """Graph-card parameters for one tank, in panel order.

    Shown readings the tank actually reports (master
    Dashboard cards tick; generic readings included),
    plus RGB and RAW when RAW Spectrum is ticked and the
    spectrum entities exist. Card order picks the order,
    spectrum graphs ride with the light readings.
    """
    entities = device["entities"]
    generic = generic_reading_keys(device)

    def shown(keys):
        return [
            key
            for key in keys
            if key in entities
            and _shown_reading(device, key, settings)
            and _supported_key(device, key)
        ]

    spectrum = []
    if settings.shows("spectrum") and any(
        key in entities and _supported_key(device, key)
        for key in SPECTRUM_KEYS + LUX_SPECTRUM_KEYS
    ):
        spectrum = ["rgb", "raw"]
    if settings.order == "water":
        return (
            shown(WATER_KEYS) + shown(generic)
            + shown(LIGHT_KEYS) + spectrum
        )
    if settings.order == "light":
        return (
            shown(LIGHT_KEYS) + spectrum
            + shown(WATER_KEYS) + shown(generic)
        )
    return shown(READING_TITLES) + shown(generic) + spectrum


def _graph_section_cards(
    device: dict, settings: DashboardSettings
) -> list[dict]:
    """Graphs section under the top card (v0.5.25).

    panel: one Seneye graph card per parameter, chip row,
    header and top border hidden so the stack reads as
    one panel of graphs; each card still carries the
    full entity map, so limits, spectrum and the accent
    pick all apply, and opening one in the editor shows
    the usual graph-card options. single: one graph card
    with its reading chips, opening on the first
    parameter. off: no graphs section. Unticked readings
    get no graph either way (the warning banner is the
    one exception, handled by the caller).
    """
    if settings.graph_style == "off":
        return []
    parameters = _graph_parameters(device, settings)
    if not parameters:
        return []
    # dashboard_graph_stats: the card renders the stats
    # row when show_stats is true; omitted when off so
    # the card default (and its editor toggle) applies.
    stats = {"show_stats": True} if settings.graph_stats else {}
    if settings.graph_style == "single":
        return [
            _custom_card(
                device,
                settings,
                card_type="custom:seneye-graph-card",
                show_alert=False,
                extra={"reading": parameters[0], **stats},
                include_photo=False,
            )
        ]
    return [
        _custom_card(
            device,
            settings,
            card_type="custom:seneye-graph-card",
            show_alert=False,
            extra={
                "reading": key,
                "hide_chip_row": True,
                "hide_header": True,
                "hide_top_border": True,
                **stats,
            },
            include_photo=False,
        )
        for key in parameters
    ]


def _card_views(
    devices: list[dict], settings: DashboardSettings
) -> list[dict]:
    """Shipped-card forms: custom cards + graphs section.

    The card-set pick decides the top cards: the full card,
    the separate readings/light/status cards stacked, or
    the compact strip. Spectrum's one default presentation
    here is the in-card curve (full/light); the compact
    strip and compact layout show none. The graphs
    section below follows the graph-style pick (panel of
    one graph card per reading by default, single card
    with chips, or off). When that section is generated
    it replaces the old built-in extra sections —
    gauges ("(your limits)"), slide countdown, 30-day
    trends and the big-spectrum picture/tiles/RGB
    history — even if a stored toggle from before the
    panel still says on; beside the panel they were
    duplicate black built-in cards and extra RAW
    representations. With graph style off (or no graph
    card to show) those toggles apply here as before,
    and they always apply on the built-in forms. The
    warning is presented exactly once: the alert strip
    on the first alert-bearing card, or the conditional
    banner card when no such card is present (e.g. every
    reading unticked, or a set with only light/status).
    Card order picks graph order.
    """
    views = []
    for index, device in enumerate(devices):
        generic = generic_reading_keys(device)
        below = _graph_section_cards(device, settings)
        # Panel/single present = old extra sections gone.
        extras = [] if below else _gauge_cards(device, settings)
        countdown = (
            None
            if below
            else _slide_countdown_card(device, settings)
        )
        if countdown is not None:
            extras.append(countdown)
        # Panel/single below carries RAW/RGB graphs, so
        # the top card gets B/G/R bars, not a second curve.
        top_cards = _card_set_cards(
            device,
            settings,
            spectrum_bars=bool(below)
            and settings.spectrum_curve,
        )
        # Warning exactly once per tank.
        if settings.banner and not any(
            card.get("show_alert") for card in top_cards
        ):
            banner = _banner_card(device, settings)
            if banner is not None:
                extras = [banner] + extras
        # Photo honoured even with no shipped card to carry
        # it (every card unticked): a picture card instead.
        photo_cards = []
        if (
            settings.photo
            and not top_cards
            and _scoped(settings.photo_tank, device)
        ):
            photo = _photo_card(device, settings)
            if photo is not None:
                photo_cards = [photo]
        spectrum_extra = (
            _spectrum_cards(device, settings)
            if settings.big_spectrum and not below
            else []
        )
        cards = (
            extras
            + photo_cards
            + top_cards
            + spectrum_extra
            + below
            + (
                []
                if below
                else _long_term_stats_cards(
                    device,
                    list(READING_TITLES) + generic,
                    settings,
                )
            )
        )
        views.append(
            {
                "title": device["name"],
                "path": f"tank-{index}",
                "icon": DASHBOARD_ICON,
                "cards": cards,
            }
        )
    return views


_BUILDERS = {
    "card": _card_views,
    "card_set": _card_views,
    "seneye": _seneye_style_views,
    "compact": _compact_views,
    "grouped": _grouped_views,
}


def _config_hash(config: dict) -> str:
    body = {key: value for key, value in config.items() if key != _MARKER}
    return hashlib.sha256(
        json.dumps(body, sort_keys=True, default=str).encode()
    ).hexdigest()


def _unused_note_card(device: dict, only_tank: bool) -> dict:
    """Clear unused marking on a shown unused tank."""
    if only_tank:
        shown = (
            "It is shown because it is the only tank on "
            "this dashboard; with another tank present it "
            "would be hidden by default."
        )
    else:
        shown = (
            "It is shown here because **Show unused tanks** "
            "is on in **Settings → Devices & services → "
            "Seneye → Configure → Dashboard**."
        )
    return {
        "type": "markdown",
        "content": (
            "## Unused tank\n\n"
            "No slide and no real readings yet — only "
            "placeholder values — so this tank is hidden "
            "from the generated dashboard by default. "
            + shown
            + " No entities or data are deleted, and the "
            "tank appears normally by itself once it "
            "reports a slide or real readings."
        ),
    }


def _dashboard_layout(
    settings: DashboardSettings,
) -> tuple[int, int]:
    """(max_columns, graphs_across) for the columns pick.

    Auto caps at three graph cards across — wide enough
    for titles, controls and the chart — and HA fits
    fewer on narrower screens. An explicit 2/3/4 pick is
    honoured as stored.
    """
    pick = validate_dashboard_columns(
        settings.dashboard_columns
    )
    if pick == "auto":
        return 3, 3
    return int(pick), int(pick)


def _grid_options(
    card: dict, settings: DashboardSettings, form: str
) -> dict:
    """HA sections grid size for one generated card.

    HA sections mechanics (the v0.5.28 squeeze fix): a
    grid section spanning N view columns has an inner
    grid 12*N units wide, not 12. The old code spanned
    4 with 6-unit graph cards, so HA packed eight graph
    cards across (titles wrapping, controls stacking)
    and the 12-unit top card took only a quarter width.
    Every size below is therefore scaled by the span:
    full width is 12*span units (or "full"), and a
    panel graph is 12*span/across units, so exactly
    `across` graphs sit side by side on a wide screen.
    As the screen narrows HA collapses section columns
    and the inner grid shrinks with it, so the same
    cards reflow to fewer across, then one across on a
    phone, never narrower than one section column.
    Built-in forms keep stacked full-width graphs on
    Auto; only an explicit 2/3/4 puts them side by side.
    No fixed "rows" anywhere (v0.5.42): a graph card's
    real height (heading + controls + stats + chart)
    exceeds five HA grid rows, and a fixed row count
    made the next row of cards overlap the graph.
    Omitting rows lets HA size each card to its content.
    """
    span, across = _dashboard_layout(settings)
    total = 12 * span
    pick = validate_dashboard_columns(
        settings.dashboard_columns
    )
    if pick == "auto" and form in (
        "seneye", "compact", "grouped"
    ):
        graph_columns = total
    else:
        graph_columns = total // across
    card_type = str(card.get("type") or "")
    if card_type == "custom:seneye-graph-card":
        if card.get("hide_chip_row"):
            return {
                "columns": graph_columns,
                "min_columns": 6,
            }
        # Single graph card with chips: full width.
        return {"columns": "full"}
    if card_type in (
        "custom:seneye-card",
        "custom:seneye-compact-card",
        "conditional",
        "markdown",
        "grid",
    ):
        return {"columns": "full"}
    if card_type in (
        "custom:seneye-readings-card",
        "custom:seneye-light-card",
        "custom:seneye-status-card",
        "entities",
        "gauge",
        "tile",
        "picture",
    ):
        return {"columns": min(graph_columns, 6 * span)}
    if card_type in (
        "history-graph",
        "statistics-graph",
        "picture-entity",
    ):
        return {"columns": graph_columns}
    if card_type == "vertical-stack":
        # Reading stack (tile over graph) or the
        # big-spectrum stack: graph-sized, equal widths.
        return {"columns": graph_columns}
    return {"columns": graph_columns}


def _sections_view(
    view: dict, settings: DashboardSettings, form: str
) -> dict:
    """One generated view as an HA sections view.

    One grid section spanning the whole view width
    (column_span == max_columns; Auto caps max_columns
    at 3), every card carrying span-scaled grid_options
    (see _grid_options for the 12*span inner-grid rule).
    HA's dashboard editor (pencil, top right) drags and
    resizes cards on this grid. Editing the result in
    HA makes it the user's dashboard as always: the
    marker hash stops matching and the integration
    never overwrites it again — deleting that dashboard
    lets the generated one come back.
    """
    max_columns, _across = _dashboard_layout(settings)
    cards = []
    for card in view.get("cards") or []:
        sized = dict(card)
        sized["grid_options"] = _grid_options(
            card, settings, form
        )
        cards.append(sized)
    return {
        "title": view.get("title"),
        "path": view.get("path"),
        "icon": view.get("icon"),
        "type": "sections",
        "max_columns": max_columns,
        "sections": [
            {
                "type": "grid",
                "column_span": max_columns,
                "cards": cards,
            }
        ],
    }


def build_dashboard_config(
    form: str,
    entry_id: str,
    devices: list[dict],
    settings: DashboardSettings | None = None,
) -> dict:
    """Generated Lovelace config for one form and the real devices.

    ``devices`` is [{"name": tank name, "entities": {key: entity_id}}]
    with entity IDs already resolved from the entity registry.
    No settings = the defaults (full card, banner on).
    """
    settings = settings or DashboardSettings()
    # One source of truth for Full vs Card set vs Compact
    # strip: an explicit card-set pick wins over a stale
    # form value; with no explicit pick the form decides.
    # The options flow keeps the two stored picks in sync,
    # so neither silently overrides the other. Seneye style
    # and the HA built-in compact/grouped forms ignore the
    # card-set pick (stated in options/README).
    if form in ("card", "card_set") and not (
        settings.card_set_explicit
        or settings.card_set == "compact"
    ):
        settings = replace(
            settings,
            card_set="set" if form == "card_set" else "full",
        )
    devices = _model_devices(devices)
    # Unused tanks (no slide, never/placeholder readings
    # only; see _is_unused_tank) are hidden by default.
    # Shown unused tanks are renamed "(unused)" so every
    # view/card title says so, and get an explanatory
    # note card. Hiding never leaves an empty dashboard:
    # if every tank is unused the first stays, marked.
    # Compare never carries an unused tank's placeholder
    # values, even when unused tanks are shown.
    unused = [_is_unused_tank(device) for device in devices]
    visible = [
        (device, is_unused)
        for device, is_unused in zip(devices, unused)
        if not is_unused or settings.show_unused_tanks
    ]
    only_unused_kept = False
    if not visible and devices:
        visible = [(devices[0], True)]
        only_unused_kept = True
    shown_devices = []
    for device, is_unused in visible:
        if is_unused and not str(device["name"]).endswith(
            "(unused)"
        ):
            device = {
                **device,
                "name": f"{device['name']} (unused)",
            }
        shown_devices.append((device, is_unused))
    # Tank count rides on each device dict so the
    # heater/feed/photo tank scoping knows whether an
    # unscoped pick is unambiguous (one shown tank) or
    # must stay hidden until its tank is picked (several).
    devices = [
        {**device, "_tank_count": len(shown_devices)}
        for device, _is_unused in shown_devices
    ]
    views = _BUILDERS[form](devices, settings)
    # Unused note at the top of each shown unused tank's
    # first view (grouped has water+light views; the
    # "(unused)" title marks both).
    noted: set[str] = set()
    for (device, is_unused), shown in zip(
        shown_devices, devices
    ):
        if not is_unused or shown["name"] in noted:
            continue
        for view in views:
            if str(view.get("title") or "").startswith(
                shown["name"]
            ):
                view["cards"] = [
                    _unused_note_card(
                        shown, only_unused_kept
                    )
                ] + list(view.get("cards") or [])
                noted.add(shown["name"])
                break
    compare = _compare_view(
        [
            device
            for device, (_shown, is_unused) in zip(
                devices, shown_devices
            )
            if not is_unused
        ],
        settings,
    )
    if compare is not None:
        views.append(compare)
    # Every generated view is an HA sections view (see
    # _sections_view): dashboard_columns applies, panel
    # graphs are equal-size, HA edit drag/resize works
    # on the grid. Compare keeps its own graph sizing.
    views = [
        _sections_view(
            view,
            settings,
            "compare" if view.get("path") == "compare" else form,
        )
        for view in views
    ]
    config: dict[str, Any] = {
        "title": DASHBOARD_TITLE,
        "views": views,
    }
    config[_MARKER] = {
        "form": form,
        "entry_id": str(entry_id),
        "hash": _config_hash(config),
    }
    return config


def _is_managed(config: Any, entry_id: str) -> bool:
    """True only for our generated config, untouched by the user."""
    if not isinstance(config, dict):
        return False
    marker = config.get(_MARKER)
    if not isinstance(marker, dict):
        return False
    if marker.get("entry_id") != str(entry_id):
        return False
    return marker.get("hash") == _config_hash(config)


def _marker_entry_matches(config: Any, entry_id: str) -> bool:
    """True when the config marker names this entry (hash aside)."""
    if not isinstance(config, dict):
        return False
    marker = config.get(_MARKER)
    return bool(
        isinstance(marker, dict)
        and marker.get("entry_id") == str(entry_id)
    )


def _config_has_content(config: Any) -> bool:
    """True when any view still carries a card/section/badge.

    Deleting every view (or every card) leaves a config with
    no content: views missing/empty, or views with no cards,
    sections or badges. That is a deleted dashboard asking to
    be rebuilt, not an edited dashboard to freeze -- but only
    when the dashboard is proven ours (marker or creation
    ownership); see async_sync_dashboard.
    """
    if not isinstance(config, dict):
        return False
    views = config.get("views")
    if not isinstance(views, list):
        return False

    def _view_has_content(view: Any) -> bool:
        if not isinstance(view, dict):
            return False
        if view.get("strategy"):
            return True
        if view.get("cards") or view.get("badges"):
            return True
        sections = view.get("sections")
        if isinstance(sections, list):
            return any(
                isinstance(section, dict)
                and bool(section.get("cards"))
                for section in sections
            )
        return False

    return any(_view_has_content(view) for view in views)


def _lovelace_dashboards(hass) -> dict | None:
    data = hass.data.get("lovelace") if hasattr(hass, "data") else None
    if data is None:
        return None
    dashboards = (
        data.get("dashboards") if isinstance(data, dict)
        else getattr(data, "dashboards", None)
    )
    return dashboards if isinstance(dashboards, dict) else None


def _dashboards_collection(hass):
    """Recover Lovelace's DashboardsCollection, or None.

    HA keeps the collection in a local variable during lovelace
    setup; the registered websocket create handler is bound to it.
    Feature-detected at every step so an HA change degrades to a
    logged no-op instead of breaking setup.
    """
    data = hass.data.get("lovelace") if hasattr(hass, "data") else None
    for owner in (data,):
        collection = getattr(owner, "dashboards_collection", None)
        if collection is not None and hasattr(
            collection, "async_create_item"
        ):
            return collection
    # Search registered websocket handlers for the create command.
    seen: set[int] = set()

    def _walk(value, depth=0):
        if depth > 3 or id(value) in seen:
            return None
        seen.add(id(value))
        if isinstance(value, dict):
            handler = value.get("lovelace/dashboards/create")
            if handler is not None:
                return handler
            for item in value.values():
                found = _walk(item, depth + 1)
                if found is not None:
                    return found
        return None

    handler = _walk(getattr(hass, "data", {}))
    if isinstance(handler, (tuple, list)) and handler:
        handler = handler[0]
    if handler is None:
        return None
    bound = getattr(inspect.unwrap(handler), "__self__", None)
    collection = getattr(bound, "storage_collection", None)
    if collection is not None and hasattr(collection, "async_create_item"):
        return collection
    return None


def _entity_id(hass, domain: str, unique_id: str) -> str | None:
    from homeassistant.helpers import entity_registry as er

    registry = er.async_get(hass)
    return registry.async_get_entity_id(domain, DOMAIN, unique_id)


def _devices_with_entities(
    hass, entry, coordinator, settings: DashboardSettings
) -> list[dict] | None:
    """Real devices + entity IDs, or None if entities not ready yet."""
    data = getattr(coordinator, "data", None) or {}
    # Unused-tank evidence up front: a clearly unused
    # tank hidden by default is skipped entirely here,
    # so its placeholder entities registering late (or
    # never) cannot block the real tanks' dashboard.
    # It is never skipped when it is the only tank or
    # show_unused_tanks is on (the builder marks it).
    spectrum_all = getattr(coordinator, "spectrum", None) or {}
    evidence = {
        device_id: _unused_evidence(
            device, spectrum_all.get(device_id)
        )
        for device_id, device in data.items()
    }
    unused_ids = {
        device_id
        for device_id, ev in evidence.items()
        if _is_unused_tank(ev)
    }
    hide_unused = (
        not settings.show_unused_tanks
        and len(unused_ids) < len(data)
    )
    devices = []
    for device_id, device in data.items():
        if hide_unused and device_id in unused_ids:
            continue
        entities: dict[str, str] = {}
        # Readings are the point of the dashboard: if a needed
        # reading entity is not registered yet, wait and retry
        # rather than saving a dashboard with holes in it.
        # Needed = shown (generic readings included), or a
        # warning reading the banner judges even when its
        # card is unticked. Gauges/compare/trends only
        # present ticked readings, so they need nothing
        # extra. A hidden, unused reading never blocks.
        def _needed(key: str) -> bool:
            if key in READING_TITLES:
                if settings.shows(key):
                    return True
            elif settings.shows_generic():
                return True
            return key in RANGE_ALERT_KEYS and settings.banner

        device_dict = {
            "device_id": str(device_id),
            "name": device.description or "Seneye",
            "model": device.model,
            "type_code": device.type_code,
            "entities": entities,
            # Unused-tank evidence for the builder's
            # classification/marking (see _is_unused_tank).
            **evidence[device_id],
        }
        for key in device.readings:
            # Known and generic readings alike: a reading
            # Seneye reports under an unknown key gets its
            # plain sensor and its dashboard graph/tile.
            # Reef has no Light, Home/Pond have no PAR: a
            # stale/foreign reading key never reaches the
            # dashboard, even if a payload carried it.
            if not _supported_key(
                {**device_dict, "entities": {key: "x"}}, key
            ):
                continue
            entity_id = _entity_id(
                hass, "sensor", entity_unique_id(entry_identity(entry), device_id, key)
            )
            if entity_id is None:
                if _needed(key):
                    return None
                continue
            entities[key] = entity_id
        # User-limit line entities, when graph ranges are on.
        # Same retry rule as readings: a line entity not
        # registered yet means wait, not a dashboard with the
        # lines missing. Ranges off: never referenced, even if
        # old line entities still sit in the registry.
        preset = validate_graph_ranges(
            entry.options.get(CONF_GRAPH_RANGES)
        )
        range_values: dict[str, float] = {}
        if preset != "off":
            temperature_unit = validate_temperature_unit(
                entry.options.get(CONF_TEMPERATURE_UNIT)
            )
            nh4_unit = validate_nh4_unit(
                entry.options.get(CONF_NH4_UNIT)
            )
            for reading_key, line_keys in RANGE_LINES.items():
                if reading_key not in device.readings:
                    continue
                if not _supported_key(
                    {**device_dict, "entities": {reading_key: "x"}},
                    reading_key,
                ):
                    # Stray foreign reading (PAR on a
                    # Home/Pond, Light lines on a Reef): its
                    # limit entities are never created for
                    # this model, so waiting for them would
                    # freeze the dashboard sync forever.
                    continue
                # Line entities are referenced by the graph
                # overlay (shown reading, overlay on), the
                # banner and the gauges. Referenced but not
                # registered yet: wait and retry. Unreferenced
                # lines never block the dashboard and are left
                # untouched in the registry.
                for line_key in line_keys:
                    referenced = (
                        (
                            settings.shows(reading_key)
                            and (
                                settings.overlays_lines(
                                    reading_key
                                )
                                or settings.gauges
                                or settings.banner
                            )
                        )
                        or (
                            settings.banner
                            and reading_key in RANGE_ALERT_KEYS
                            and line_key not in RANGE_WARNING_KEYS
                        )
                    )
                    # Current values (preset + tweaks) in display
                    # units, for static gauge segments. Gauges
                    # only draw them when confirmed (below).
                    range_values[line_key] = to_display(
                        line_key,
                        range_value(
                            coordinator, device_id, line_key, preset
                        ),
                        temperature_unit,
                        nh4_unit,
                    )
                    if not referenced:
                        continue
                    entity_id = _entity_id(
                        hass,
                        "sensor",
                        entity_unique_id(entry_identity(entry), device_id, line_key),
                    )
                    if entity_id is None:
                        return None
                    entities[line_key] = entity_id
        # Spectrum entities are created up front when the
        # option is on, so they are always referenced here
        # when registered — data or no data. Referencing
        # them only after a website fetch landed meant a
        # tank whose board could not be matched by identity
        # (or whose fetch had not run yet) got a dashboard
        # with no spectrum card at all and no reason. Now
        # the card shows "No spectrum data yet" with the
        # reason from the sensors' attributes. Never block
        # the whole dashboard waiting for spectrum entities
        # before any data exists (website failure must not
        # cost the dashboard); once data HAS landed, a
        # missing entity means registration is still
        # settling, so retry instead of saving a dashboard
        # without the spectrum cards. The sync signature
        # carries resolved entity_ids, so late registration
        # resyncs either way.
        status_fn = getattr(coordinator, "spectrum_status", None)
        if callable(status_fn):
            device_dict["spectrum_status"] = status_fn(device_id)
        if validate_spectrum(
            entry.options.get(CONF_SPECTRUM)
        ) == "on":
            spectrum = getattr(coordinator, "spectrum", None) or {}
            reading = spectrum.get(device_id)
            if reading is not None:
                # Title the dashboard spectrum by the widget
                # that supplied it (PAR vs Lux).
                device_dict["spectrum_source"] = getattr(
                    reading, "source", None
                )
            expect_spectrum = (
                settings.shows("spectrum")
                and reading is not None
                and any(
                    getattr(reading, channel, None) is not None
                    for channel in ("red", "green", "blue")
                )
                and (
                    "lux" in device.readings
                    or (
                        "par" in device.readings
                        and _model_key(device_dict)
                        not in ("home", "pond")
                    )
                )
                and not (
                    _model_key(device_dict) in ("home", "pond")
                    and getattr(reading, "source", None) != "lux"
                )
            )
            for key in SPECTRUM_KEYS:
                entity_id = _entity_id(
                    hass,
                    "sensor",
                    entity_unique_id(entry_identity(entry), device_id, key),
                )
                if entity_id is None and expect_spectrum:
                    return None
                if entity_id is not None:
                    entities[key] = entity_id
            entity_id = _entity_id(
                hass,
                "image",
                entity_unique_id(entry_identity(entry), device_id, "spectrum_curve"),
            )
            if entity_id is None and expect_spectrum:
                return None
            if entity_id is not None:
                entities["spectrum_curve"] = entity_id
            # Lux spectrum: only expected (and only shown) when
            # a distinct LUX widget reading landed on a tank
            # whose model is not known yet (the only case the
            # distinct Lux entities are created). A Reef's
            # duplicate Lux set is deliberately not created
            # and stale registry entries are removed at setup,
            # and a Home/Pond's Lux spectrum is the primary
            # set: expecting distinct Lux entities on either
            # froze the dashboard sync forever waiting for
            # entities that will never register.
            lux_reading = (
                getattr(reading, "lux_reading", None)
                if reading is not None
                else None
            )
            expect_lux = (
                expect_spectrum
                and lux_reading is not None
                and _model_key(device_dict) is None
            )
            if expect_lux:
                lux_channel = {
                    "lux_light_red": "red",
                    "lux_light_green": "green",
                    "lux_light_blue": "blue",
                }
                for key in [
                    k
                    for k in LUX_SPECTRUM_KEYS
                    if getattr(lux_reading, lux_channel[k], None)
                    is not None
                ]:
                    entity_id = _entity_id(
                        hass,
                        "sensor",
                        entity_unique_id(entry_identity(entry), device_id, key),
                    )
                    if entity_id is None:
                        return None
                    entities[key] = entity_id
                entity_id = _entity_id(
                    hass,
                    "image",
                    entity_unique_id(entry_identity(entry), device_id, "lux_spectrum_curve"),
                )
                if entity_id is None:
                    return None
                entities["lux_spectrum_curve"] = entity_id
        for key in STATUS_KEYS:
            entity_id = _entity_id(
                hass, "sensor", entity_unique_id(entry_identity(entry), device_id, key)
            )
            if entity_id is not None:
                entities[key] = entity_id
        for key in PROBLEM_KEYS:
            entity_id = _entity_id(
                hass,
                "binary_sensor",
                entity_unique_id(entry_identity(entry), device_id, key),
            )
            if entity_id is not None:
                entities[key] = entity_id
        # Card buttons (only created when the tank reports the
        # state / always for activate); missing = no button.
        for domain, key in (
            ("switch", "maintenance_switch"),
            ("text", "activate_slide"),
        ):
            entity_id = _entity_id(
                hass, domain, entity_unique_id(entry_identity(entry), device_id, key)
            )
            if entity_id is not None:
                entities[key] = entity_id
        devices.append(
            {
                **device_dict,
                "entities": entities,
                "range_values": range_values,
                # Judgement gate for banner/gauges/history
                # line colours: only a preset the user
                # confirmed in Safety ranges may judge.
                "range_confirmed": graph_ranges_confirmed(
                    entry.options
                ),
                "slide_days_left": device.slide_days_left(),
            }
        )
    return devices


_CONFIG_NOT_FOUND = object()


def _is_config_not_found(exc: BaseException) -> bool:
    """True for HA Lovelace's ConfigNotFound, however it is exposed.

    The class lives in Lovelace internals and has moved between HA
    versions, so it is feature-detected (dynamic import of the known
    homes, then class-name match) instead of hard-imported. Only
    ever applied to exceptions from a dashboard config load, where
    the name is unambiguous.
    """
    import importlib

    for module_name in (
        "homeassistant.components.lovelace.dashboard",
        "homeassistant.components.lovelace",
    ):
        try:
            module = importlib.import_module(module_name)
        except Exception:
            continue
        cls = getattr(module, "ConfigNotFound", None)
        if isinstance(cls, type) and isinstance(exc, cls):
            return True
    return type(exc).__name__ == "ConfigNotFound"


async def _async_load_existing(existing):
    """Load a dashboard config, or _CONFIG_NOT_FOUND if none saved.

    HA's Lovelace config objects require the ``force`` argument
    (HA itself calls ``async_load(False)``). A dashboard that
    exists with no saved config yet raises ConfigNotFound.
    Empty proves nothing about who created it — it may be our
    interrupted first save or a dashboard the user made at
    this url_path — so callers must prove creation ownership
    (see _async_ownership_proven) before repairing/deleting.
    """
    try:
        return await existing.async_load(False)
    except Exception as exc:
        if _is_config_not_found(exc):
            return _CONFIG_NOT_FOUND
        raise


def _edited_issue_id(entry) -> str:
    return f"dashboard_edited_{entry.entry_id}"


def _surface_edited_dashboard(hass, entry, url_path) -> None:
    """Surface a frozen edited dashboard in Repairs, not just logs.

    Dashboard options stop applying once the generated
    dashboard is edited (it is never overwritten). That was
    a warning log only, so options looked broken. A repair
    issue says so in the UI and how to get the generated
    dashboard back; it clears on the next successful sync.
    Guarded: no issue registry, no crash.
    """
    try:
        from homeassistant.helpers import issue_registry as ir

        ir.async_create_issue(
            hass,
            DOMAIN,
            _edited_issue_id(entry),
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="dashboard_edited",
            translation_placeholders={"url_path": url_path},
        )
    except Exception:
        _LOGGER.debug(
            "Could not create dashboard-edited repair issue",
            exc_info=True,
        )


def _clear_edited_dashboard_issue(hass, entry) -> None:
    try:
        from homeassistant.helpers import issue_registry as ir

        ir.async_delete_issue(
            hass, DOMAIN, _edited_issue_id(entry)
        )
    except Exception:
        _LOGGER.debug(
            "Could not clear dashboard-edited repair issue",
            exc_info=True,
        )


# Creation-ownership records: {url_path: {entry_id, item_id}}.
# Written when this integration creates a dashboard (and
# opportunistically when a marker-proven managed config is
# seen, migrating older installs), before the config save, so
# an interrupted first save still proves the empty dashboard
# is ours. The item id matters: if the user deletes our
# dashboard and makes their own empty one at the same
# url_path, the new item id differs and proof fails.
_OWNERSHIP_STORAGE_KEY = f"{DOMAIN}.dashboard_ownership"
_OWNERSHIP_STORE_DATA_KEY = f"{DOMAIN}_dashboard_ownership_store"
_OWNERSHIP_LOCK_DATA_KEY = f"{DOMAIN}_dashboard_ownership_lock"


def _ownership_store(hass):
    store = hass.data.get(_OWNERSHIP_STORE_DATA_KEY)
    if store is None:
        from homeassistant.helpers.storage import Store

        store = Store(hass, 1, _OWNERSHIP_STORAGE_KEY)
        hass.data[_OWNERSHIP_STORE_DATA_KEY] = store
    return store


def _ownership_lock(hass) -> asyncio.Lock:
    lock = hass.data.get(_OWNERSHIP_LOCK_DATA_KEY)
    if lock is None:
        lock = asyncio.Lock()
        hass.data[_OWNERSHIP_LOCK_DATA_KEY] = lock
    return lock


async def _async_load_ownership(hass) -> dict:
    """Validated ownership records, {} on any problem."""
    try:
        stored = await _ownership_store(hass).async_load()
    except Exception:
        _LOGGER.debug(
            "Could not load Seneye dashboard ownership",
            exc_info=True,
        )
        return {}
    records = (
        stored.get("dashboards")
        if isinstance(stored, dict)
        else None
    )
    if not isinstance(records, dict):
        return {}
    cleaned = {}
    for url_path, record in records.items():
        if not isinstance(url_path, str) or not isinstance(
            record, dict
        ):
            continue
        entry_id = record.get("entry_id")
        item_id = record.get("item_id")
        if isinstance(entry_id, str) and entry_id and (
            isinstance(item_id, (str, int))
            and not isinstance(item_id, bool)
            and str(item_id)
        ):
            cleaned[url_path] = {
                "entry_id": entry_id,
                "item_id": str(item_id),
            }
    return cleaned


async def _async_record_ownership(
    hass, entry, url_path, item_id
) -> None:
    """Record that this entry created this Lovelace item.

    Best-effort: a storage failure only means a later empty
    dashboard cannot be proven ours and is left alone (the
    safe failure), never that sensors break.
    """
    if item_id is None or not str(item_id):
        return
    record = {
        "entry_id": str(entry.entry_id),
        "item_id": str(item_id),
    }
    try:
        async with _ownership_lock(hass):
            records = await _async_load_ownership(hass)
            if records.get(url_path) == record:
                return
            records[url_path] = record
            await _ownership_store(hass).async_save(
                {"dashboards": records}
            )
    except Exception:
        _LOGGER.warning(
            "Could not record Seneye dashboard ownership; "
            "an empty dashboard at /%s will be left alone "
            "rather than assumed ours",
            url_path,
        )


async def _async_clear_ownership(hass, entry, url_path) -> None:
    """Drop this entry's ownership record, best-effort."""
    try:
        async with _ownership_lock(hass):
            records = await _async_load_ownership(hass)
            record = records.get(url_path)
            if record is None or record.get("entry_id") != str(
                entry.entry_id
            ):
                return
            del records[url_path]
            await _ownership_store(hass).async_save(
                {"dashboards": records}
            )
    except Exception:
        _LOGGER.debug(
            "Could not clear Seneye dashboard ownership",
            exc_info=True,
        )


async def _async_ownership_proven(
    hass, entry, url_path, item_id
) -> bool:
    """True only if storage proves this entry created this item."""
    if item_id is None or not str(item_id):
        return False
    record = (await _async_load_ownership(hass)).get(url_path)
    return bool(
        record
        and record.get("entry_id") == str(entry.entry_id)
        and record.get("item_id") == str(item_id)
    )


async def _async_collection(hass):
    """Loaded DashboardsCollection, or None."""
    collection = _dashboards_collection(hass)
    if collection is None:
        return None
    if not getattr(collection, "loaded", True):
        await collection.async_load()
    return collection


def _collection_item(collection, url_path) -> dict | None:
    if collection is None:
        return None
    for item in collection.async_items():
        if isinstance(item, dict) and (
            item.get("url_path") == url_path
        ):
            return item
    return None


def _surface_unproven_dashboard(hass, entry, url_path, surface):
    _LOGGER.warning(
        "A dashboard already exists at /%s and cannot be "
        "proven to be the generated Seneye one for this "
        "entry; leaving it alone. Dashboard options will "
        "not apply to it. Delete its views or the whole dashboard to get the generated "
        "dashboard back.",
        url_path,
    )
    if surface:
        _surface_edited_dashboard(hass, entry, url_path)


async def _async_delete_managed(
    hass, entry, dashboards, url_path, surface: bool = True
) -> bool:
    existing = dashboards.get(url_path)
    if existing is None:
        # No dashboard object, but a collection item may
        # still sit at this url_path. Only a proven-ours
        # item is deleted; an unproven one is the user's.
        collection = await _async_collection(hass)
        if collection is None:
            # Cannot tell whether an item still sits at
            # this path; retry rather than clearing the
            # ownership record that proves it is ours.
            return False
        item = _collection_item(collection, url_path)
        if item is None:
            await _async_clear_ownership(hass, entry, url_path)
            _clear_edited_dashboard_issue(hass, entry)
            return True
        if not await _async_ownership_proven(
            hass, entry, url_path, item.get("id")
        ):
            _surface_unproven_dashboard(
                hass, entry, url_path, surface
            )
            return True
        await collection.async_delete_item(item["id"])
        await _async_clear_ownership(hass, entry, url_path)
        _clear_edited_dashboard_issue(hass, entry)
        return True
    config = await _async_load_existing(existing)
    if config is _CONFIG_NOT_FOUND:
        # Empty dashboard: no marker to prove ownership.
        # Delete only with a creation-ownership record for
        # this exact item; otherwise it may be the user's
        # own empty dashboard at a colliding url_path.
        collection = await _async_collection(hass)
        item = _collection_item(collection, url_path)
        if item is None or not await _async_ownership_proven(
            hass, entry, url_path, item.get("id")
        ):
            _surface_unproven_dashboard(
                hass, entry, url_path, surface
            )
            return True
        await collection.async_delete_item(item["id"])
        await _async_clear_ownership(hass, entry, url_path)
        _clear_edited_dashboard_issue(hass, entry)
        return True
    if not _config_has_content(config) and (
        _marker_entry_matches(config, entry.entry_id)
        or await _async_ownership_proven(
            hass,
            entry,
            url_path,
            (
                _collection_item(
                    await _async_collection(hass), url_path
                )
                or {}
            ).get("id"),
        )
    ):
        # Proven ours and emptied (views deleted): form
        # "none" / entry removal deletes it instead of
        # leaving an empty shell behind as "edited".
        collection = await _async_collection(hass)
        if collection is None:
            return False
        item = _collection_item(collection, url_path)
        if item is not None:
            await collection.async_delete_item(item["id"])
            await _async_clear_ownership(hass, entry, url_path)
        _clear_edited_dashboard_issue(hass, entry)
        return True
    if not _is_managed(config, entry.entry_id):
        _LOGGER.warning(
            "Seneye dashboard at /%s is not ours or was edited; "
            "leaving it alone. Dashboard options will not "
            "apply to it until it is deleted.",
            url_path,
        )
        if surface:
            _surface_edited_dashboard(hass, entry, url_path)
        return True
    collection = await _async_collection(hass)
    if collection is None:
        _LOGGER.warning(
            "Cannot remove Seneye dashboard: Lovelace dashboard "
            "collection not available"
        )
        return False
    item = _collection_item(collection, url_path)
    if item is not None:
        await collection.async_delete_item(item["id"])
        await _async_clear_ownership(hass, entry, url_path)
    _clear_edited_dashboard_issue(hass, entry)
    return True


async def async_sync_dashboard(hass, entry, coordinator) -> bool:
    """Create/update/remove our dashboard. Never raises.

    Returns True when the dashboard is in the wanted state (or
    safely left alone), False when a retry might succeed (entities
    or Lovelace not ready yet, transient failure).
    """
    try:
        form = effective_dashboard_form(entry.options)
        url_path = dashboard_url_path(entry.entry_id)
        dashboards = _lovelace_dashboards(hass)
        if dashboards is None:
            _LOGGER.debug("Lovelace not available; no Seneye dashboard")
            return False
        if form == "none":
            return await _async_delete_managed(
                hass, entry, dashboards, url_path
            )
        settings = DashboardSettings.from_options(entry.options)
        devices = _devices_with_entities(
            hass, entry, coordinator, settings
        )
        if devices is None:
            _LOGGER.debug("Seneye entities not registered yet; retrying")
            return False
        if not devices:
            return False
        config = build_dashboard_config(
            form, entry.entry_id, devices, settings
        )
        existing = dashboards.get(url_path)
        if existing is not None:
            current = await _async_load_existing(existing)
            if current is _CONFIG_NOT_FOUND:
                # Empty dashboard: repair only when a
                # creation-ownership record proves this
                # exact item is ours (interrupted first
                # save). An unproven empty dashboard may be
                # the user's own at a colliding url_path
                # (only the entry id's first 8 chars): never
                # overwrite it, surface the conflict.
                collection = await _async_collection(hass)
                item = _collection_item(collection, url_path)
                if item is None or not (
                    await _async_ownership_proven(
                        hass, entry, url_path, item.get("id")
                    )
                ):
                    _surface_unproven_dashboard(
                        hass, entry, url_path, True
                    )
                    return True
                await existing.async_save(config)
                _LOGGER.debug(
                    "Repaired empty Seneye dashboard /%s (%s)",
                    url_path,
                    form,
                )
                _clear_edited_dashboard_issue(hass, entry)
                return True
            if not _config_has_content(current):
                # Every view/card deleted. The hash no longer
                # matches, so this used to read as "edited" and
                # freeze forever with a repair issue -- deleting
                # the views to rebuild never rebuilt. An empty
                # config proven ours (marker naming this entry,
                # or the creation-ownership record for this exact
                # item, in case HA dropped the marker on save)
                # is rebuilt from the stored options, feed/
                # heater/custom picks included. Unproven empty
                # configs fall through to the edited/unproven
                # handling below and are left alone. Wanting no
                # dashboard at all is the explicit form "none"
                # pick, handled before this point.
                proven = _marker_entry_matches(
                    current, entry.entry_id
                )
                if not proven:
                    collection = await _async_collection(hass)
                    item = _collection_item(collection, url_path)
                    proven = bool(
                        item is not None
                        and await _async_ownership_proven(
                            hass, entry, url_path, item.get("id")
                        )
                    )
                if proven:
                    await existing.async_save(config)
                    _LOGGER.debug(
                        "Rebuilt Seneye dashboard /%s (%s) "
                        "after its views were deleted",
                        url_path,
                        form,
                    )
                    _clear_edited_dashboard_issue(hass, entry)
                    return True
            if not _is_managed(current, entry.entry_id):
                _LOGGER.warning(
                    "A dashboard already exists at /%s and is not the "
                    "generated Seneye one (or it was edited); leaving "
                    "it alone. Dashboard options will not apply "
                    "to it. Delete its views or the whole dashboard to get the generated "
                    "dashboard back.",
                    url_path,
                )
                _surface_edited_dashboard(hass, entry, url_path)
                return True
            # Marker-proven ours: record creation ownership
            # opportunistically (older installs predate the
            # record) so a later empty state can be proven.
            # Best-effort: never block the update on it.
            try:
                collection = await _async_collection(hass)
                item = _collection_item(collection, url_path)
                if item is not None:
                    await _async_record_ownership(
                        hass, entry, url_path, item.get("id")
                    )
            except Exception:
                _LOGGER.debug(
                    "Could not record Seneye dashboard "
                    "ownership for /%s",
                    url_path,
                    exc_info=True,
                )
            if current == config:
                _clear_edited_dashboard_issue(hass, entry)
                return True
            await existing.async_save(config)
            _LOGGER.debug("Updated Seneye dashboard /%s (%s)", url_path, form)
            _clear_edited_dashboard_issue(hass, entry)
            return True
        collection = await _async_collection(hass)
        if collection is None:
            _LOGGER.warning(
                "Cannot create Seneye dashboard: Lovelace dashboard "
                "collection not available on this Home Assistant"
            )
            return False
        item = _collection_item(collection, url_path)
        if item is not None:
            # A dashboard item exists at our url_path but no
            # dashboard object is visible. Ours (created,
            # not visible yet): retry. Unproven: conflict,
            # never create over / take over the user's.
            if await _async_ownership_proven(
                hass, entry, url_path, item.get("id")
            ):
                _LOGGER.warning(
                    "Seneye dashboard created but not visible "
                    "yet; retrying"
                )
                return False
            _surface_unproven_dashboard(
                hass, entry, url_path, True
            )
            return True
        created_item = await collection.async_create_item(
            {
                "url_path": url_path,
                "title": DASHBOARD_TITLE,
                "icon": DASHBOARD_ICON,
                "show_in_sidebar": True,
                "require_admin": False,
            }
        )
        # Record ownership before saving the config, so an
        # interrupted save leaves a provably-ours empty
        # dashboard instead of an unproven one.
        item_id = (
            created_item.get("id")
            if isinstance(created_item, dict)
            else None
        )
        if item_id is None:
            item = _collection_item(collection, url_path)
            item_id = item.get("id") if item else None
        await _async_record_ownership(
            hass, entry, url_path, item_id
        )
        created = dashboards.get(url_path)
        if created is None:
            _LOGGER.warning(
                "Seneye dashboard created but not visible yet; retrying"
            )
            return False
        await created.async_save(config)
        _LOGGER.debug("Created Seneye dashboard /%s (%s)", url_path, form)
        _clear_edited_dashboard_issue(hass, entry)
        return True
    except Exception:  # dashboard must never break sensor setup
        _LOGGER.warning(
            "Seneye dashboard sync failed; sensors are unaffected",
            exc_info=True,
        )
        return False


async def async_remove_dashboard(hass, entry) -> None:
    """Entry deleted: remove our dashboard if still untouched."""
    try:
        dashboards = _lovelace_dashboards(hass)
        if dashboards is None:
            return
        # Entry gone: an edited dashboard is the user's to
        # keep, and the frozen-options repair no longer
        # applies, so do not surface it here.
        await _async_delete_managed(
            hass,
            entry,
            dashboards,
            dashboard_url_path(entry.entry_id),
            surface=False,
        )
        _clear_edited_dashboard_issue(hass, entry)
    except Exception:
        _LOGGER.warning(
            "Removing Seneye dashboard failed", exc_info=True
        )


def _device_signature(coordinator, hass=None, entry=None) -> tuple:
    """Everything the generated dashboard config depends on.

    Tank names/models, reading keys (generic included),
    spectrum source + primary/Lux channels present, range
    tweaks, slide axis bucket, and -- when hass/entry are
    given -- the resolved entity_id for every entity the
    dashboard can reference. Entity renames and late
    registration therefore change the signature and resync,
    instead of leaving a dashboard pointing at old or
    missing entity IDs until some unrelated change.
    """
    data = getattr(coordinator, "data", None) or {}
    spectrum = getattr(coordinator, "spectrum", None) or {}
    # Range tweaks ride along: gauge segments are static card
    # config, so changing a range number must rebuild the
    # dashboard for the colours to follow. (The banner and the
    # graph lines compare against the line entities live and
    # need no rebuild; a rebuild with no gauge change saves
    # nothing, the config hash already matches.)
    range_values = getattr(coordinator, "range_values", None) or {}

    def channels(reading):
        if reading is None:
            return ()
        return tuple(
            channel
            for channel in ("red", "green", "blue")
            if getattr(reading, channel, None) is not None
        )

    entity_ids: tuple = ()
    if hass is not None and entry is not None:
        resolved = []
        key_domains = (
            [(key, "sensor") for key in STATUS_KEYS]
            + [(key, "binary_sensor") for key in PROBLEM_KEYS]
            + [(key, "sensor") for key in SPECTRUM_KEYS]
            + [(key, "sensor") for key in LUX_SPECTRUM_KEYS]
            + [
                (line, "sensor")
                for lines in RANGE_LINES.values()
                for line in lines
            ]
            + [
                ("spectrum_curve", "image"),
                ("lux_spectrum_curve", "image"),
                ("maintenance_switch", "switch"),
                ("activate_slide", "text"),
            ]
        )
        for device_id, device in data.items():
            keys = [(key, "sensor") for key in device.readings]
            for key, domain in keys + key_domains:
                try:
                    entity_id = _entity_id(
                        hass,
                        domain,
                        entity_unique_id(entry_identity(entry), device_id, key),
                    )
                except Exception:
                    entity_id = None
                resolved.append(
                    (str(device_id), key, entity_id or "")
                )
        entity_ids = tuple(sorted(resolved))
    return (
        tuple(
            sorted(
                (
                    str(device_id),
                    str(getattr(device, "description", "") or ""),
                    str(getattr(device, "model", "") or ""),
                    str(getattr(device, "type_code", "") or ""),
                    tuple(sorted(device.readings)),
                )
                for device_id, device in data.items()
            )
        ),
        tuple(
            sorted(
                (
                    str(device_id),
                    str(getattr(reading, "source", "")),
                    channels(reading),
                    channels(
                        getattr(reading, "lux_reading", None)
                    ),
                )
                for device_id, reading in spectrum.items()
            )
        ),
        # Spectrum reason text: a fetch failing, a board
        # becoming unmatched, or data landing must rebuild
        # the dashboard note, not leave a stale reason.
        tuple(
            sorted(
                (
                    str(device_id),
                    str(
                        coordinator.spectrum_status(device_id)
                        if callable(
                            getattr(
                                coordinator,
                                "spectrum_status",
                                None,
                            )
                        )
                        else ""
                    ),
                )
                for device_id in data
            )
        ),
        tuple(
            sorted(
                (str(device_id), str(line_key), float(value))
                for (device_id, line_key), value in range_values.items()
                if isinstance(value, (int, float))
                and not isinstance(value, bool)
            )
        ),
        # Slide countdown axis widens past the assumed 30-day
        # life when Seneye reports more days; that static axis
        # must rebuild when the bucket changes.
        tuple(
            sorted(
                (
                    str(device_id),
                    max(30, device.slide_days_left() or 0),
                )
                for device_id, device in data.items()
                if hasattr(device, "slide_days_left")
            )
        ),
        # Unused classification only (not raw values, so
        # ordinary reading changes never rebuild): a tank
        # gaining a slide/real readings appears, and one
        # becoming clearly unused hides, by itself.
        tuple(
            sorted(
                (
                    str(device_id),
                    _is_unused_tank(
                        _unused_evidence(
                            device, spectrum.get(device_id)
                        )
                    ),
                )
                for device_id, device in data.items()
            )
        ),
        entity_ids,
    )


def async_schedule_dashboard_sync(hass, entry, coordinator) -> None:
    """Sync now, retry while HA/entities settle, resync on change.

    Resync triggers: coordinator updates whose signature
    changed (new tank, renamed tank, spectrum/Lux appearing,
    range tweak) and entity-registry updates that change a
    resolved entity_id (rename or late registration -- the
    signature check filters out other integrations' events).
    Guarded throughout: on any shape this HA does not have,
    it logs and returns instead of touching sensor setup.
    """
    try:
        # Listener/task registration is loop-only; hop over
        # when reached from another thread.
        if loop_defer_needed(hass):
            call_in_loop_threadsafe(
                hass, async_schedule_dashboard_sync,
                hass, entry, coordinator,
            )
            return
        # Lovelace may load after this entry: do not give up
        # here. The sync itself reports not-ready and the
        # retry loop below keeps trying (capped) until it
        # lands or the entry unloads.
        existing = getattr(
            coordinator, "_dashboard_sync_state", None
        )
        if isinstance(existing, dict) and callable(
            existing.get("start")
        ):
            # Already scheduled for this entry: dashboard-only
            # option saves must not stack duplicate listeners.
            existing["start"]()
            return
        state = {
            "signature": _device_signature(coordinator, hass, entry),
            "task": None,
            "pending": False,
            "scheduled": False,
            "cancelled": False,
            "missing_attempted": False,
        }
        coordinator._dashboard_sync_state = state

        async def _run() -> None:
            # Retry while Lovelace/entities settle, backing
            # off to a 5-minute cap instead of giving up:
            # a slow HA start must not cost the dashboard
            # until some unrelated change. A change that
            # lands while a sync is in flight sets pending,
            # and the loop resyncs with the latest state
            # instead of dropping it. Cancelled on unload.
            delay_index = 0
            while True:
                state["pending"] = False
                if await async_sync_dashboard(
                    hass, entry, coordinator
                ):
                    if not state["pending"]:
                        return
                    delay_index = 0
                    continue
                delays = (10, 30, 60, 120, 300)
                delay = delays[
                    min(delay_index, len(delays) - 1)
                ]
                delay_index += 1
                await asyncio.sleep(delay)

        def _start() -> None:
            state["pending"] = True
            state["cancelled"] = False
            task = state["task"]
            if state["scheduled"] or (
                task is not None and not task.done()
            ):
                return
            state["scheduled"] = True

            def _created(new_task) -> None:
                state["scheduled"] = False
                state["task"] = new_task
                if state["cancelled"] and not new_task.done():
                    new_task.cancel()

            try:
                schedule_background_task(
                    hass, _run, on_created=_created,
                    entry=entry, name="seneye dashboard sync",
                )
            except Exception:
                state["scheduled"] = False
                raise

        state["start"] = _start

        def _check_signature() -> None:
            if loop_defer_needed(hass):
                call_in_loop_threadsafe(hass, _check_signature)
                return
            signature = _device_signature(coordinator, hass, entry)
            if signature != state["signature"]:
                state["signature"] = signature
                _start()
                return
            # Whole dashboard deleted: the device signature
            # does not change, so without this nothing rebuilt
            # it until a reload/restart/option save. Next poll
            # rebuilds it (form "none" is the explicit opt-out
            # and is respected). One attempt per disappearance:
            # an unproven dashboard sitting at our address must
            # not warn on every poll.
            if effective_dashboard_form(entry.options) == "none":
                return
            dashboards = _lovelace_dashboards(hass)
            if dashboards is None:
                return
            if dashboard_url_path(entry.entry_id) in dashboards:
                state["missing_attempted"] = False
            elif not state["missing_attempted"]:
                state["missing_attempted"] = True
                _start()

        entry.async_on_unload(
            coordinator.async_add_listener(_check_signature)
        )
        bus = getattr(hass, "bus", None)
        listen = getattr(bus, "async_listen", None)
        if listen is not None:
            def _on_registry_update(_event=None) -> None:
                _check_signature()

            unsubscribe = listen(
                "entity_registry_updated", _on_registry_update
            )
            if callable(unsubscribe):
                entry.async_on_unload(unsubscribe)

            def _on_lovelace_updated(event=None) -> None:
                # Views deleted/edited in the UI save the
                # config and fire this for our url_path:
                # resync now instead of waiting for a poll.
                # Our own save fires it too; that sync finds
                # the config already matching and saves
                # nothing, so there is no loop. An edited
                # dashboard with content is still left alone
                # by the sync itself.
                data = getattr(event, "data", None)
                if isinstance(data, dict) and data.get(
                    "url_path"
                ) == dashboard_url_path(entry.entry_id):
                    _start()

            unsubscribe = listen(
                "lovelace_updated", _on_lovelace_updated
            )
            if callable(unsubscribe):
                entry.async_on_unload(unsubscribe)

        def _cancel() -> None:
            state["cancelled"] = True
            task = state["task"]
            if task is not None and not task.done():
                task.cancel()

        entry.async_on_unload(_cancel)
        _start()
    except Exception:
        _LOGGER.warning(
            "Scheduling Seneye dashboard sync failed; sensors are "
            "unaffected",
            exc_info=True,
        )
