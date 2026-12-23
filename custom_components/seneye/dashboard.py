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
hash of what we generated. If the user edits the dashboard, the
hash no longer matches and we never overwrite or delete it again.
Picking "none" deletes the dashboard only while it is still
exactly the one we generated.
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
    CONF_DASHBOARD_ALERT_BANNER,
    CONF_DASHBOARD_BUTTONS,
    CONF_DASHBOARD_CARD_SET,
    CONF_DASHBOARD_BIG_SPECTRUM,
    CONF_DASHBOARD_CARD_ORDER,
    CONF_DASHBOARD_CARDS,
    CONF_DASHBOARD_FORM,
    CONF_DASHBOARD_GRAPH_HOURS,
    CONF_DASHBOARD_GAUGES,
    CONF_DASHBOARD_FEED_ENTITY,
    CONF_DASHBOARD_HEADER,
    CONF_DASHBOARD_LANGUAGE,
    CONF_DASHBOARD_LAYOUT,
    CONF_DASHBOARD_LONG_TERM_STATS,
    CONF_DASHBOARD_PHOTO,
    CONF_DASHBOARD_PRESET,
    CONF_DASHBOARD_READINGS,
    CONF_DASHBOARD_RANGE_LINES,
    CONF_DASHBOARD_SLIDE_COUNTDOWN,
    CONF_DASHBOARD_TANK_COMPARE,
    CONF_DASHBOARD_THEME,
    CONF_DASHBOARD_CARD_LOOK,
    CONF_DASHBOARD_TILE_SIZE,
    CONF_GRAPH_RANGES,
    CONF_SPECTRUM,
    CONF_TEMPERATURE_UNIT,
    DEFAULT_DASHBOARD_ACCENT,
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
    RANGE_LINES,
    graph_ranges_confirmed,
    validate_dashboard_accent,
    validate_dashboard_buttons,
    validate_dashboard_card_look,
    validate_dashboard_card_set,
    validate_dashboard_card_order,
    validate_dashboard_cards,
    validate_dashboard_form,
    validate_dashboard_graph_hours,
    validate_dashboard_feed_entity,
    validate_dashboard_header,
    validate_dashboard_language,
    validate_dashboard_layout,
    validate_dashboard_photo,
    validate_dashboard_preset,
    validate_dashboard_range_lines,
    validate_dashboard_readings,
    validate_dashboard_theme,
    validate_dashboard_tile_size,
    validate_dashboard_toggle,
    validate_graph_ranges,
    validate_spectrum,
    validate_temperature_unit,
)
from .ranges import range_value, to_display

_LOGGER = logging.getLogger(__name__)

