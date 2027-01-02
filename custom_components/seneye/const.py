"""Constants for the Seneye integration."""

import asyncio

DOMAIN = "seneye"

# Keep in step with manifest.json "version".
VERSION = "0.5.59"
def in_event_loop(hass: object) -> bool:
    """True when called from HA's event-loop thread."""
    try:
        running = asyncio.get_running_loop()
    except RuntimeError:
        return False
    loop = getattr(hass, "loop", None)
    return loop is None or running is loop


def loop_defer_needed(hass: object) -> bool:
    """True off-loop when a real HA loop exists to hop to.

    With no loop at all (test fakes) there is no HA frame
    warning to avoid, so callers run directly as before.
    """
    return (
        getattr(hass, "loop", None) is not None
        and not in_event_loop(hass)
    )


def call_in_loop_threadsafe(hass: object, func, *args) -> bool:
    """Run func in the event loop; True if it ran/deferred.

    HA frame helpers warn when loop-only APIs (task creation,
    listener registration, reauth) are called from another
    thread. Anything that can be reached off-loop hops over
    with call_soon_threadsafe instead of calling directly.
    """
    if in_event_loop(hass):
        func(*args)
        return True
    loop = getattr(hass, "loop", None)
    if loop is None:
        func(*args)
        return True
    loop.call_soon_threadsafe(func, *args)
    return True


def schedule_background_task(
    hass: object, coro_factory, on_created=None,
    entry: object = None, name: str = "seneye",
):
    """Create a background task on the loop, from any thread.

    ``hass.async_create_task`` must only be called in the
    event-loop thread (HA warns otherwise); off-loop callers
    defer creation with call_soon_threadsafe. The coroutine
    is built by ``coro_factory`` inside the loop, so nothing
    is created (or leaked) in the wrong thread. Returns the
    task when created immediately, else None -- ``on_created``
    receives it either way. Entry background tasks are used
    when available so unload cancels them.
    """
    def _create():
        coro = coro_factory()
        background = getattr(
            entry, "async_create_background_task", None
        )
        if callable(background):
            task = background(hass, coro, name)
        else:
            creator = getattr(hass, "async_create_task", None)
            if callable(creator):
                task = creator(coro)
            else:
                task = asyncio.ensure_future(coro)
        if on_created is not None:
            on_created(task)
        return task

    if in_event_loop(hass):
        return _create()
    loop = getattr(hass, "loop", None)
    if loop is None:
        return _create()
    loop.call_soon_threadsafe(_create)
    return None


def entry_identity(entry: object) -> str:
    """Stable identity prefix for device/entity unique ids.

    Normally entry.unique_id. An entry with unique_id None
    (older/hand-made entries) must not collide with every
    other such entry under a literal "None_" prefix, so it
    falls back to its own entry_id until setup assigns a
    real unique_id.
    """
    unique_id = getattr(entry, "unique_id", None)
    if isinstance(unique_id, str) and unique_id:
        return unique_id
    return f"entry-{getattr(entry, 'entry_id', 'unknown')}"


# Entity/device unique-id encoding (migration plan).
#
# Legacy format "<identity>_<device_id>_<key>" (device:
# "<identity>_<device_id>") is unambiguous only while both
# identity and device_id are in the safe charset below
# (ASCII letters/digits/hyphen — no "_", no ":", nothing
# else): then the first two underscores delimit exactly
# and the key is the remainder, underscores and all, and
# a legacy string can never contain ":", so it can never
# equal or be mistaken for a v2 string. Normal entries
# (uuid/legacy-hash identity, numeric Seneye device id)
# keep their existing ids untouched — no migration, no
# orphaned entities.
#
# Outside that charset (or empty), the legacy join can
# collide: device "1" + key "x_y" and device "1_x" + key
# "y" produce the same string, a prefix cleanup for
# device "1" would match device "1_x", and identity
# "v2:3:a" + device "b:1:c" legacy-joins to exactly the
# v2 encoding of identity "a_b" + device "c".
# Those cases use a length-prefixed v2 format instead:
# "v2:<len(identity)>:<identity>:<len(device_id)>:<device_id>:<key>"
# (device identifier omits ":<key>"). FLAGGED: an existing
# tank already in the ambiguous legacy form gets new
# entity/device ids under v2 — unavoidable, because its old
# ids could already belong to a different tank; the old
# registry entries are left for the user/HA to remove, never
# silently reused. Parsers below accept both formats and
# always return the exact device component, so cleanup
# never matches by loose prefix.
_UNIQUE_ID_V2_PREFIX = "v2:"


_LEGACY_COMPONENT_CHARS = frozenset(
    "abcdefghijklmnopqrstuvwxyz"
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    "0123456789-"
)


def _legacy_component_safe(component: object) -> bool:
    """One identity/device component safe for the legacy join.

    Safe charset only: no underscore (the delimiter), no
    colon (the v2 delimiter/prefix), no dot/slash/space or
    anything else that could make a legacy string parse
    as, or collide with, another encoding.
    """
    return bool(
        isinstance(component, str)
        and component
        and all(
            char in _LEGACY_COMPONENT_CHARS
            for char in component
        )
    )


def _legacy_unique_id_unambiguous(
    identity: str, device_id: str
) -> bool:
    return _legacy_component_safe(
        identity
    ) and _legacy_component_safe(device_id)


def device_identifier(identity: str, device_id: str) -> str:
    """Device-registry identifier for one tank (see plan above)."""
    identity = str(identity)
    device_id = str(device_id)
    if _legacy_unique_id_unambiguous(identity, device_id):
        return f"{identity}_{device_id}"
    return (
        f"{_UNIQUE_ID_V2_PREFIX}{len(identity)}:{identity}"
        f":{len(device_id)}:{device_id}"
    )


def device_owner_entry_ids(device_entry: object) -> set[str]:
    """Config-entry ids owning a device-registry entry.

    HA 2026.12 deprecates ``DeviceEntry.config_entries``
    (reading it logs a warning); the owner is the single
    ``config_entry_id`` now that devices are per-entry.
    Older entries/fakes may only carry the old set in
    their ``__dict__`` -- read that directly, never the
    deprecated property.
    """
    owner = getattr(device_entry, "config_entry_id", None)
    if owner:
        return {str(owner)}
    stored = getattr(device_entry, "__dict__", {}) or {}
    owners = stored.get("config_entries") or set()
    return {str(item) for item in owners if item}


def iter_registry_entries(container: object) -> list:
    """Registry entries without deprecated mapping access.

    HA 2026.12 deprecates using ``device_registry.devices``
    / ``entity_registry.entities`` as a mapping (``.values()``,
    ``.get()``, ``[id]`` lookup) and warns at runtime;
    iterating the container yields the entries directly.
    Older HA / test fakes use a plain dict, where iteration
    yields keys -- resolve those through the dict (no
    warning exists there). On new HA the mapping branch
    is never taken.
    """
    entries = []
    for item in container or []:
        if isinstance(item, str):
            try:
                item = container[item]  # type: ignore[index]
            except Exception:
                continue
        if item is not None:
            entries.append(item)
    return entries


def device_registry_entries(
    dr: object, registry: object,
    config_entry_id: str | None = None,
) -> list:
    """Devices for one config entry, or all when unscoped.

    Scoped lookups use ``async_entries_for_config_entry``
    (the HA 2026.12 replacement); cross-entry scans
    (empty old-identity device cleanup) iterate the
    container, which HA explicitly sanctions.
    """
    scoped = getattr(
        dr, "async_entries_for_config_entry", None
    )
    if config_entry_id and callable(scoped):
        return list(scoped(registry, config_entry_id))
    return iter_registry_entries(
        getattr(registry, "devices", None)
    )


