"""Constants for the Seneye integration."""

DOMAIN = "seneye"

# Keep in step with manifest.json "version".
VERSION = "0.4.3"

CONF_EMAIL = "email"
CONF_PASSWORD = "password"  # noqa: S105 - config key name, not a secret

# Readings only change every 30 minutes on the device, and Seneye's
# API is rate-limited (exact limit undocumented; ~20 requests/hour is
# the community-reported figure). One device-list call every 5 minutes
# is 12/hour for all tanks together, safely under that.
DEFAULT_POLL_INTERVAL_MINUTES = 5
MIN_POLL_INTERVAL_MINUTES = 3
MAX_POLL_INTERVAL_MINUTES = 30

REQUEST_TIMEOUT = 15  # seconds; cloud API, one GET per poll


def validate_poll_interval(value: object) -> int:
    """Return a safe poll interval from stored options.

    The options UI enforces the range, but stored data can be edited
    or corrupted. Booleans/non-numbers fall back to the default;
    numbers are clamped so a bad value can neither crash setup nor
    hammer the rate-limited API.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return DEFAULT_POLL_INTERVAL_MINUTES
    try:
        minutes = int(value)
    except (OverflowError, ValueError):
        return DEFAULT_POLL_INTERVAL_MINUTES
    return max(
        MIN_POLL_INTERVAL_MINUTES,
        min(MAX_POLL_INTERVAL_MINUTES, minutes),
    )

# NH3/O2 concentration unit. seneye.me shows ppm; mg/L is the
# same number in water (1 mg/L = 1 ppm), so this only changes the
# label, never the value. User picks in options.
CONF_CONCENTRATION_UNIT = "concentration_unit"
CONCENTRATION_UNITS = ("ppm", "mg/L")
DEFAULT_CONCENTRATION_UNIT = "ppm"


def validate_concentration_unit(value: object) -> str:
    """Return a safe concentration unit from stored options."""
    return value if value in CONCENTRATION_UNITS else DEFAULT_CONCENTRATION_UNIT

# NH4 unit. Seneye sends NH4 in ppb, so ppb (the default) shows the
# raw number; ppm divides by 1000 so NH4 reads 1:1 with NH3.
# User picks in options.
CONF_NH4_UNIT = "nh4_unit"
NH4_UNITS = ("ppb", "ppm")
DEFAULT_NH4_UNIT = "ppb"


def validate_nh4_unit(value: object) -> str:
    """Return a safe NH4 unit from stored options."""
    return value if value in NH4_UNITS else DEFAULT_NH4_UNIT

# NH4 rounding: decimal places shown in ppb. The value itself is
# rounded (state and avg/max attributes), not just the display
# hint, so cards reading the state see the same number. In ppm
# mode three more places are added (ppm = ppb / 1000), so the
# default 2 gives 14.49 ppb / 0.01449 ppm, as before.
CONF_NH4_DECIMALS = "nh4_decimals"
NH4_DECIMAL_CHOICES = (0, 1, 2, 3)
DEFAULT_NH4_DECIMALS = 2
NH4_DECIMAL_LABELS = {
    0: "0 (52 ppb)",
    1: "1 (52.1 ppb)",
    2: "2 (52.12 ppb)",
    3: "3 (52.123 ppb)",
}


def validate_nh4_decimals(value: object) -> int:
    """Return a safe NH4 decimal-place pick from stored options."""
    if isinstance(value, bool):
        return DEFAULT_NH4_DECIMALS
    if isinstance(value, str) and value.isdigit():
        value = int(value)
    return value if value in NH4_DECIMAL_CHOICES else DEFAULT_NH4_DECIMALS

# Temperature unit. Seneye reports Celsius; Fahrenheit converts the
# value. User picks in options.
CONF_TEMPERATURE_UNIT = "temperature_unit"
TEMPERATURE_UNITS = ("°C", "°F")
DEFAULT_TEMPERATURE_UNIT = "°C"


def validate_temperature_unit(value: object) -> str:
    """Return a safe temperature unit from stored options."""
    return value if value in TEMPERATURE_UNITS else DEFAULT_TEMPERATURE_UNIT

# Dashboard form. The integration builds the dashboard itself and
# puts it in the sidebar; the user just picks the layout here.
# "none" removes the generated dashboard (only while untouched).
CONF_DASHBOARD_FORM = "dashboard_form"
DASHBOARD_FORMS = ("seneye", "compact", "grouped", "none")
DEFAULT_DASHBOARD_FORM = "seneye"
DASHBOARD_FORM_LABELS = {
    "seneye": "Seneye style (stacked 24h graphs)",
    "compact": "Compact (tiles, phone friendly)",
    "grouped": "Grouped (water and light views)",
    "none": "None (no dashboard)",
}


def validate_dashboard_form(value: object) -> str:
    """Return a safe dashboard form from stored options."""
    return value if value in DASHBOARD_FORMS else DEFAULT_DASHBOARD_FORM

# Graph ranges: safe-zone lines drawn across the dashboard graphs.
# Home Assistant's history-graph card has no threshold or shaded
# band option, so each line is a constant sensor overlaid on the
# reading's graph (same unit, so they share one axis). Only water
# readings get lines: NH4 safety depends on pH/temperature (NH3
# already covers it) and PAR/LUX/Kelvin have no honest default.
# Values are canonical: Celsius, pH, ppm. The number entities on
# the device page let the user tweak each line; picking a
# different preset resets the tweaks to that preset.
CONF_GRAPH_RANGES = "graph_ranges"
GRAPH_RANGE_PRESETS = ("reef", "freshwater", "off")
DEFAULT_GRAPH_RANGES = "reef"
GRAPH_RANGE_LABELS = {
    "reef": "Reef",
    "freshwater": "Freshwater",
    "off": "Off (no range lines)",
}

# Reading key -> range line keys for that reading, in draw order.
RANGE_LINES = {
    "temperature": ("temperature_safe_min", "temperature_safe_max"),
    "ph": ("ph_safe_min", "ph_safe_max"),
    "nh3": ("nh3_safe_max",),
    "o2": ("o2_safe_min",),
}
RANGE_LINE_KEYS = tuple(
    line for lines in RANGE_LINES.values() for line in lines
)
# Range line key -> the reading it belongs to.
RANGE_LINE_READING = {
    line: reading for reading, lines in RANGE_LINES.items() for line in lines
}

# Preset line values, canonical units (Celsius / pH / ppm).
# NH3 max 0.02 ppm is Seneye's own documented "safe" band edge.
RANGE_PRESET_VALUES = {
    "reef": {
        "temperature_safe_min": 24.0,
        "temperature_safe_max": 27.0,
        "ph_safe_min": 7.8,
        "ph_safe_max": 8.5,
        "nh3_safe_max": 0.02,
        "o2_safe_min": 6.5,
    },
    "freshwater": {
        "temperature_safe_min": 23.0,
        "temperature_safe_max": 26.0,
        "ph_safe_min": 6.5,
        "ph_safe_max": 7.5,
        "nh3_safe_max": 0.02,
        "o2_safe_min": 6.0,
    },
}

# Sane bounds + step for the tweakable number entities, canonical
# units. Temperature bounds/step are converted when the user
# picked Fahrenheit.
RANGE_LINE_BOUNDS = {
    "temperature_safe_min": (0.0, 40.0, 0.1),
    "temperature_safe_max": (0.0, 40.0, 0.1),
    "ph_safe_min": (0.0, 14.0, 0.1),
    "ph_safe_max": (0.0, 14.0, 0.1),
    "nh3_safe_max": (0.0, 1.0, 0.001),
    "o2_safe_min": (0.0, 20.0, 0.1),
}

# Min/max line pairs that must stay ordered (min below max).
RANGE_LINE_PAIRS = (
    ("temperature_safe_min", "temperature_safe_max"),
    ("ph_safe_min", "ph_safe_max"),
)


def validate_graph_ranges(value: object) -> str:
    """Return a safe graph-ranges pick from stored options."""
    return value if value in GRAPH_RANGE_PRESETS else DEFAULT_GRAPH_RANGES


def validate_range_value(line_key: str, value: object) -> float | None:
    """Return a clamped canonical line value, or None if unusable.

    Stored/restored data can be edited or corrupted; a bad value
    must fall back to the preset, never crash setup or draw a
    nonsense line.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if number != number or number in (float("inf"), float("-inf")):
        return None
    low, high, _step = RANGE_LINE_BOUNDS[line_key]
    return max(low, min(high, number))