DASHBOARD_TITLE = "Seneye"
DASHBOARD_ICON = "mdi:fishbowl-outline"
_MARKER = "seneye_managed"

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
STATUS_KEYS = ("status", "slide_days_left", "slide_expires", "last_reading")
# Light spectrum from seneye.me: bar picture + R/G/B sensors.
SPECTRUM_KEYS = ("light_red", "light_green", "light_blue")
# Distinct LUX-widget spectrum, when the board exposes both.
LUX_SPECTRUM_KEYS = (
    "lux_light_red",
    "lux_light_green",
    "lux_light_blue",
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
# when that tank actually reports them (entity present).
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
        return key != "light"
    if key == "par":
        return False
    if key in ("lux", "kelvin"):
        return key in device.get("entities", {})
    if key.startswith("lux_light_"):
        entities = device.get("entities", {})
        return "lux" in entities or key in entities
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


@dataclass(frozen=True)
class DashboardSettings:
    """Dashboard picks from options; defaults = v0.3.9 dashboard.

    hours: history-graph window (Grouped 7-day statistics
    graphs ignore it). cards: shown card keys (status, spectrum,
    reading keys); hiding hides the card only, never the sensor.
    order: status/water/light first. header: current-reading
    tile over each graph. range_lines: all/water/none overlay;
    overlay only, range entities are untouched.

    Extra cards, each its own on/off pick: banner (default on,
    a conditional card invisible while readings are in range),
    gauges, slide_countdown, long_term_stats, tank_compare and
    big_spectrum (all default off, so the default dashboard is
    the v0.3.9 one plus the invisible banner).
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
    # Card appearance picks (v0.5.0): every card editor option
    # is also an integration setting, so the generated
    # dashboard can be changed without editing the card.
    # Defaults: English, dark, no preset label, medium tiles,
    # full layout, all readings, buttons on, no photo/feed.
    accent: str = DEFAULT_DASHBOARD_ACCENT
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
    # Card set pick: full (default) / set / compact.
    card_set: str = DEFAULT_DASHBOARD_CARD_SET
    card_look: str = DEFAULT_DASHBOARD_CARD_LOOK

    @classmethod
    def from_options(cls, options: dict | None) -> "DashboardSettings":
        options = options or {}
        return cls(
            form=validate_dashboard_form(options.get(CONF_DASHBOARD_FORM)),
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
            accent=validate_dashboard_accent(
                options.get(CONF_DASHBOARD_ACCENT)
            ),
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
            card_set=validate_dashboard_card_set(
                options.get(CONF_DASHBOARD_CARD_SET)
            ),
            card_look=validate_dashboard_card_look(
                options.get(CONF_DASHBOARD_CARD_LOOK)
            ),
        )

    def shows(self, key: str) -> bool:
        return key in self.cards

    def overlays_lines(self, reading_key: str) -> bool:
        if self.range_lines == "none":
            return False
        if self.range_lines == "water":
            return reading_key in WATER_KEYS
        return True


def dashboard_url_path(entry_id: str) -> str:
    """One dashboard per config entry; url_paths need a hyphen."""
    return f"seneye-{str(entry_id)[:8].lower()}"


# User-limit line colours on the graphs: green only for
# confirmed user limits; an unconfirmed suggestion draws grey
# and is named as such, never as a safe zone.
_RANGE_LINE_COLOR = "#43a047"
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
    entities.extend(
        {
            "entity": line_entity_id,
            "name": (
                f"Your limit {line_key.rsplit('_', 1)[1]}"
                if range_confirmed
                else f"Unconfirmed limit "
                f"{line_key.rsplit('_', 1)[1]} (not judging)"
            ),
            "color": (
                _RANGE_LINE_COLOR
                if range_confirmed
                else _RANGE_LINE_UNCONFIRMED_COLOR
            ),
        }
        for line_key, line_entity_id in range_entities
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
        READING_TITLES[key],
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
                "name": READING_TITLES[key],
            },
            graph,
        ],
    }


def _reading_cards(
    device: dict, keys, settings: DashboardSettings
) -> list[dict]:
    entities = device["entities"]
    return [
        _reading_card(device, key, settings)
        for key in keys
        if key in entities and settings.shows(key)
    ]


def _spectrum_title(device: dict) -> str:
    """Primary spectrum title from its source widget.

    "PAR spectrum" only when the PAR widget supplied the
    point, "Lux spectrum" only when the LUX widget did (a
    Home/Pond spectrum is Lux by model). Unknown source is
    the neutral "Light spectrum" — never a guessed PAR.
    """
    source = str(device.get("spectrum_source") or "").lower()
    if source == "par":
        return "PAR spectrum"
    if source == "lux" or _model_key(device) in ("home", "pond"):
        return "Lux spectrum"
    return "Light spectrum"


def _spectrum_cards(
    device: dict,
    settings: DashboardSettings,
    include_history: bool = True,
) -> list[dict]:
    """Spectrum bar picture + R/G/B history, when present.

    ``include_history=False`` returns just the bar picture
    cards (the card dashboard form already adds the R/G/B
    history graphs itself, so it must not get them twice).

    The bars are an image entity (HA's markdown card strips
    inline SVG), shown with the built-in picture-entity
    card. Seneye sends only R/G/B percentages, so bars at
    those percentages are all that is ever drawn.
    """
    entities = device["entities"]
    # Home/Pond spectrum is Lux only: a PAR-widget point is
    # never shown for them under any title.
    if _model_key(device) in ("home", "pond") and str(
        device.get("spectrum_source") or ""
    ).lower() == "par":
        return []
    title = _spectrum_title(device)
    # A Lux-primary spectrum plus stale distinct-Lux entities
    # would show the same Lux data twice: the primary already
    # is the Lux spectrum, so the duplicate set is dropped.
    if title == "Lux spectrum" and device.get("spectrum_source"):
        entities = {
            key: value
            for key, value in entities.items()
            if not key.startswith("lux_light_")
            and key != "lux_spectrum_curve"
        }
    cards: list[dict] = []
    if settings.big_spectrum and (
        "spectrum_curve" in entities
        or any(key in entities for key in SPECTRUM_KEYS)
    ):
        # Big spectrum: bars with the R/G/B numbers as tiles
        # under it, one stacked card. Only when spectrum
        # entities actually exist; nothing fake before the
        # first website fetch lands.
        stack: list[dict] = []
        if "spectrum_curve" in entities:
            stack.append(
                {
                    "type": "picture-entity",
                    "entity": entities["spectrum_curve"],
                    "name": title,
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
            for key in SPECTRUM_KEYS
            if key in entities
        ]
        if tiles:
            stack.append(
                {"type": "horizontal-stack", "cards": tiles}
            )
        if "lux_spectrum_curve" in entities:
            stack.append(
                {
                    "type": "picture-entity",
                    "entity": entities["lux_spectrum_curve"],
                    "name": "Lux spectrum",
                    "show_state": False,
                    "show_name": True,
                }
            )
            lux_tiles = [
                {
                    "type": "tile",
                    "entity": entities[key],
                    "name": _SPECTRUM_NAMES[key],
                }
                for key in LUX_SPECTRUM_KEYS
                if key in entities
            ]
            if lux_tiles:
                stack.append(
                    {
                        "type": "horizontal-stack",
                        "cards": lux_tiles,
                    }
                )
        cards.append({"type": "vertical-stack", "cards": stack})
    elif "spectrum_curve" in entities:
        cards.append(
            {
                "type": "picture-entity",
                "entity": entities["spectrum_curve"],
                "name": title,
                "show_state": False,
                "show_name": True,
            }
        )
    rgb = [key for key in SPECTRUM_KEYS if key in entities]
    if rgb and include_history:
        cards.append(
            {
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
        )
    # Lux spectrum next to the primary spectrum, same tick.
    # Only when distinct Lux entities exist (both widgets on
    # the board); a LUX-only board already shows its data as
    # the primary spectrum above, never duplicated here.
    if not settings.big_spectrum and "lux_spectrum_curve" in entities:
        cards.append(
            {
                "type": "picture-entity",
                "entity": entities["lux_spectrum_curve"],
                "name": "Lux spectrum",
                "show_state": False,
                "show_name": True,
            }
        )
    lux_rgb = [key for key in LUX_SPECTRUM_KEYS if key in entities]
    if lux_rgb and include_history:
        cards.append(
            {
                "type": "history-graph",
                "title": "Lux spectrum RGB",
                "hours_to_show": settings.hours,
                "refresh_interval": 300,
                "entities": [
                    {
                        "entity": entities[key],
                        "name": _SPECTRUM_NAMES[key],
                        "color": _SPECTRUM_COLORS[key],
                    }
                    for key in lux_rgb
                ],
            }
        )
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
# signature below). Gauge colours are green/red only, from
# the user's own bounds — no invented yellow warn zone. The
# gauge axis padding beyond the bounds is a display scale
# only, disclosed in the README; it judges nothing.

_GAUGE_RED = "#db4437"
_GAUGE_YELLOW = "#f4b400"
_GAUGE_GREEN = "#43a047"
# Water readings with user limits to gauge against. NH4 has
# no gauge: its safety depends on pH/temperature (NH3 covers
# it) and its scale changes with the ppb/ppm pick.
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
    for key, line_keys in RANGE_LINES.items():
        if key not in entities:
            continue
        for line_key in line_keys:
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
                "**" + READING_TITLES[key] + " " + word + ":** {{ v }} "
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
        high = max(float(values[line_keys[0]]), 0.0)
        axis_min = 0
        # Limit max tweaked to 0 must not make min == max == 0.
        axis_max = round(max(high * 2, 0.01), 4)
        segments = [
            {"from": 0, "color": _GAUGE_GREEN},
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
        "name": f"{READING_TITLES[key]} (your limits)",
        "min": axis_min,
        "max": axis_max,
        "needle": True,
        "segments": segments,
    }


def _gauge_cards(device: dict, settings: DashboardSettings) -> list[dict]:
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
    """
    if not settings.slide_countdown:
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
            "title": f"{READING_TITLES[key]} (30 days)",
            "entities": [
                {"entity": entities[key], "name": READING_TITLES[key]}
            ],
            "days_to_show": 30,
            "period": "day",
            "chart_type": "line",
            "stat_types": ["mean", "min", "max"],
        }
        for key in keys
        if key in entities and settings.shows(key)
    ]