def entity_registry_entries(
    er: object, registry: object,
    config_entry_id: str | None = None,
) -> list:
    """Entity entries for one config entry, or all."""
    scoped = getattr(
        er, "async_entries_for_config_entry", None
    )
    if config_entry_id and callable(scoped):
        return list(scoped(registry, config_entry_id))
    return iter_registry_entries(
        getattr(registry, "entities", None)
    )


def entity_unique_id(
    identity: str, device_id: str, key: str
) -> str:
    """Entity unique id for one tank reading/setting."""
    identity = str(identity)
    device_id = str(device_id)
    if _legacy_unique_id_unambiguous(identity, device_id):
        return f"{identity}_{device_id}_{key}"
    return f"{device_identifier(identity, device_id)}:{key}"


def _parse_v2_components(
    value: str,
) -> tuple[str, str, str | None] | None:
    """(identity, device_id, key-or-None) from a v2 id, or None."""
    if not isinstance(value, str) or not value.startswith(
        _UNIQUE_ID_V2_PREFIX
    ):
        return None
    rest = value[len(_UNIQUE_ID_V2_PREFIX):]
    parts: list[str] = []
    for _ in range(2):
        length_text, sep, rest = rest.partition(":")
        if not sep or not length_text.isdigit():
            return None
        length = int(length_text)
        if len(rest) < length:
            return None
        parts.append(rest[:length])
        rest = rest[length:]
        if rest.startswith(":"):
            rest = rest[1:]
        elif rest:
            return None
    identity, device_id = parts
    # Re-encoding must reproduce the head exactly: a forged
    # or truncated length prefix never parses as another tank.
    head = device_identifier(identity, device_id)
    if value == head:
        return identity, device_id, None
    if value.startswith(head + ":"):
        return identity, device_id, value[len(head) + 1:]
    return None


def parse_device_identifier(
    value: object, identity: str | None = None
) -> tuple[str, str] | None:
    """Exact (identity, device_id) from a device identifier.

    With ``identity`` given, a legacy identifier only parses
    for that exact identity (which must itself be in the
    legacy safe charset, else the legacy split is
    ambiguous and only v2 is accepted).
    """
    if not isinstance(value, str) or not value:
        return None
    parsed = _parse_v2_components(value)
    if parsed is not None:
        if parsed[2] is not None:
            return None
        if identity is not None and parsed[0] != identity:
            return None
        return parsed[0], parsed[1]
    if value.startswith(_UNIQUE_ID_V2_PREFIX):
        # Looks like v2 but is not a canonical v2 encoding:
        # never fall through and guess a legacy split.
        return None
    if not _legacy_component_safe(identity):
        return None
    prefix = f"{identity}_"
    if not value.startswith(prefix):
        return None
    device_id = value[len(prefix):]
    if not _legacy_component_safe(device_id):
        # A legacy device component outside the safe
        # charset is exactly the ambiguous form v2
        # replaces; never guess its split.
        return None
    return identity, device_id


def parse_entity_unique_id(
    value: object, identity: str | None = None
) -> tuple[str, str, str] | None:
    """Exact (identity, device_id, key) from an entity unique id."""
    if not isinstance(value, str) or not value:
        return None
    parsed = _parse_v2_components(value)
    if parsed is not None:
        if not parsed[2]:
            return None
        if identity is not None and parsed[0] != identity:
            return None
        return parsed[0], parsed[1], parsed[2]
    if value.startswith(_UNIQUE_ID_V2_PREFIX):
        return None
    if not _legacy_component_safe(identity):
        return None
    prefix = f"{identity}_"
    if not value.startswith(prefix):
        return None
    device_id, sep, key = value[len(prefix):].partition("_")
    if not sep or not _legacy_component_safe(device_id) or not key:
        return None
    return identity, device_id, key


def parse_entity_unique_id_any(
    value: object,
) -> tuple[str, str, str] | None:
    """(identity, device_id, key) from any Seneye entity unique id.

    Used only for registry repair/migration, where the identity
    in the stored id may be an older one for the same tank.
    Legacy ids parse only when identity and device_id are both
    in the safe charset (no underscore), so the first two
    underscores delimit exactly; anything else is not guessed.
    """
    if not isinstance(value, str) or not value:
        return None
    parsed = _parse_v2_components(value)
    if parsed is not None:
        if not parsed[2]:
            return None
        return parsed[0], parsed[1], parsed[2]
    if value.startswith(_UNIQUE_ID_V2_PREFIX):
        return None
    identity, sep, rest = value.partition("_")
    if not sep or not _legacy_component_safe(identity):
        return None
    device_id, sep, key = rest.partition("_")
    if not sep or not _legacy_component_safe(device_id) or not key:
        return None
    return identity, device_id, key


def parse_device_identifier_any(
    value: object,
) -> tuple[str, str] | None:
    """(identity, device_id) from any Seneye device identifier.

    Registry repair only (empty-device cleanup after an
    entry was removed and re-added under a new identity).
    Legacy ids parse only when both components are in the
    safe charset, so the underscore delimits exactly.
    """
    if not isinstance(value, str) or not value:
        return None
    parsed = _parse_v2_components(value)
    if parsed is not None:
        if parsed[2] is not None:
            return None
        return parsed[0], parsed[1]
    if value.startswith(_UNIQUE_ID_V2_PREFIX):
        return None
    identity, sep, device_id = value.partition("_")
    if not sep or not _legacy_component_safe(identity):
        return None
    if not _legacy_component_safe(device_id):
        return None
    return identity, device_id


CONF_EMAIL = "email"
CONF_PASSWORD = "password"  # noqa: S105 - config key name, not a secret

# No Configure pick since v0.5.20: polling is fixed at
# the 5-minute default below, and a poll interval stored
# by an older version is still honoured silently (never
# made slower) so nobody's setup changes under them.
# Readings only change every 30 minutes on the device, and Seneye's
# API is rate-limited (exact limit undocumented; ~20 requests/hour is
# the community-reported figure). The primary device-list call
# every 5 minutes is 12/hour for all tanks together; supplemental
# merge routes (api.py) add calls only when fields are missing
# and are cooldown-limited so completeness cannot hammer it.
DEFAULT_POLL_INTERVAL_MINUTES = 5
MIN_POLL_INTERVAL_MINUTES = 3
MAX_POLL_INTERVAL_MINUTES = 30

REQUEST_TIMEOUT = 15  # seconds per cloud API request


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

# No Configure pick since v0.5.20 (label-only); a unit
# stored by an older version is still honoured silently.
# NH3/O2 concentration unit. seneye.me shows ppm; mg/L is
# approximately the same number in water (1 mg/L ≈ 1 ppm, an
# approximation that depends on density), so this only changes
# the label, never the value, and the sensor says so.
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

# No Configure pick since v0.5.20 (HA handles display
# precision per entity); decimals stored by an older
# version are still honoured silently.
# NH4 rounding: decimal places in the display hint only. The
# state itself stays exactly as Seneye reported it (raw), so
# history/automations never lose precision to a display pick.
# In ppm
# mode three more places are added (ppm = ppb / 1000), so the
# default 2 gives 14.49 ppb / 0.01449 ppm, as before.
CONF_NH4_DECIMALS = "nh4_decimals"
NH4_DECIMAL_CHOICES = (0, 1, 2, 3)
DEFAULT_NH4_DECIMALS = 2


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