# Light spectrum (red/green/blue %) from the seneye.me website.
# The official API sends no colour data; the website dashboard
# does, behind the normal website login. That route is unofficial
# and may break if Seneye changes the site, so it can be turned
# off; core readings never depend on it. Default on, but only
# tanks reporting PAR/LUX ever fetch it.
CONF_SPECTRUM = "spectrum"
SPECTRUM_CHOICES = ("on", "off")
DEFAULT_SPECTRUM = "on"
SPECTRUM_LABELS = {
    "on": "On (seneye.me website data)",
    "off": "Off",
}


def validate_spectrum(value: object) -> str:
    """Return a safe spectrum pick from stored options."""
    return value if value in SPECTRUM_CHOICES else DEFAULT_SPECTRUM

# Dashboard settings (v0.4.0). Every default reproduces the
# v0.3.9 dashboard exactly; changing one rebuilds the generated
# dashboard (edited dashboards are still never touched).
#
# Graph hours: history-graph window for reading + spectrum RGB
# graphs. The Grouped 7-day statistics graphs are not affected.
CONF_DASHBOARD_GRAPH_HOURS = "dashboard_graph_hours"
DASHBOARD_GRAPH_HOUR_CHOICES = (12, 24, 48, 72)
DEFAULT_DASHBOARD_GRAPH_HOURS = 24
DASHBOARD_GRAPH_HOUR_LABELS = {
    12: "12 hours",
    24: "24 hours",
    48: "48 hours",
    72: "72 hours",
}