def _compare_view(devices: list[dict], settings: DashboardSettings):
    """All tanks on shared temperature + pH graphs.

    Only with more than one tank; a single tank is a no-op.
    Independent of the cards-shown pick: turning compare on
    is the pick.
    """
    if not settings.tank_compare or len(devices) < 2:
        return None
    cards = []
    for key in ("temperature", "ph"):
        entities = [
            {"entity": device["entities"][key], "name": device["name"]}
            for device in devices
            if key in device["entities"]
        ]
        if len(entities) >= 2:
            cards.append(
                {
                    "type": "history-graph",
                    "title": f"{READING_TITLES[key]} compare",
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
        if settings.order == "water":
            cards = water + ([status] if status else []) + spectrum + light
        elif settings.order == "light":
            cards = spectrum + light + ([status] if status else []) + water
        else:
            # Default, exactly the v0.3.9 order: status, spectrum,
            # then every reading in seneye.me order.
            cards = (
                ([status] if status else [])
                + spectrum
                + _reading_cards(device, READING_TITLES, settings)
            )
        # Extras: banner/gauges/countdown on top whatever the
        # order pick (a warning buried under graphs is no
        # warning); 30-day stats under the readings.
        cards = (
            _extra_top_cards(device, settings)
            + cards
            + _long_term_stats_cards(device, READING_TITLES, settings)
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
    # Compact has no spectrum cards (tiles + one graph is the
    # form); the spectrum show/hide pick is ignored here, unless
    # Big spectrum is on, which brings the spectrum into Compact
    # too. Header off drops the tile over the temperature graph;
    # the tile grid itself always shows current values.
    views = []
    for index, device in enumerate(devices):
        entities = device["entities"]

        def tiles(keys):
            return [
                {
                    "type": "tile",
                    "entity": entities[key],
                    "name": READING_TITLES[key],
                }
                for key in keys
                if key in entities and settings.shows(key)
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
        if settings.order == "water":
            cards = []
            if tiles(WATER_KEYS):
                cards.append(grid(device["name"], tiles(WATER_KEYS)))
            cards.extend(temp_graph)
            if tiles(LIGHT_KEYS):
                cards.append(grid("Light", tiles(LIGHT_KEYS)))
            if status:
                cards.append(status)
        elif settings.order == "light":
            cards = []
            if tiles(LIGHT_KEYS):
                cards.append(grid("Light", tiles(LIGHT_KEYS)))
            if tiles(WATER_KEYS):
                cards.append(grid(device["name"], tiles(WATER_KEYS)))
            cards.extend(temp_graph)
            if status:
                cards.append(status)
        else:
            # Default, exactly the v0.3.9 compact layout.
            cards = []
            if tiles(READING_TITLES):
                cards.append(grid(device["name"], tiles(READING_TITLES)))
            if status:
                cards.append(status)
            cards.extend(temp_graph)
        spectrum = (
            _spectrum_cards(device, settings)
            if settings.big_spectrum and settings.shows("spectrum")
            else []
        )
        cards = (
            _extra_top_cards(device, settings)
            + cards
            + spectrum
            + _long_term_stats_cards(device, READING_TITLES, settings)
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
        water_readings = _reading_cards(device, WATER_KEYS, settings)
        # Long-term stats replaces the 7-day trends in Grouped
        # (30-day cards under the readings would duplicate them).
        if settings.long_term_stats:
            water_stats = _long_term_stats_cards(
                device, WATER_KEYS, settings
            )
        else:
            water_stats = [
                _statistics_card(READING_TITLES[key], entities[key])
                for key in WATER_KEYS
                if key in entities and settings.shows(key)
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
        water_cards = _extra_top_cards(device, settings) + water_cards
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
                _statistics_card(READING_TITLES[key], entities[key])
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


def _custom_card(
    device: dict,
    settings: DashboardSettings,
    card_type: str = "custom:seneye-card",
    readings: tuple[str, ...] | None = None,
    show_alert: bool | None = None,
    layout: str | None = None,
    extra: dict | None = None,
) -> dict:
    """One shipped card's config with the real entity map filled in.

    Settings respected: unticked readings/status/spectrum are
    left out of the map, and the card is told explicitly
    (readings pick, show_status/show_spectrum false) so a
    hidden section stays hidden instead of rendering a
    not-set-up placeholder, while a shown-but-missing entity
    does placeholder with its real reason. The entity map
    holds only what this card kind renders (compact: no
    button/problem/slide entities; status: no readings or
    ranges), the out-of-range strip follows the banner pick
    on full/readings/compact only (the status card never
    duplicates it), and user-limit lines are only handed
    over when the banner or the graph overlay wants them.
    ``readings`` narrows the tile pick per card (water for
    readings, light for light), ``extra`` carries
    card-specific keys such as the graph card's reading.
    """
    kind = {
        "custom:seneye-card": "full",
        "custom:seneye-readings-card": "readings",
        "custom:seneye-light-card": "light",
        "custom:seneye-status-card": "status",
        "custom:seneye-compact-card": "compact",
        "custom:seneye-graph-card": "graph",
    }.get(card_type, "full")
    entities = device["entities"]
    card_entities: dict[str, str] = {}
    if kind in ("full", "readings", "light", "compact", "graph"):
        for key in WATER_KEYS + LIGHT_KEYS:
            if kind == "light" and key in WATER_KEYS:
                continue
            if (
                key in entities
                and settings.shows(key)
                and _supported_key(device, key)
            ):
                card_entities[key] = entities[key]
    if settings.shows("status") and kind in ("full", "status"):
        for key in STATUS_KEYS + PROBLEM_KEYS:
            if key in entities:
                card_entities[key] = entities[key]
    elif settings.shows("status") and kind == "compact":
        # The strip reads only the status entity for its pill.
        if "status" in entities:
            card_entities["status"] = entities["status"]
    if settings.shows("spectrum") and kind in ("full", "light"):
        for key in SPECTRUM_KEYS + LUX_SPECTRUM_KEYS:
            if key in entities and _supported_key(device, key):
                card_entities[key] = entities[key]
    # Card action buttons render on full/status only.
    if kind in ("full", "status"):
        for key in ("maintenance_switch", "activate_slide"):
            if key in entities:
                card_entities[key] = entities[key]
    if kind in ("full", "readings", "compact", "graph"):
        for reading_key, line_keys in RANGE_LINES.items():
            if not (
                settings.banner or settings.overlays_lines(reading_key)
            ):
                continue
            for line_key in line_keys:
                if line_key in entities:
                    card_entities[line_key] = entities[line_key]
    card = {
        "type": card_type,
        "name": device["name"],
        "language": settings.language,
        "theme": settings.theme,
        "accent": settings.accent,
        "tile_size": settings.tile_size,
        "layout": layout or settings.layout,
        "entities": card_entities,
        # Alert strip only where readings render; status,
        # light and graph never duplicate it.
        "show_alert": (
            (settings.banner if show_alert is None else show_alert)
            if kind in ("full", "readings", "compact")
            else False
        ),
    }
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
    if kind in ("full", "light") and not settings.shows("spectrum"):
        card["show_spectrum"] = False
    # Readings pick + order: omitted only at the true
    # default (every supported reading shown, seneye.me
    # order) so the card keeps its water tiles + light row
    # grouping. Any hidden/unticked reading makes the pick
    # explicit, so hidden tiles stay hidden and only
    # shown-but-missing readings placeholder. An explicitly
    # empty pick is honoured: no tiles.
    if readings is not None:
        card["readings"] = [
            key
            for key in readings
            if settings.shows(key) and _supported_key(device, key)
        ]
    elif kind == "full":
        desired = [
            key
            for key in settings.readings
            if settings.shows(key) and _supported_key(device, key)
        ]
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
            ]
        else:
            strip = [
                key
                for key in ("temperature", "ph", "nh3", "o2")
                if settings.shows(key)
            ]
            if len(strip) != 4:
                card["readings"] = strip
    # The card/editor filter unsupported metrics by model
    # even if the config is later hand-edited.
    model = _model_key(device)
    if model is not None:
        card["model"] = model
    if settings.card_look != DEFAULT_DASHBOARD_CARD_LOOK:
        card["look"] = settings.card_look
    if settings.photo and kind in ("full", "status", "compact"):
        card["photo"] = settings.photo
    if settings.feed_entity and kind in ("full", "status"):
        card["feed_entity"] = settings.feed_entity
    if extra:
        card.update(extra)
    return card


def _card_set_cards(
    device: dict, settings: DashboardSettings
) -> list[dict]:
    """Top cards per tank for the card-set pick.

    full: the one all-in-one card (default). set: readings,
    light, status and graph cards stacked, each only when
    its content is shown. compact: the one-line strip.
    History graphs below are added by the caller either way.
    """
    if settings.card_set == "compact":
        return [
            _custom_card(
                device,
                settings,
                card_type="custom:seneye-compact-card",
                layout="compact",
            )
        ]
    if settings.card_set != "set":
        return [_custom_card(device, settings)]
    entities = device["entities"]
    picked = settings.readings
    cards: list[dict] = []
    water = tuple(key for key in picked if key in WATER_KEYS)
    if any(key in entities and settings.shows(key) for key in water):
        cards.append(
            _custom_card(
                device,
                settings,
                card_type="custom:seneye-readings-card",
                readings=water,
            )
        )
    light = tuple(
        key
        for key in picked
        if key in LIGHT_KEYS and _supported_key(device, key)
    )
    if any(
        key in entities and settings.shows(key)
        for key in light + SPECTRUM_KEYS
    ) and (light or settings.shows("spectrum")):
        cards.append(
            _custom_card(
                device,
                settings,
                card_type="custom:seneye-light-card",
                readings=light,
                show_alert=False,
            )
        )
    if settings.shows("status") or settings.buttons:
        cards.append(
            _custom_card(
                device,
                settings,
                card_type="custom:seneye-status-card",
            )
        )
    graph_reading = next(
        (
            key
            for key in picked
            if key in entities
            and settings.shows(key)
            and _supported_key(device, key)
        ),
        None,
    )
    if graph_reading is not None:
        cards.append(
            _custom_card(
                device,
                settings,
                card_type="custom:seneye-graph-card",
                show_alert=False,
                extra={"reading": graph_reading},
            )
        )
    # Nothing shown at all: fall back to the full card so the
    # tank tab is never just history graphs.
    return cards or [_custom_card(device, settings)]


def _card_views(
    devices: list[dict], settings: DashboardSettings
) -> list[dict]:
    """Modern card form (default): custom cards + history graphs.

    The card-set pick decides the top cards: the full card,
    the separate readings/light/status/graph cards stacked,
    or the compact strip. Built-in history graphs stay below for the shown
    readings (plain titled graphs — the card already shows the
    current values, so no header tile) plus the spectrum RGB
    history. The spectrum bar picture cards sit right after
    the top cards too (tester report 2026-12-22: in-card
    bars alone read as "missing spectrum graphs" — they sit
    below the light tiles, off the first screen). Gauges/
    countdown extras still sit on top when
    picked; the conditional banner card is not duplicated, the
    card has its own alert strip. Card order picks the graph
    order below the card.
    """
    views = []
    for index, device in enumerate(devices):
        entities = device["entities"]

        def graphs(keys):
            return [
                _history_card(
                    READING_TITLES[key],
                    entities[key],
                    settings.hours,
                    _range_entities(device, key)
                    if settings.overlays_lines(key)
                    else (),
                    range_confirmed=bool(
                        device.get("range_confirmed")
                    ),
                )
                for key in keys
                if key in entities and settings.shows(key)
            ]

        spectrum_history = []
        if settings.shows("spectrum") and not (
            _model_key(device) in ("home", "pond")
            and str(device.get("spectrum_source") or "").lower()
            == "par"
        ):
            # Titled by source widget; a Lux-primary spectrum
            # is not duplicated by stale distinct-Lux entities.
            history_sets = [
                (SPECTRUM_KEYS, f"{_spectrum_title(device)} RGB")
            ]
            if not (
                _spectrum_title(device) == "Lux spectrum"
                and device.get("spectrum_source")
            ):
                history_sets.append(
                    (LUX_SPECTRUM_KEYS, "Lux spectrum RGB")
                )
            for keys, title in history_sets:
                rgb = [key for key in keys if key in entities]
                if rgb:
                    spectrum_history.append(
                        {
                            "type": "history-graph",
                            "title": title,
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
                    )
        if settings.order == "water":
            below = graphs(WATER_KEYS) + spectrum_history + graphs(LIGHT_KEYS)
        elif settings.order == "light":
            below = spectrum_history + graphs(LIGHT_KEYS) + graphs(WATER_KEYS)
        else:
            below = (
                graphs(READING_TITLES) + spectrum_history
            )
        extras = _gauge_cards(device, settings)
        countdown = _slide_countdown_card(device, settings)
        if countdown is not None:
            extras.append(countdown)
        # Compact strip stays spectrum-free unless Big
        # spectrum is picked (same rule as the Compact form).
        spectrum_bar_cards = (
            _spectrum_cards(device, settings, include_history=False)
            if settings.shows("spectrum")
            and not (
                settings.card_set == "compact"
                and not settings.big_spectrum
            )
            else []
        )
        cards = (
            extras
            + _card_set_cards(device, settings)
            + spectrum_bar_cards
            + below
            + _long_term_stats_cards(device, READING_TITLES, settings)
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


def build_dashboard_config(
    form: str,
    entry_id: str,
    devices: list[dict],
    settings: DashboardSettings | None = None,
) -> dict:
    """Generated Lovelace config for one form and the real devices.

    ``devices`` is [{"name": tank name, "entities": {key: entity_id}}]
    with entity IDs already resolved from the entity registry.
    No settings = the defaults = the v0.3.9 dashboard plus the
    out-of-range banner conditional (invisible in range).
    """
    settings = settings or DashboardSettings()
    # The dashboard form is the master pick for the shipped
    # cards: "card_set" stacks the separate cards, "card" is
    # the full card (the Card look pick can still swap it for
    # the compact strip). Seneye style and the HA built-in
    # compact/grouped forms are untouched by the card pick.
    if form == "card_set":
        settings = replace(settings, card_set="set")
    elif form == "card" and settings.card_set == "set":
        settings = replace(settings, card_set="full")
    devices = _model_devices(devices)
    views = _BUILDERS[form](devices, settings)
    compare = _compare_view(devices, settings)
    if compare is not None:
        views.append(compare)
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
    devices = []
    for device_id, device in data.items():
        entities: dict[str, str] = {}
        # Readings are the point of the dashboard: if a needed
        # reading entity is not registered yet, wait and retry
        # rather than saving a dashboard with holes in it.
        # Needed = shown, or used by an extra card (banner and
        # gauges judge confirmed limits even when their graph is
        # hidden; compare overlays temperature/pH). A hidden,
        # unused reading never blocks the dashboard.
        def _needed(key: str) -> bool:
            if settings.shows(key):
                return True
            if key in RANGE_LINES and (settings.banner or settings.gauges):
                return True
            return settings.tank_compare and key in ("temperature", "ph")

        device_dict = {
            "name": device.description or "Seneye",
            "model": device.model,
            "type_code": device.type_code,
            "entities": entities,
        }
        for key in device.readings:
            if key not in READING_TITLES:
                continue
            # Reef has no Light, Home/Pond have no PAR: a
            # stale/foreign reading key never reaches the
            # dashboard, even if a payload carried it.
            if not _supported_key(
                {**device_dict, "entities": {key: "x"}}, key
            ):
                continue
            entity_id = _entity_id(
                hass, "sensor", f"{entry.unique_id}_{device_id}_{key}"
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
            for reading_key, line_keys in RANGE_LINES.items():
                if reading_key not in device.readings:
                    continue
                # Line entities are referenced by the graph
                # overlay (shown reading, overlay on), the
                # banner and the gauges. Referenced but not
                # registered yet: wait and retry. Unreferenced
                # lines never block the dashboard and are left
                # untouched in the registry.
                referenced = settings.banner or settings.gauges or (
                    settings.shows(reading_key)
                    and settings.overlays_lines(reading_key)
                )
                for line_key in line_keys:
                    # Current values (preset + tweaks) in display
                    # units, for static gauge segments. Gauges
                    # only draw them when confirmed (below).
                    range_values[line_key] = to_display(
                        line_key,
                        range_value(
                            coordinator, device_id, line_key, preset
                        ),
                        temperature_unit,
                    )
                    if not referenced:
                        continue
                    entity_id = _entity_id(
                        hass,
                        "sensor",
                        f"{entry.unique_id}_{device_id}_{line_key}",
                    )
                    if entity_id is None:
                        return None
                    entities[line_key] = entity_id
        # Spectrum entities appear once the website fetch lands.
        # Before any spectrum data exists, never block the
        # dashboard waiting for them (website failure must not
        # cost the whole dashboard). But once data HAS landed
        # for this tank, the sensor/image platforms create the
        # entities on that same coordinator update — if they
        # are not registered yet, retry (same rule as readings)
        # instead of saving a dashboard without the spectrum
        # cards and never resyncing.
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
                (settings.shows("spectrum") or settings.big_spectrum)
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
            # Partial channels: only the channels Seneye
            # reported get sensors, so only those are waited
            # for; a missing channel never blocks the rest.
            channel_keys = {
                "red": "light_red",
                "green": "light_green",
                "blue": "light_blue",
            }
            expected_keys = [
                key
                for key in SPECTRUM_KEYS
                if reading is None
                or getattr(
                    reading,
                    next(
                        channel
                        for channel, k in channel_keys.items()
                        if k == key
                    ),
                    None,
                )
                is not None
            ]
            for key in expected_keys:
                entity_id = _entity_id(
                    hass,
                    "sensor",
                    f"{entry.unique_id}_{device_id}_{key}",
                )
                if entity_id is None and expect_spectrum:
                    return None
                if entity_id is not None:
                    entities[key] = entity_id
            entity_id = _entity_id(
                hass,
                "image",
                f"{entry.unique_id}_{device_id}_spectrum_curve",
            )
            if entity_id is None and expect_spectrum:
                return None
            if entity_id is not None:
                entities["spectrum_curve"] = entity_id
            # Lux spectrum: only expected (and only shown) when
            # a distinct LUX widget reading landed; stale Lux
            # entities from an earlier both-widget fetch are
            # not referenced once that data is gone.
            lux_reading = (
                getattr(reading, "lux_reading", None)
                if reading is not None
                else None
            )
            expect_lux = (
                expect_spectrum
                and lux_reading is not None
                and _model_key(device_dict)
                not in ("home", "pond")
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
                        f"{entry.unique_id}_{device_id}_{key}",
                    )
                    if entity_id is None:
                        return None
                    entities[key] = entity_id
                entity_id = _entity_id(
                    hass,
                    "image",
                    f"{entry.unique_id}_{device_id}_lux_spectrum_curve",
                )
                if entity_id is None:
                    return None
                entities["lux_spectrum_curve"] = entity_id
        for key in STATUS_KEYS:
            entity_id = _entity_id(
                hass, "sensor", f"{entry.unique_id}_{device_id}_{key}"
            )
            if entity_id is not None:
                entities[key] = entity_id
        for key in PROBLEM_KEYS:
            entity_id = _entity_id(
                hass,
                "binary_sensor",
                f"{entry.unique_id}_{device_id}_{key}",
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
                hass, domain, f"{entry.unique_id}_{device_id}_{key}"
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
    exists with no saved config yet (create succeeded, save was
    interrupted) raises ConfigNotFound; that empty dashboard is
    ours to repair or delete, not a stuck state.
    """
    try:
        return await existing.async_load(False)
    except Exception as exc:
        if _is_config_not_found(exc):
            return _CONFIG_NOT_FOUND
        raise


async def _async_delete_managed(hass, entry, dashboards, url_path) -> bool:
    existing = dashboards.get(url_path)
    if existing is None:
        return True
    config = await _async_load_existing(existing)
    if config is not _CONFIG_NOT_FOUND and not _is_managed(
        config, entry.entry_id
    ):
        _LOGGER.debug(
            "Seneye dashboard at /%s is not ours or was edited; "
            "leaving it alone",
            url_path,
        )
        return True
    collection = _dashboards_collection(hass)
    if collection is None:
        _LOGGER.warning(
            "Cannot remove Seneye dashboard: Lovelace dashboard "
            "collection not available"
        )
        return False
    if not getattr(collection, "loaded", True):
        await collection.async_load()
    for item in collection.async_items():
        if item.get("url_path") == url_path:
            await collection.async_delete_item(item["id"])
            return True
    return True


async def async_sync_dashboard(hass, entry, coordinator) -> bool:
    """Create/update/remove our dashboard. Never raises.

    Returns True when the dashboard is in the wanted state (or
    safely left alone), False when a retry might succeed (entities
    or Lovelace not ready yet, transient failure).
    """
    try:
        form = validate_dashboard_form(
            entry.options.get(CONF_DASHBOARD_FORM)
        )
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
            if current == config:
                return True
            if current is _CONFIG_NOT_FOUND:
                # Dashboard exists but no config was ever saved
                # (interrupted first save): repair it in place.
                await existing.async_save(config)
                _LOGGER.debug(
                    "Repaired empty Seneye dashboard /%s (%s)",
                    url_path,
                    form,
                )
                return True
            if not _is_managed(current, entry.entry_id):
                _LOGGER.warning(
                    "A dashboard already exists at /%s and is not the "
                    "generated Seneye one (or it was edited); leaving "
                    "it alone. Delete it or pick another form after "
                    "removing it to get the generated dashboard.",
                    url_path,
                )
                return True
            await existing.async_save(config)
            _LOGGER.debug("Updated Seneye dashboard /%s (%s)", url_path, form)
            return True
        collection = _dashboards_collection(hass)
        if collection is None:
            _LOGGER.warning(
                "Cannot create Seneye dashboard: Lovelace dashboard "
                "collection not available on this Home Assistant"
            )
            return False
        if not getattr(collection, "loaded", True):
            await collection.async_load()
        await collection.async_create_item(
            {
                "url_path": url_path,
                "title": DASHBOARD_TITLE,
                "icon": DASHBOARD_ICON,
                "show_in_sidebar": True,
                "require_admin": False,
            }
        )
        created = dashboards.get(url_path)
        if created is None:
            _LOGGER.warning(
                "Seneye dashboard created but not visible yet; retrying"
            )
            return False
        await created.async_save(config)
        _LOGGER.debug("Created Seneye dashboard /%s (%s)", url_path, form)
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
        await _async_delete_managed(
            hass, entry, dashboards, dashboard_url_path(entry.entry_id)
        )
    except Exception:
        _LOGGER.warning(
            "Removing Seneye dashboard failed", exc_info=True
        )


def _device_signature(coordinator) -> tuple:
    data = getattr(coordinator, "data", None) or {}
    spectrum = getattr(coordinator, "spectrum", None) or {}
    # Range tweaks ride along: gauge segments are static card
    # config, so changing a range number must rebuild the
    # dashboard for the colours to follow. (The banner and the
    # graph lines compare against the line entities live and
    # need no rebuild; a rebuild with no gauge change saves
    # nothing, the config hash already matches.)
    range_values = getattr(coordinator, "range_values", None) or {}
    return (
        tuple(
            sorted(
                (str(device_id), tuple(sorted(device.readings)))
                for device_id, device in data.items()
            )
        ),
        tuple(
            sorted(
                (
                    str(device_id),
                    str(getattr(reading, "source", "")),
                    tuple(
                        channel
                        for channel in ("red", "green", "blue")
                        if getattr(reading, channel, None)
                        is not None
                    ),
                    getattr(reading, "lux_reading", None)
                    is not None,
                )
                for device_id, reading in spectrum.items()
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
    )


def async_schedule_dashboard_sync(hass, entry, coordinator) -> None:
    """Sync now, retry while HA/entities settle, resync on new tanks.

    Guarded throughout: on any shape this HA does not have, it logs
    and returns instead of touching sensor setup.
    """
    try:
        if _lovelace_dashboards(hass) is None:
            _LOGGER.debug("Lovelace not loaded; dashboard sync skipped")
            return
        create_task = getattr(hass, "async_create_task", None)
        if create_task is None:
            return
        state = {"signature": _device_signature(coordinator), "task": None}

        async def _run() -> None:
            for delay in (0, 10, 30, 60):
                if delay:
                    await asyncio.sleep(delay)
                if await async_sync_dashboard(hass, entry, coordinator):
                    return

        def _start() -> None:
            task = state["task"]
            if task is None or task.done():
                state["task"] = create_task(_run())

        def _on_coordinator_update() -> None:
            signature = _device_signature(coordinator)
            if signature != state["signature"]:
                state["signature"] = signature
                _start()

        entry.async_on_unload(
            coordinator.async_add_listener(_on_coordinator_update)
        )

        def _cancel() -> None:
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