# Dashboard form: the layout used when the user opens a
# dashboard they added themselves with the custom:seneye
# strategy. The integration never creates a dashboard.
# "none" makes the strategy show a plain notice.
CONF_DASHBOARD_FORM = "dashboard_form"
# Every form stays available (Kris): the shipped cards (full
# card or the separate card set), Seneye style, the HA
# built-in compact/grouped layouts, or no dashboard.
# "card" keeps its stored value for existing picks.
DASHBOARD_FORMS = (
    "card", "card_set", "seneye", "compact", "grouped", "none",
)
DEFAULT_DASHBOARD_FORM = "card"
DASHBOARD_FORM_LABELS = {
    "card": "Full card (Seneye card, everything in one)",
    "card_set": "Card set (readings, light, status, graph cards)",
    "seneye": "Seneye style (stacked 24h graphs, like seneye.me)",
    "compact": "HA built-in compact (tiles, phone friendly)",
    "grouped": "HA built-in grouped (water and light views)",
    "none": "None (strategy dashboard shows a notice)",
}


def validate_dashboard_form(value: object) -> str:
    """Return a safe dashboard form from stored options."""
    if isinstance(value, str):
        value = value.strip().lower()
    return value if value in DASHBOARD_FORMS else DEFAULT_DASHBOARD_FORM

# Graph ranges: user-limit lines drawn across the dashboard
# graphs. Home Assistant's history-graph card has no threshold
# or shaded band option, so each line is a constant sensor
# overlaid on the reading's graph (same unit, so they share one
# axis). Water readings and the light readings (PAR/Lux/
# Kelvin) get lines; light lines judge tiles/graphs only,
# never the out-of-limits banner (lights-off at night is
# normal, not an alarm). NH3/NH4 also get a warning line
# below their max. Values are canonical: Celsius, pH, ppm
# (NH4 included, whatever unit its sensor displays), PAR,
# lux and kelvin. The number entities on the device page
# let the user
# tweak each line; picking a different preset resets the
# tweaks to that preset.
#
# A preset is only a suggestion until the user confirms it in
# Configure -> Safety ranges. There is no Reef default judging
# every model: a new entry, an entry from before confirmation
# existed, and corrupt/missing stored data are all
# "unconfirmed". Unconfirmed lines/numbers still exist (so
# nothing vanishes silently) with the suggestion values they
# already showed, labelled unconfirmed in their names and
# attributes, but nothing judges against them: no good/bad
# colours, banner, gauges or blueprint alerts/cutoffs. Saving Reef/Freshwater/Off in Safety ranges
# is the confirmation (CONF_GRAPH_RANGES_CONFIRMED).
CONF_GRAPH_RANGES = "graph_ranges"
CONF_GRAPH_RANGES_CONFIRMED = "graph_ranges_confirmed"
GRAPH_RANGES_UNCONFIRMED = "unconfirmed"
# Confirmable picks offered in Safety ranges, plus the
# unconfirmed state itself so the form can show it honestly
# instead of preselecting Reef.
GRAPH_RANGE_PRESETS = ("reef", "freshwater", "off")
GRAPH_RANGE_CHOICES = (GRAPH_RANGES_UNCONFIRMED, *GRAPH_RANGE_PRESETS)
DEFAULT_GRAPH_RANGES = GRAPH_RANGES_UNCONFIRMED
# Suggestion values shown while unconfirmed when no preset was
# ever stored: the Reef preset numbers earlier versions
# defaulted to, kept only so existing lines do not move or
# vanish, and labelled an unconfirmed suggestion everywhere.
SUGGESTED_GRAPH_RANGE_PRESET = "reef"
GRAPH_RANGE_LABELS = {
    "unconfirmed": (
        "Unconfirmed suggestion (not judging — pick Reef, "
        "Freshwater or Off and save to confirm)"
    ),
    "reef": "Reef (confirm these user limits)",
    "freshwater": "Freshwater (confirm these user limits)",
    "off": "Off (no user-limit lines)",
}

# Reading key -> range line keys for that reading, in draw
# order (warning before max so the amber zone reads first).
RANGE_LINES = {
    "temperature": ("temperature_safe_min", "temperature_safe_max"),
    "ph": ("ph_safe_min", "ph_safe_max"),
    "nh3": ("nh3_warning", "nh3_safe_max"),
    "nh4": ("nh4_warning", "nh4_safe_max"),
    "o2": ("o2_safe_min",),
    "par": ("par_safe_min", "par_safe_max"),
    "lux": ("lux_safe_min", "lux_safe_max"),
    "kelvin": ("kelvin_safe_min", "kelvin_safe_max"),
}
RANGE_LINE_KEYS = tuple(
    line for lines in RANGE_LINES.values() for line in lines
)
# Short display names for the limit line sensors and their
# number settings (reporter: the old "Ammonia (NH3) user
# limit max setting" truncated on the device page). Display
# only; unique ids keep the line keys above.
RANGE_LINE_NAMES = {
    "temperature_safe_min": "Temp min limit",
    "temperature_safe_max": "Temp max limit",
    "ph_safe_min": "pH min limit",
    "ph_safe_max": "pH max limit",
    "nh3_warning": "NH3 warning",
    "nh3_safe_max": "NH3 max limit",
    "nh4_warning": "NH4 warning",
    "nh4_safe_max": "NH4 max limit",
    "o2_safe_min": "O2 min limit",
    "par_safe_min": "PAR min limit",
    "par_safe_max": "PAR max limit",
    "lux_safe_min": "Lux min limit",
    "lux_safe_max": "Lux max limit",
    "kelvin_safe_min": "Kelvin min limit",
    "kelvin_safe_max": "Kelvin max limit",
}
# Readings whose limit breach raises the out-of-limits
# banner/alert strip: the water readings only. PAR/Lux/
# Kelvin get graph lines and tile colours, never the
# banner — below-min light at night is lights-off, not an
# alarm. Warning lines never banner either; they colour
# the tile/graph amber between warning and max.
RANGE_ALERT_KEYS = ("temperature", "ph", "nh3", "nh4", "o2")
RANGE_WARNING_KEYS = ("nh3_warning", "nh4_warning")
# Preset suggestion values, canonical units (Celsius / pH /
# ppm / PAR / lux / kelvin). Only the NH3 max (0.02 ppm,
# Seneye's own documented "safe" band edge) is sourced from
# Seneye; the rest are unsourced suggestions the user must
# confirm or tweak for their own tank, never Seneye limits.
# The Reef NH4/PAR/Lux/Kelvin and warning numbers are a
# reef reporter's own setpoints, offered as the suggestion.
RANGE_PRESET_VALUES = {
    "reef": {
        "temperature_safe_min": 24.0,
        "temperature_safe_max": 27.0,
        "ph_safe_min": 7.8,
        "ph_safe_max": 8.5,
        "nh3_warning": 0.02,
        "nh3_safe_max": 0.02,
        "nh4_warning": 0.1,
        "nh4_safe_max": 0.25,
        "o2_safe_min": 6.5,
        "par_safe_min": 30.0,
        "par_safe_max": 50.0,
        "lux_safe_min": 1200.0,
        "lux_safe_max": 3000.0,
        "kelvin_safe_min": 5000.0,
        "kelvin_safe_max": 7500.0,
    },
    "freshwater": {
        "temperature_safe_min": 23.0,
        "temperature_safe_max": 26.0,
        "ph_safe_min": 6.5,
        "ph_safe_max": 7.5,
        "nh3_warning": 0.01,
        "nh3_safe_max": 0.02,
        "nh4_warning": 0.05,
        "nh4_safe_max": 0.25,
        "o2_safe_min": 6.0,
        "par_safe_min": 20.0,
        "par_safe_max": 60.0,
        "lux_safe_min": 1000.0,
        "lux_safe_max": 4000.0,
        "kelvin_safe_min": 4500.0,
        "kelvin_safe_max": 6500.0,
    },
}

