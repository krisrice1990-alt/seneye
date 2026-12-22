"""Constants for the Seneye integration."""

DOMAIN = "seneye"

# Keep in step with manifest.json "version".
VERSION = "0.3.6"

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