def validate_dashboard_graph_hours(value: object) -> int:
    """Return a safe graph-hours pick from stored options."""
    if isinstance(value, bool):
        return DEFAULT_DASHBOARD_GRAPH_HOURS
    if isinstance(value, str) and value.isdigit():
        value = int(value)
    return (
        value
        if value in DASHBOARD_GRAPH_HOUR_CHOICES
        else DEFAULT_DASHBOARD_GRAPH_HOURS
    )


# Show/hide cards: which cards the dashboard carries. Hiding a
# reading hides only its card; the sensor still exists and
# records history. Hiding spectrum hides its cards only; the
# Light spectrum option above still controls the website fetch.
CONF_DASHBOARD_CARDS = "dashboard_cards"
DASHBOARD_CARD_KEYS = (
    "status",
    "spectrum",
    "temperature",
    "ph",
    "nh3",
    "nh4",
    "o2",
    "light",
    "lux",
    "par",
    "kelvin",
)
DEFAULT_DASHBOARD_CARDS = DASHBOARD_CARD_KEYS
DASHBOARD_CARD_LABELS = {
    "status": "Status",
    "spectrum": "Light spectrum",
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


def validate_dashboard_cards(value: object) -> tuple[str, ...]:
    """Return the shown-card keys, canonical order, from options.

    Missing/corrupt stored data shows everything (the default).
    An explicitly empty list is honoured: hide every card.
    Unknown keys are dropped.
    """
    if not isinstance(value, (list, tuple, set)):
        return DEFAULT_DASHBOARD_CARDS
    picked = {item for item in value if isinstance(item, str)}
    return tuple(key for key in DASHBOARD_CARD_KEYS if key in picked)


# Card order: what comes first on the dashboard.
CONF_DASHBOARD_CARD_ORDER = "dashboard_card_order"
DASHBOARD_CARD_ORDERS = ("status", "water", "light")
DEFAULT_DASHBOARD_CARD_ORDER = "status"
DASHBOARD_CARD_ORDER_LABELS = {
    "status": "Status first",
    "water": "Water first",
    "light": "Light first",
}


def validate_dashboard_card_order(value: object) -> str:
    """Return a safe card-order pick from stored options."""
    return (
        value
        if value in DASHBOARD_CARD_ORDERS
        else DEFAULT_DASHBOARD_CARD_ORDER
    )


# Header reading: current value tile over each graph (on), or a
# plain graph title (off). Compact tiles always show values;
# that is the point of the Compact form.
CONF_DASHBOARD_HEADER = "dashboard_header"
DASHBOARD_HEADER_CHOICES = ("on", "off")
DEFAULT_DASHBOARD_HEADER = "on"
DASHBOARD_HEADER_LABELS = {
    "on": "On (current reading over each graph)",
    "off": "Off (plain graph titles)",
}


def validate_dashboard_header(value: object) -> str:
    """Return a safe header pick from stored options."""
    return (
        value
        if value in DASHBOARD_HEADER_CHOICES
        else DEFAULT_DASHBOARD_HEADER
    )


# Range-line overlay: which graphs draw the safe-zone lines.
# Dashboard overlay only: the range line sensors and the
# tweakable number entities are never deleted by this pick
# (Graph ranges Off above is what removes those). Only water
# readings have range lines today, so "all" and "water" draw
# the same lines until a light line exists.
CONF_DASHBOARD_RANGE_LINES = "dashboard_range_lines"
DASHBOARD_RANGE_LINE_CHOICES = ("all", "water", "none")
DEFAULT_DASHBOARD_RANGE_LINES = "all"
DASHBOARD_RANGE_LINE_LABELS = {
    "all": "All graphs",
    "water": "Water graphs only",
    "none": "None (hide lines, keep settings)",
}


def validate_dashboard_range_lines(value: object) -> str:
    """Return a safe range-line overlay pick from stored options."""
    return (
        value
        if value in DASHBOARD_RANGE_LINE_CHOICES
        else DEFAULT_DASHBOARD_RANGE_LINES
    )


# Dashboard extra cards (v0.4.0): on/off toggles so users make
# the dashboard the way they want. The out-of-range banner
# defaults ON: it is a conditional card, invisible while every
# reading is inside its safe range, so the clean default
# dashboard only changes when something is actually wrong.
# Every other extra defaults OFF, so the default dashboard is
# otherwise exactly the v0.3.9 one.
CONF_DASHBOARD_ALERT_BANNER = "dashboard_alert_banner"
CONF_DASHBOARD_GAUGES = "dashboard_gauges"
CONF_DASHBOARD_SLIDE_COUNTDOWN = "dashboard_slide_countdown"
CONF_DASHBOARD_LONG_TERM_STATS = "dashboard_long_term_stats"
CONF_DASHBOARD_TANK_COMPARE = "dashboard_tank_compare"
CONF_DASHBOARD_BIG_SPECTRUM = "dashboard_big_spectrum"
DASHBOARD_TOGGLE_CHOICES = ("on", "off")
DASHBOARD_TOGGLE_LABELS = {"on": "On", "off": "Off"}
# Toggle key -> default. Banner on (invisible in range), rest off.
DASHBOARD_TOGGLE_DEFAULTS = {
    CONF_DASHBOARD_ALERT_BANNER: "on",
    CONF_DASHBOARD_GAUGES: "off",
    CONF_DASHBOARD_SLIDE_COUNTDOWN: "off",
    CONF_DASHBOARD_LONG_TERM_STATS: "off",
    CONF_DASHBOARD_TANK_COMPARE: "off",
    CONF_DASHBOARD_BIG_SPECTRUM: "off",
}


def validate_dashboard_toggle(key: str, value: object) -> str:
    """Return a safe on/off pick for one dashboard extra card."""
    if value in DASHBOARD_TOGGLE_CHOICES:
        return value
    return DASHBOARD_TOGGLE_DEFAULTS[key]