# Sane bounds + step for the tweakable number entities, canonical
# units. Temperature bounds/step are converted when the user
# picked Fahrenheit; NH4 bounds/step are canonical ppm and
# converted when its sensor displays ppb.
RANGE_LINE_BOUNDS = {
    "temperature_safe_min": (0.0, 40.0, 0.1),
    "temperature_safe_max": (0.0, 40.0, 0.1),
    "ph_safe_min": (0.0, 14.0, 0.1),
    "ph_safe_max": (0.0, 14.0, 0.1),
    "nh3_warning": (0.0, 1.0, 0.001),
    "nh3_safe_max": (0.0, 1.0, 0.001),
    "nh4_warning": (0.0, 1.0, 0.001),
    "nh4_safe_max": (0.0, 1.0, 0.001),
    "o2_safe_min": (0.0, 20.0, 0.1),
    "par_safe_min": (0.0, 10000.0, 1.0),
    "par_safe_max": (0.0, 10000.0, 1.0),
    "lux_safe_min": (0.0, 250000.0, 10.0),
    "lux_safe_max": (0.0, 250000.0, 10.0),
    "kelvin_safe_min": (0.0, 30000.0, 100.0),
    "kelvin_safe_max": (0.0, 30000.0, 100.0),
}

# Line pairs that must stay ordered. Min/max pairs are
# strict (min below max); warning/max pairs allow equal —
# the Reef suggestion's NH3 warning sits on the existing
# 0.02 max until the user raises the max, and a warning
# equal to the max is a zero-width amber zone, not an
# inverted one.
RANGE_LINE_PAIRS = (
    ("temperature_safe_min", "temperature_safe_max"),
    ("ph_safe_min", "ph_safe_max"),
    ("nh3_warning", "nh3_safe_max"),
    ("nh4_warning", "nh4_safe_max"),
    ("par_safe_min", "par_safe_max"),
    ("lux_safe_min", "lux_safe_max"),
    ("kelvin_safe_min", "kelvin_safe_max"),
)
RANGE_PAIRS_ALLOW_EQUAL = (
    ("nh3_warning", "nh3_safe_max"),
    ("nh4_warning", "nh4_safe_max"),
)


def validate_graph_ranges(value: object) -> str:
    """Stored preset pick, or "unconfirmed" if none/corrupt.

    Never falls back to Reef as a chosen preset: missing or
    corrupt data means nobody confirmed anything.
    """
    if isinstance(value, str):
        value = value.strip().lower()
    return value if value in GRAPH_RANGE_CHOICES else DEFAULT_GRAPH_RANGES


def graph_range_values_preset(value: object) -> str | None:
    """Preset whose values the lines show, or None when Off.

    Unconfirmed shows the stored preset's values when one was
    stored (existing lines keep their numbers), else the
    labelled Reef suggestion values.
    """
    preset = validate_graph_ranges(value)
    if preset == "off":
        return None
    if preset == GRAPH_RANGES_UNCONFIRMED:
        return SUGGESTED_GRAPH_RANGE_PRESET
    return preset


def graph_ranges_confirmed(options: dict | None) -> bool:
    """True only when the user confirmed a preset in options.

    Entries from before confirmation existed have no flag, so
    their stored preset is treated as unconfirmed until the
    user saves Safety ranges again. Off never judges either
    way, so it is not "confirmed" for judgement purposes.
    """
    options = options or {}
    return (
        validate_graph_ranges(options.get(CONF_GRAPH_RANGES))
        in ("reef", "freshwater")
        and options.get(CONF_GRAPH_RANGES_CONFIRMED) is True
    )


def range_limit_attributes(
    preset: str, confirmed: bool, line_key: str
) -> dict:
    """Honest provenance attributes for a user-limit entity."""
    attributes = {
        "source": (
            "user-set limit (confirmed in Safety ranges; "
            "tweakable on the device page)"
            if confirmed
            else "unconfirmed preset suggestion — not chosen "
            "by the user; confirm in Configure -> Safety "
            "ranges before anything judges against it"
        ),
        "preset": preset,
        "confirmed": confirmed,
        "judgement": (
            "enabled" if confirmed
            else "disabled until confirmed"
        ),
    }
    if line_key == "nh3_safe_max":
        attributes["preset_source"] = (
            "preset 0.02 ppm is Seneye's documented safe "
            "band edge; the value shown is the user's limit "
            "setting"
        )
    else:
        attributes["preset_source"] = (
            "no Seneye source; preset is a suggestion only"
        )
    return attributes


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


def validate_spectrum(value: object) -> str:
    """Return a safe spectrum pick from stored options.

    The options toggle sends a boolean; stored data keeps
    the on/off string older versions wrote.
    """
    if isinstance(value, bool):
        return "on" if value else "off"
    return value if value in SPECTRUM_CHOICES else DEFAULT_SPECTRUM

# Built-in debug logger (v0.5.33): Configure -> Readings
# toggle, default off. While on, recent polls/spectrum
# fetches are captured (redacted, bounded) into the
# diagnostics download. Applied live, never a reload, so
# turning it off does not wipe the capture before download.
CONF_DEBUG_LOGGER = "debug_logger"
DEBUG_LOGGER_CHOICES = ("on", "off")
DEFAULT_DEBUG_LOGGER = "off"


def validate_debug_logger(value: object) -> str:
    """Return a safe debug-logger pick from stored options."""
    if isinstance(value, bool):
        return "on" if value else "off"
    return (
        value
        if value in DEBUG_LOGGER_CHOICES
        else DEFAULT_DEBUG_LOGGER
    )

# Dashboard settings (v0.4.0). Every default reproduces the
# v0.3.9 dashboard exactly; changing one rebuilds the generated
# strategy dashboard views.
#
# No Configure pick since v0.5.20 (the graph card has
# its own 24h/7d picker); hours stored by an older
# version are still honoured silently, new entries get
# the 24-hour default.
# Graph hours: history-graph window for reading + spectrum RGB
# graphs. The Grouped 7-day statistics graphs are not affected.
CONF_DASHBOARD_GRAPH_HOURS = "dashboard_graph_hours"
DASHBOARD_GRAPH_HOUR_CHOICES = (12, 24, 48, 72)
DEFAULT_DASHBOARD_GRAPH_HOURS = 24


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
    "spectrum": "RAW Spectrum",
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


# No Configure pick since v0.5.20; an order stored by
# an older version is still honoured silently, new
# entries get Status first.
# Card order: what comes first on the dashboard.
CONF_DASHBOARD_CARD_ORDER = "dashboard_card_order"
DASHBOARD_CARD_ORDERS = ("status", "water", "light")
DEFAULT_DASHBOARD_CARD_ORDER = "status"


def validate_dashboard_card_order(value: object) -> str:
    """Return a safe card-order pick from stored options."""
    if isinstance(value, str):
        value = value.strip().lower()
    return (
        value
        if value in DASHBOARD_CARD_ORDERS
        else DEFAULT_DASHBOARD_CARD_ORDER
    )


# No Configure pick since v0.5.20; a pick stored by an
# older version is still honoured silently, new entries
# get the header reading on.
# Header reading: current value tile over each graph (on), or a
# plain graph title (off). Compact tiles always show values;
# that is the point of the Compact form.
CONF_DASHBOARD_HEADER = "dashboard_header"
DASHBOARD_HEADER_CHOICES = ("on", "off")
DEFAULT_DASHBOARD_HEADER = "on"


def validate_dashboard_header(value: object) -> str:
    """Return a safe header pick from stored options.

    The options toggle sends a boolean; stored data keeps
    the on/off string older versions wrote.
    """
    if isinstance(value, bool):
        return "on" if value else "off"
    return (
        value
        if value in DASHBOARD_HEADER_CHOICES
        else DEFAULT_DASHBOARD_HEADER
    )


# Range-line overlay: which graphs draw the user-limit lines.
# Dashboard overlay only: the limit line sensors and the
# tweakable number settings are never deleted by this pick
# (Graph ranges Off above is what removes those). There is
# no separate "water"
# pick: it drew exactly the same lines as "all" (a no-op
# choice). A stored "water" from older versions reads as
# "all", which is what it always drew.
CONF_DASHBOARD_RANGE_LINES = "dashboard_range_lines"
DASHBOARD_RANGE_LINE_CHOICES = ("all", "none")
DEFAULT_DASHBOARD_RANGE_LINES = "all"
DASHBOARD_RANGE_LINE_LABELS = {
    "all": "All graphs",
    "none": "None (hide lines, keep settings)",
}


def validate_dashboard_range_lines(value: object) -> str:
    """Return a safe limit-line overlay pick from stored options."""
    if isinstance(value, str):
        value = value.strip().lower()
    if value == "water":  # removed no-op pick; drew as "all"
        return "all"
    return (
        value
        if value in DASHBOARD_RANGE_LINE_CHOICES
        else DEFAULT_DASHBOARD_RANGE_LINES
    )


# Dashboard graph style (v0.5.25): how the shipped-card
# forms (Full card / Card set / Compact strip) present
# graphs under the top card. "panel" (default) is one
# Seneye graph card per shown reading, chip row hidden —
# the reporter's panel moved into the generated
# dashboard. "single" is one graph card with its reading
# chips. "off" is no graphs section. The HA built-in
# forms keep their own graphs and ignore this pick. An
# strategy views regenerate on open, so the new
# default reaches every strategy dashboard.
CONF_DASHBOARD_GRAPH_STYLE = "dashboard_graph_style"
DASHBOARD_GRAPH_STYLES = ("panel", "single", "off")
DEFAULT_DASHBOARD_GRAPH_STYLE = "panel"
DASHBOARD_GRAPH_STYLE_LABELS = {
    "panel": "Panel — one graph per reading (default)",
    "single": "Single graph card with reading buttons",
    "off": "Off — no graphs section",
}


def validate_dashboard_graph_style(value: object) -> str:
    """Return a safe dashboard graph-style pick."""
    if isinstance(value, str):
        value = value.strip().lower()
    return (
        value
        if value in DASHBOARD_GRAPH_STYLES
        else DEFAULT_DASHBOARD_GRAPH_STYLE
    )


# Dashboard extra cards (v0.4.0): on/off toggles so users make
# the dashboard the way they want. The out-of-limits banner
# defaults ON: with confirmed limits it is a conditional
# card, invisible while every reading is inside them; while
# limits are unconfirmed it shows the confirm note instead.
# Gauges, slide countdown and big spectrum duplicate what
# the card already shows (reading tiles, slide life, the
# in-card RAW Spectrum curve), so since v0.5.20 they default
# OFF, like 30-day trends and tank compare. A stored
# explicit pick always wins over these defaults: entries
# that saved the Dashboard section before v0.5.20 keep the
# stored on/off exactly (the form wrote every toggle), and
# only entries with nothing stored get the new defaults.
CONF_DASHBOARD_ALERT_BANNER = "dashboard_alert_banner"
CONF_DASHBOARD_GAUGES = "dashboard_gauges"
CONF_DASHBOARD_SLIDE_COUNTDOWN = "dashboard_slide_countdown"
CONF_DASHBOARD_LONG_TERM_STATS = "dashboard_long_term_stats"
CONF_DASHBOARD_TANK_COMPARE = "dashboard_tank_compare"
CONF_DASHBOARD_BIG_SPECTRUM = "dashboard_big_spectrum"
# In-card RAW Spectrum curve/bars on the generated
# dashboard top/light card: off by default (reporter ask
# v0.5.32) — the graph panel already carries RAW RGB and
# RAW. A stored explicit pick wins; hand-made cards keep
# their own RAW Spectrum tick (show_spectrum).
CONF_DASHBOARD_SPECTRUM_CURVE = "dashboard_spectrum_curve"
DASHBOARD_TOGGLE_CHOICES = ("on", "off")
# Toggle key -> default. Only the warning banner is on;
# every extra presentation is opt-in.
DASHBOARD_TOGGLE_DEFAULTS = {
    CONF_DASHBOARD_ALERT_BANNER: "on",
    CONF_DASHBOARD_GAUGES: "off",
    CONF_DASHBOARD_SLIDE_COUNTDOWN: "off",
    CONF_DASHBOARD_LONG_TERM_STATS: "off",
    CONF_DASHBOARD_TANK_COMPARE: "off",
    CONF_DASHBOARD_BIG_SPECTRUM: "off",
    CONF_DASHBOARD_SPECTRUM_CURVE: "off",
}


def validate_dashboard_toggle(key: str, value: object) -> str:
    """Return a safe on/off pick for one dashboard extra card.

    The options toggle sends a boolean; stored data keeps
    the on/off string older versions wrote.
    """
    if isinstance(value, bool):
        return "on" if value else "off"
    if value in DASHBOARD_TOGGLE_CHOICES:
        return value
    return DASHBOARD_TOGGLE_DEFAULTS[key]


# Card appearance picks (v0.5.0). Kris: the user must be able
# to change everything about the dashboard in the integration
# settings, not only in the card editor. These feed the
# generated custom:seneye-card config; the card editor still
# works for hand-made cards. Defaults are clean: English,
# dark theme, no preset label, medium tiles, full layout, every
# reading shown in seneye.me order, buttons on, no photo, no
# feed shortcut. Spectrum on/off is the existing
# dashboard_cards "spectrum" tick plus the spectrum fetch
# option above.
CONF_DASHBOARD_ACCENT = "dashboard_accent"
CONF_DASHBOARD_ACCENT_MODE = "dashboard_accent_mode"
# Accent has one source of truth: the mode pick. "auto"
# (default) sends no accent to the card, so a chosen preset's
# colour applies (neutral teal with no preset); "custom"
# sends the picked colour, which wins over the preset;
# "theme" sends accent "theme", so the card follows the
# Home Assistant theme accent live. The stored colour is
# kept while theme/auto is picked, so switching back to
# custom restores the colour the user had.
# Before the mode existed the generated card was always
# pinned to the neutral teal, so a preset's colour was dead.
DASHBOARD_ACCENT_MODES = ("auto", "theme", "custom")
DEFAULT_DASHBOARD_ACCENT_MODE = "auto"
DASHBOARD_ACCENT_MODE_LABELS = {
    "auto": "Preset colour (neutral teal with no preset)",
    "theme": "HA theme (primary on selected buttons, HA card border)",
    "custom": "Custom colour below (wins over the preset)",
}
# Neutral teal: the no-preset colour and the colour picker's
# starting point, not a stored pin.
DEFAULT_DASHBOARD_ACCENT = "#26a69a"


def validate_dashboard_accent_mode(
    value: object, accent: object = None
) -> str:
    """Return a safe accent-mode pick from stored options.

    Entries from before the mode existed stored only a
    colour: a non-teal colour was a deliberate custom pick
    and stays custom; the pinned teal (or nothing/corrupt)
    becomes auto, so a preset colour can finally apply.
    """
    if value in DASHBOARD_ACCENT_MODES:
        return value
    stored = validate_dashboard_accent(accent)
    if stored and stored != DEFAULT_DASHBOARD_ACCENT:
        return "custom"
    return DEFAULT_DASHBOARD_ACCENT_MODE


def validate_dashboard_accent(value: object) -> str:
    """Return a safe custom accent colour as #rrggbb, or "".

    The options colour picker sends [r, g, b]; stored options
    keep the hex string the card config wants. A hex string
    (with or without #) is also accepted so hand-edited
    storage works. Empty/corrupt means no custom colour:
    the preset (or neutral teal) applies, never a pinned
    default pretending to be a pick.
    """
    if isinstance(value, (list, tuple)) and len(value) == 3:
        parts = []
        for part in value:
            if isinstance(part, bool) or not isinstance(part, (int, float)):
                return ""
            parts.append(max(0, min(255, int(part))))
        return "#{:02x}{:02x}{:02x}".format(*parts)
    if isinstance(value, str):
        text = value.strip().lower()
        if text.startswith("#"):
            text = text[1:]
        if len(text) == 6 and all(c in "0123456789abcdef" for c in text):
            return f"#{text}"
    return ""


def dashboard_accent_rgb(value: object) -> list[int]:
    """Accent colour as [r, g, b] for the options colour picker."""
    hex_value = validate_dashboard_accent(value) or DEFAULT_DASHBOARD_ACCENT
    return [int(hex_value[i:i + 2], 16) for i in (1, 3, 5)]


# Preset accent colours, mirroring the card's PRESETS.
# Configure has an accent source pick (preset / HA theme /
# custom) plus the colour picker; the picker starts on the
# colour an existing entry is already showing (the stored
# custom colour while theme is picked), so saving changes
# nothing until the user picks something different.
DASHBOARD_PRESET_ACCENTS = {
    "none": DEFAULT_DASHBOARD_ACCENT,
    "reef": DEFAULT_DASHBOARD_ACCENT,
    "freshwater": "#66bb6a",
    "pond": "#42a5f5",
}


def effective_dashboard_accent(
    mode: object, accent: object, preset: object
) -> str:
    """The accent colour an entry currently shows, as hex.

    Custom mode with a real colour shows that colour.
    Theme mode shows the stored custom colour too — not
    what the card renders (that follows the HA theme),
    but the picker's starting point, so the colour is
    still there when the user switches back to custom.
    Anything else (auto, custom with no colour, legacy
    entries) shows the preset colour, neutral teal with
    no preset — exactly what the card renders.
    """
    if validate_dashboard_accent_mode(mode, accent) in (
        "custom", "theme"
    ):
        colour = validate_dashboard_accent(accent)
        if colour:
            return colour
    preset_key = (
        preset.strip().lower() if isinstance(preset, str) else ""
    )
    return DASHBOARD_PRESET_ACCENTS.get(
        preset_key, DEFAULT_DASHBOARD_ACCENT
    )


CONF_DASHBOARD_THEME = "dashboard_theme"
DASHBOARD_THEMES = ("auto", "dark", "light")
DEFAULT_DASHBOARD_THEME = "dark"
DASHBOARD_THEME_LABELS = {
    "auto": "Auto (Home Assistant theme)",
    "dark": "Dark",
    "light": "Light",
}


def validate_dashboard_theme(value: object) -> str:
    """Return a safe card theme pick from stored options."""
    if isinstance(value, str):
        value = value.strip().lower()
    return value if value in DASHBOARD_THEMES else DEFAULT_DASHBOARD_THEME


CONF_DASHBOARD_PRESET = "dashboard_preset"
# Card appearance preset (icon/label/colour only). No Reef
# default: absent/corrupt means no preset label is shown for
# a tank nobody labelled. A stored pick is the user's choice.
DASHBOARD_PRESETS = ("none", "reef", "freshwater", "pond")
DEFAULT_DASHBOARD_PRESET = "none"
DASHBOARD_PRESET_LABELS = {
    "none": "None (no preset label)",
    "reef": "Reef",
    "freshwater": "Freshwater",
    "pond": "Pond",
}


def validate_dashboard_preset(value: object) -> str:
    """Return a safe card preset pick from stored options."""
    if isinstance(value, str):
        value = value.strip().lower()
    return value if value in DASHBOARD_PRESETS else DEFAULT_DASHBOARD_PRESET


# Card label language. English is the default (Kris, explicit);
# Auto follows the Home Assistant language only when picked.
CONF_DASHBOARD_LANGUAGE = "dashboard_language"
DASHBOARD_LANGUAGES = (
    "en", "auto", "es", "fr", "de", "it", "pt", "nl", "pl", "ja", "zh",
)
DEFAULT_DASHBOARD_LANGUAGE = "en"
DASHBOARD_LANGUAGE_LABELS = {
    "en": "English (default)",
    "auto": "Auto (Home Assistant language)",
    "es": "Español",
    "fr": "Français",
    "de": "Deutsch",
    "it": "Italiano",
    "pt": "Português",
    "nl": "Nederlands",
    "pl": "Polski",
    "ja": "日本語",
    "zh": "中文",
}


_LANGUAGE_NAMES = {
    "english": "en", "spanish": "es", "español": "es",
    "french": "fr", "français": "fr", "german": "de",
    "deutsch": "de", "italian": "it", "italiano": "it",
    "portuguese": "pt", "português": "pt", "dutch": "nl",
    "nederlands": "nl", "polish": "pl", "polski": "pl",
    "japanese": "ja", "chinese": "zh",
}


def validate_dashboard_language(value: object) -> str:
    """Return a safe card language pick from stored options.

    Capitalised ("EN"), regional ("en-GB") and named
    ("English") picks from hand-edited storage/YAML are
    honoured instead of silently falling back to English.
    """
    if isinstance(value, str):
        text = value.strip().lower()
        text = _LANGUAGE_NAMES.get(text, text.split("-")[0])
        value = text
    return (
        value
        if value in DASHBOARD_LANGUAGES
        else DEFAULT_DASHBOARD_LANGUAGE
    )


CONF_DASHBOARD_TILE_SIZE = "dashboard_tile_size"
DASHBOARD_TILE_SIZES = ("small", "medium", "large")
DEFAULT_DASHBOARD_TILE_SIZE = "medium"
DASHBOARD_TILE_SIZE_LABELS = {
    "small": "Small",
    "medium": "Medium",
    "large": "Large",
}


def validate_dashboard_tile_size(value: object) -> str:
    """Return a safe tile-size pick from stored options."""
    if isinstance(value, str):
        value = value.strip().lower()
    return (
        value
        if value in DASHBOARD_TILE_SIZES
        else DEFAULT_DASHBOARD_TILE_SIZE
    )


# Card look: reading display style. "tiles" is the default
# and unchanged; "rings"/"gauges" draw each reading as a
# coloured ring/gauge (design inspired by Elwinmage's
# ha-reef-card, MIT, used with permission; own code).
CONF_DASHBOARD_CARD_LOOK = "dashboard_card_look"
DASHBOARD_CARD_LOOKS = ("tiles", "rings", "gauges")
DEFAULT_DASHBOARD_CARD_LOOK = "tiles"
DASHBOARD_CARD_LOOK_LABELS = {
    "tiles": "Tiles (default)",
    "rings": "Rings (coloured ring per reading)",
    "gauges": "Gauges (value in the middle)",
}


def validate_dashboard_card_look(value: object) -> str:
    """Return a safe card-look pick from stored options."""
    if isinstance(value, str):
        value = value.strip().lower()
    return (
        value
        if value in DASHBOARD_CARD_LOOKS
        else DEFAULT_DASHBOARD_CARD_LOOK
    )


CONF_DASHBOARD_LAYOUT = "dashboard_layout"
DASHBOARD_LAYOUTS = ("full", "compact")
DEFAULT_DASHBOARD_LAYOUT = "full"
DASHBOARD_LAYOUT_LABELS = {
    "full": "Full (spectrum curve and slide life)",
    "compact": "Compact (tiles and buttons only)",
}


def validate_dashboard_layout(value: object) -> str:
    """Return a safe card layout pick from stored options."""
    if isinstance(value, str):
        value = value.strip().lower()
    return value if value in DASHBOARD_LAYOUTS else DEFAULT_DASHBOARD_LAYOUT


# Card set pick: which of the shipped cards the generated
# dashboard stacks per tank. "full" is the one all-in-one
# card (default); "set" stacks the separate readings /
# light / status / graph cards; "compact" is the one-line
# strip card. This and the Dashboard form's Full card /
# Card set entries are the same pick in two places, so they
# are kept in sync (see effective_* below and the options
# flow): changing either one updates the other, and neither
# silently overrides the other. The HA built-in forms and
# None ignore it until a shipped-card form is picked again.
CONF_DASHBOARD_CARD_SET = "dashboard_card_set"
DASHBOARD_CARD_SETS = ("full", "set", "compact")
DEFAULT_DASHBOARD_CARD_SET = "full"
DASHBOARD_CARD_SET_LABELS = {
    "full": "Full card (everything in one card)",
    "set": "Card set (readings, light, status and graph cards)",
    "compact": "Compact strip card",
}


def validate_dashboard_card_set(value: object) -> str:
    """Return a safe card-set pick from stored options."""
    if isinstance(value, str):
        value = value.strip().lower()
    return (
        value
        if value in DASHBOARD_CARD_SETS
        else DEFAULT_DASHBOARD_CARD_SET
    )


def effective_dashboard_card_set(options: dict | None) -> str:
    """The card-set pick that actually builds the dashboard.

    An explicitly stored card-set pick wins over a stale
    Full card / Card set form value (the two are synced on
    save from now on; older entries can disagree, and the
    card-set pick was the one being silently overridden).
    With no stored pick, the form decides.
    """
    options = options or {}
    if options.get(CONF_DASHBOARD_CARD_SET) in DASHBOARD_CARD_SETS:
        return options[CONF_DASHBOARD_CARD_SET]
    form = validate_dashboard_form(options.get(CONF_DASHBOARD_FORM))
    return "set" if form == "card_set" else DEFAULT_DASHBOARD_CARD_SET


def effective_dashboard_form(options: dict | None) -> str:
    """The dashboard form that actually builds the dashboard.

    Built-in forms and None stand as picked. For the shipped
    cards the form follows the effective card-set pick, so
    the Dashboard section, the Card look section and the
    strategy dashboard always agree on Full vs Card set vs
    Compact strip.
    """
    options = options or {}
    form = validate_dashboard_form(options.get(CONF_DASHBOARD_FORM))
    if form not in ("card", "card_set"):
        return form
    return (
        "card_set"
        if effective_dashboard_card_set(options) == "set"
        else "card"
    )


# Tank photo header URL. Empty = no photo. http(s) URLs and
# Home Assistant /local/ paths (www folder) are kept,
# matching what the card will actually load.
CONF_DASHBOARD_PHOTO = "dashboard_photo"
DEFAULT_DASHBOARD_PHOTO = ""


def validate_dashboard_photo(value: object) -> str:
    """Return a safe tank photo URL from stored options."""
    if not isinstance(value, str):
        return DEFAULT_DASHBOARD_PHOTO
    text = value.strip()
    if any(char in text for char in ' \t\r\n"\'<>\\()'):
        return DEFAULT_DASHBOARD_PHOTO
    if text.lower().startswith(("http://", "https://", "/local/")):
        return text
    return DEFAULT_DASHBOARD_PHOTO


# Reading tiles shown on the card, in the user's order. The
# options multi-select returns picks in the order they were
# ticked; that order is kept (unlike dashboard_cards, which is
# canonical). Unticking a reading here hides its tile only;
# its history graph below the card follows dashboard_cards.
CONF_DASHBOARD_READINGS = "dashboard_readings"
DASHBOARD_READING_KEYS = (
    "temperature",
    "ph",
    "nh3",
    "nh4",
    "o2",
    "par",
    "lux",
    "kelvin",
    "light",
)
DEFAULT_DASHBOARD_READINGS = DASHBOARD_READING_KEYS
DASHBOARD_READING_LABELS = {
    "temperature": "Temperature",
    "ph": "pH",
    "nh3": "Ammonia (NH3)",
    "nh4": "Ammonium (NH4)",
    "o2": "Oxygen (O2)",
    "par": "PAR",
    "lux": "Lux",
    "kelvin": "Kelvin",
    "light": "Light",
}


def validate_dashboard_readings(value: object) -> tuple[str, ...]:
    """Return shown reading keys in picked order, from options.

    Missing/corrupt stored data shows every reading (the
    default). An explicitly empty list is honoured: no tiles.
    Unknown keys and repeats are dropped, order kept.
    """
    if not isinstance(value, (list, tuple)):
        return DEFAULT_DASHBOARD_READINGS
    picked: list[str] = []
    for item in value:
        if item in DASHBOARD_READING_KEYS and item not in picked:
            picked.append(item)
    return tuple(picked)


# Card buttons (maintenance toggle, activate slide, feed
# shortcut). On by default, as the card shipped.
CONF_DASHBOARD_BUTTONS = "dashboard_buttons"
DEFAULT_DASHBOARD_BUTTONS = "on"


def validate_dashboard_buttons(value: object) -> str:
    """Return a safe buttons on/off pick from stored options."""
    if isinstance(value, bool):
        return "on" if value else "off"
    return value if value in DASHBOARD_TOGGLE_CHOICES else DEFAULT_DASHBOARD_BUTTONS


# Optional feed shortcut entity shown as a button on the
# card. Empty = no feed button. Only domains with one
# obvious safe service are accepted (button press,
# switch/input_boolean toggle, script turn_on, timer
# start); anything else is dropped, never toggled on spec.
FEED_ENTITY_DOMAINS = (
    "button",
    "switch",
    "input_boolean",
    "script",
    "timer",
)
CONF_DASHBOARD_FEED_ENTITY = "dashboard_feed_entity"
DEFAULT_DASHBOARD_FEED_ENTITY = ""


def validate_dashboard_feed_entity(value: object) -> str:
    """Return a safe feed entity ID from stored options."""
    if not isinstance(value, str):
        return DEFAULT_DASHBOARD_FEED_ENTITY
    text = value.strip().lower()
    domain, dot, object_id = text.partition(".")
    if (
        dot
        and domain in FEED_ENTITY_DOMAINS
        and domain.replace("_", "").isalnum()
        and object_id
        and all(c.isalnum() or c == "_" for c in object_id)
    ):
        return text
    return DEFAULT_DASHBOARD_FEED_ENTITY


# Optional heater controller entity shown under the
# temperature on the card/dashboard, with mode/target
# controls forwarding to it. Empty = no heater controller
# shown. Only a climate entity is accepted; anything else
# is dropped. Controls go through the user's existing
# heater setup; controller safeties stay in the
# controller.
HEATER_ENTITY_DOMAINS = ("climate",)
CONF_DASHBOARD_HEATER_ENTITY = "dashboard_heater_entity"
DEFAULT_DASHBOARD_HEATER_ENTITY = ""

# Hand-mapped heater setups with no climate entity: the
# same row built from separate optional pieces instead.
# Each empty = that piece is not shown. Switch On/Off and
# a number target stepper forward to those pieces; probe,
# alarm and a sensor target are display only.
HEATER_SWITCH_DOMAINS = ("switch", "input_boolean")
HEATER_PROBE_DOMAINS = ("sensor",)
HEATER_TARGET_DOMAINS = ("sensor", "number", "input_number")
HEATER_ALARM_DOMAINS = ("binary_sensor",)
# Display only, never controlled: some controllers expose
# actively-heating as a switch, not a binary_sensor
# (reporter, 2027-01-01 -- the indicator must follow the
# picked entity itself, whatever domain it is).
HEATER_HEATING_DOMAINS = ("binary_sensor", "switch", "input_boolean")
CONF_DASHBOARD_HEATER_SWITCH_ENTITY = (
    "dashboard_heater_switch_entity"
)
CONF_DASHBOARD_HEATER_PROBE_ENTITY = (
    "dashboard_heater_probe_entity"
)
CONF_DASHBOARD_HEATER_TARGET_ENTITY = (
    "dashboard_heater_target_entity"
)
CONF_DASHBOARD_HEATER_TARGET_HIGH_ENTITY = (
    "dashboard_heater_target_high_entity"
)
CONF_DASHBOARD_HEATER_ALARM_ENTITY = (
    "dashboard_heater_alarm_entity"
)
CONF_DASHBOARD_HEATER_HEATING_ENTITY = (
    "dashboard_heater_heating_entity"
)
CONF_DASHBOARD_HEATER_ALARM_LOW_ENTITY = (
    "dashboard_heater_alarm_low_entity"
)
CONF_DASHBOARD_HEATER_ALARM_HIGH_ENTITY = (
    "dashboard_heater_alarm_high_entity"
)


def _validate_heater_entity(value: object, domains) -> str:
    if not isinstance(value, str):
        return ""
    text = value.strip().lower()
    domain, dot, object_id = text.partition(".")
    if (
        dot
        and domain in domains
        and domain.replace("_", "").isalnum()
        and object_id
        and all(c.isalnum() or c == "_" for c in object_id)
    ):
        return text
    return ""


def validate_dashboard_heater_entity(value: object) -> str:
    """Return a safe heater entity ID from stored options."""
    return _validate_heater_entity(value, HEATER_ENTITY_DOMAINS)


def validate_dashboard_heater_switch_entity(
    value: object,
) -> str:
    """Return a safe heater switch entity ID, or empty."""
    return _validate_heater_entity(value, HEATER_SWITCH_DOMAINS)


def validate_dashboard_heater_probe_entity(
    value: object,
) -> str:
    """Return a safe heater probe entity ID, or empty."""
    return _validate_heater_entity(value, HEATER_PROBE_DOMAINS)


def validate_dashboard_heater_target_entity(
    value: object,
) -> str:
    """Return a safe heater target entity ID, or empty."""
    return _validate_heater_entity(value, HEATER_TARGET_DOMAINS)


def validate_dashboard_heater_target_high_entity(
    value: object,
) -> str:
    """Return a safe heater target-high entity ID, or empty."""
    return _validate_heater_entity(value, HEATER_TARGET_DOMAINS)


def validate_dashboard_heater_alarm_entity(
    value: object,
) -> str:
    """Return a safe heater alarm entity ID, or empty."""
    return _validate_heater_entity(value, HEATER_ALARM_DOMAINS)


def validate_dashboard_heater_heating_entity(
    value: object,
) -> str:
    """Return a safe actively-heating entity ID, or empty."""
    return _validate_heater_entity(value, HEATER_HEATING_DOMAINS)


def validate_dashboard_heater_alarm_low_entity(
    value: object,
) -> str:
    """Return a safe heater alarm-low entity ID, or empty."""
    return _validate_heater_entity(value, HEATER_TARGET_DOMAINS)


def validate_dashboard_heater_alarm_high_entity(
    value: object,
) -> str:
    """Return a safe heater alarm-high entity ID, or empty."""
    return _validate_heater_entity(value, HEATER_TARGET_DOMAINS)


# Per-tank scoping for the heater / feed / photo picks.
# Those three picks are single values in Configure, but a
# strategy dashboard has one view per tank: stamping the
# same heater (with working controls), feed button or
# photo on every tank is wrong on every tank but one —
# the heater controls would operate the wrong tank's
# heater. Each pick therefore carries the tank it belongs
# to (the Seneye device id, as a string). Empty means no
# tank picked yet: with one tank that is unambiguous and
# the pick shows there (single-tank setups keep working
# exactly as before); with several tanks and no tank pick
# the heater/feed/photo is not shown anywhere until the
# user picks its tank in Configure, so a wrong-heater
# control can never appear.
CONF_DASHBOARD_HEATER_TANK = "dashboard_heater_tank"
CONF_DASHBOARD_FEED_TANK = "dashboard_feed_tank"
CONF_DASHBOARD_PHOTO_TANK = "dashboard_photo_tank"


def validate_dashboard_tank_pick(value: object) -> str:
    """Return a safe tank (Seneye device id) pick, or "".

    Device ids are normally numeric, but hand-edited
    storage may carry any short token; spaces/quotes are
    never part of one. Numbers from hand-edited storage
    are accepted as their string form, matching how the
    dashboard compares device ids.
    """
    if isinstance(value, bool):
        return ""
    if isinstance(value, (int, float)):
        value = str(int(value)) if float(value).is_integer() \
            else str(value)
    if not isinstance(value, str):
        return ""
    text = value.strip()
    if not text or len(text) > 128:
        return ""
    if any(c.isspace() or c in "\"'<>" for c in text):
        return ""
    return text


def dashboard_tank_scoped(
    pick: object, device_id: object, tank_count: object
) -> bool:
    """Whether a heater/feed/photo pick belongs to a tank.

    A picked tank matches only that tank. No pick shows
    only when there is exactly one tank (unambiguous);
    with several tanks an unscoped pick shows nowhere
    until its tank is picked.
    """
    picked = validate_dashboard_tank_pick(pick)
    if picked:
        return picked == validate_dashboard_tank_pick(device_id)
    try:
        return int(tank_count) <= 1
    except (TypeError, ValueError):
        return True
