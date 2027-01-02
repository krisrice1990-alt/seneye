"""Seneye cloud API client and payload parsing.

Pure module: no Home Assistant imports, so parsing, endpoint/auth
fallback, and credential scrubbing are unit-testable offline.

Write endpoints (the two controls the Seneye app has):

- ``ACTIVATE /v2/sud/{device_id}/slide`` with JSON ``{"serial": code}``
  activates a new slide. The app answers 400 (code not
  recognised), 405 (device does not exist), 406 (code already
  registered), or 429 (service not available).
- ``MAINTENANCE /v2/sud/{device_id}/maintenance`` with no body toggles
  maintenance mode (alerts suppressed until turned off or
  Seneye's maintenance window ends; app/dashboard wording
  suggests about 3 hours, unproven here). There is no
  set-to-value call in the app: the server flips
  the current state and answers ``{"a": active, "e": ends}``, so
  callers must only post when a change is actually wanted.

Seneye uses custom HTTP methods for writes, not POST: the
API's own ``Allow`` header answers ``GET, ACTIVATE,
MAINTENANCE, HEAD, OPTIONS`` (checked 2027-01-01, after a
reporter got HTTP 403 on every login form for a POST
maintenance toggle while readings polled fine). A POST is
only ever re-sent as ``X-HTTP-Method-Override`` (also in the
API's allowed-headers list) if the custom method itself is
rejected, which by definition means the write did not land.

Both write calls start with the app's exact headers, found by
inspecting the APK (``APICaller.initClient``): ``Authorization:
appsen <base64(email:password)>`` and ``Accept:
application/seneye``. That is not HTTP basic auth, whatever the
read endpoints accept. A 401/403 on that form is not proof the
password is wrong -- reporter, 2027-01-01: readings polled fine
with the same login while the maintenance write kept rejecting
it and starting a reauth that succeeded with the same password.
So a rejected write (which by definition did not land, making a
retry safe even for the maintenance toggle) falls back through
the same login forms the reads accept -- basic, then query
parameters last -- and only a rejection on every form is
reported, with its HTTP status. The coordinator never starts
reauth from a write rejection alone when polling works; a
genuinely wrong password fails the poll, and that starts it.

Still 403 on every v2 form after the custom-method fix
(reporter, 2027-01-01 23:50, v0.5.53), so v0.5.55 also
tried the v1 device path and got HTTP 200 -- but reporter
2027-01-02 proved that write never landed server-side:
the Seneye V2 app showed no maintenance icon after the
integration press, while enabling it in the app shows
"180 minutes" at once. Probing confirms why: OPTIONS on
any /v1/devices/{id}/... path (maintenance, nonsense)
answers Allow: GET, HEAD, OPTIONS only, and the
authenticated v1 answer was an alerts-shaped list, not a
maintenance state -- v1 is a catch-all read route, and
its 200 must never be read as a landed write. Writes are
therefore v2-only again, trying login/header variants of
the app form (lower-cased email, JSON vs seneye Accept,
basic/query schemes) -- each retry only after a 401/403/
405 rejection, which means the write did not land, so
re-sending even the toggle is safe. Every attempt
(method, path template, login form, status; never
credentials or the device id) is kept in
``last_write_attempts`` for diagnostics. Maintenance
lasts 180 minutes in the app; an accepted toggle with
no reported end is shown ending 180 minutes later.

Read endpoints, in the order tried:

1. ``GET https://api.seneye.com/v2/sud?IncludeState=1`` with the
   app's exact ``appsen`` headers. The Seneye V2 Android app
   (2.1.2, ``com.seneye.live``) uses this device list and model
   (``State``/``Exps``/``Maintenance``), found by inspecting the
   APK.
2. ``GET https://api.seneye.com/v1/devices?IncludeState=1`` with
   basic auth — the documented device list
   (https://api.seneye.com/). IncludeState matters: without it
   the list carries devices with no readings and no status
   (owner diagnostics, 2026-12-21).
3. ``GET /v1/devices?IncludeState=1`` with ``user``/``pwd`` query
   parameters — the older documented login from the forum thread
   / Node-RED flow.

No single answer is trusted to be complete. The first
combination that returns devices is the primary list; when any
device is missing an expected field (readings, status flags,
slide fields, last experiment, maintenance state), the other
list combinations are fetched too and merged field-by-field by
device ID, then the documented per-device call
``GET /v1/devices/{id}?IncludeState=1`` fills whatever is still
missing for that device. Merging only ever fills a missing
field, never overwrites a reported one, and a per-device answer
for a different ID is never attached to a tank. A complete
primary list is one request per poll. A supplemental route that
does not help, or is unavailable, is not retried for the same
missing fields for an hour, and a supplemental 429/5xx, redirect,
network error, or oversized body stops all supplemental
fetching for an hour and returns what is already known: the API
is rate-limited, so completeness never becomes hammering.

The primary combination is remembered. If it later fails, the
remaining combinations are retried once in the same fetch.
Fallback happens on an auth rejection (401/403), a missing
endpoint (404/405), an unparseable answer, or an empty device
list (a newer endpoint answering empty must not hide devices
the older one can see). If every answering endpoint says the
account has no devices, that is a failure, not a successful
empty poll. Network errors, redirects, oversized bodies, and
HTTP 429/5xx do not fall back as the primary route: hammering a
rate-limited API three ways during an outage helps nobody.

Flags are tri-state: a missing or unrecognised flag is ``None``
(not reported), never off, Connected, fresh, or slide-fine.

The query-parameter login is kept only as the last fallback because
some accounts may not accept basic auth on either endpoint. It is
still HTTPS, but credentials in a URL are more likely to be logged
by servers/proxies than an Authorization header, so it is never
tried before both basic-auth combinations fail.

Payload shape: a list of devices, each with ``id``, ``description``,
``type`` (1 Home / 2 Pond / 3 Reef), a ``status`` dict, and an
``exps`` dict of readings; values are mostly strings. The same
endpoint has also answered with a single dict in the wild, and the
app's model uses capitalised names (``State``, ``Exps``,
``Temperature``, ``Curr`` ...), so key lookup is case-insensitive
and the parser accepts a list, a single device dict, or a dict
wrapping the list. ``maintenance`` (``is_active``/``active``,
``ends``), ``source``, and slide-days-left are parsed defensively
when present; the v2 payload shape is assumed to be the same
device objects until a live account proves otherwise.

The password and the account email are never logged, and ``scrub_secrets`` strips them (plus any
``pwd=``/``user=`` URL parameters and basic-auth headers) from
error text before it reaches logs or diagnostics.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import math
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote, quote_plus

_LOGGER = logging.getLogger(__name__)

API_BASE = "https://api.seneye.com"

DEVICE_MODELS = {"1": "Seneye Home", "2": "Seneye Pond", "3": "Seneye Reef"}

# Home/Pond/Reef are the only device types the Seneye app knows.
# Any other type still becomes a device, with the reported type
# kept in the model name. No model name is invented for a type
# Seneye has not named.
# Reading keys the API may return under "exps". Only readings present
# in a device's payload get entities. Any other reading key a device
# reports is kept too and gets a plain sensor, so a device type
# with readings this integration has never seen still shows them.
READING_KEYS = (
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

# pH and free ammonia come from the consumable slide; when the slide
# is expired or wrong those readings stop being recorded. NH4/O2
# are calculated by Seneye (README), but nothing here or in the
# tests shows that calculation is slide-fed, so they are not in
# this tuple and are not slide-gated.
SLIDE_READINGS = ("ph", "nh3")

# (endpoint, auth) combinations in fallback order.
ATTEMPTS = (("v2", "appsen"), ("v1", "basic"), ("v1", "query"))

# Supplemental (completeness) fetching cooldown. A route/fill
# that was unavailable or did not supply the missing fields is
# rechecked after an hour, not every poll; the community-reported
# API limit is ~20 requests/hour. A route that does supply
# missing fields is used each poll, because those fields are
# real data the primary list does not carry.
SUPPLEMENT_COOLDOWN_SECONDS = 3600

# Auth-rejection backoff: first all-routes rejection waits
# 5 minutes before the same credentials are presented
# again, doubling to an hour. See SeneyeClient.
AUTH_BACKOFF_BASE_SECONDS = 300
AUTH_BACKOFF_MAX_SECONDS = 3600

# A device list for a handful of tanks is a few KiB. Cap the body
# before JSON parsing so a broken/hostile endpoint cannot make HA
# buffer an unbounded response.
MAX_RESPONSE_BYTES = 1_000_000
MAX_DEVICES = 100

# Slide experiments are recorded every 30 minutes. After two hours
# without a new experiment, the slide readings (pH/NH3) are stale
# even if the cloud still reports the monitor as connected. An old
# last_experiment alone does not make the other readings stale:
# issue #1 showed temperature curr still updating in successful
# polls after the slide (and its experiment time) stopped.
STALE_AFTER = timedelta(hours=2)

# Broad physical plausibility ranges. These are deliberately wider
# than normal aquarium/pond values: they reject corrupt payloads
# (infinity, unit mix-ups, absurd magnitudes) without claiming to
# know every model's exact sensor range.
READING_RANGES: dict[str, tuple[float, float]] = {
    "temperature": (-20.0, 80.0),
    "ph": (0.0, 14.0),
    "nh3": (0.0, 100.0),
    "nh4": (0.0, 1000.0),
    "o2": (0.0, 30.0),
    "light": (0.0, 100.0),
    "lux": (0.0, 250_000.0),
    "par": (0.0, 10_000.0),
    # 0 is reported in darkness; lit values are thousands of kelvin.
    "kelvin": (0.0, 30_000.0),
    # PUR % is calculated by Seneye's PC app / web server;
    # no cloud payload or seneye.me widget seen by this
    # integration carries it. If a payload ever reports it,
    # it is kept (generic path) and labelled estimated.
    "pur": (0.0, 100.0),
}


# Entity keys the integration itself owns. A generic reading
# Seneye reports under one of these names (or a *_setting
# limit-setting name) is namespaced reading_<key> (repeated
# until unique, so a literal reading_<key> reading beside it
# is kept too) so it can never collide with, or hijack, the
# real entity's unique id.
RESERVED_READING_KEYS = frozenset({
    "status", "slide_expires", "slide_serial", "slide_days_left",
    "last_reading", "maintenance_active", "maintenance_ends",
    "maintenance_switch", "activate_slide", "disconnected",
    "out_of_water", "wrong_slide", "slide_expired",
    "stale_readings", "light_red", "light_green", "light_blue",
    "lux_light_red", "lux_light_green", "lux_light_blue",
    "spectrum_curve", "lux_spectrum_curve",
    "temperature_safe_min", "temperature_safe_max",
    "ph_safe_min", "ph_safe_max", "nh3_warning", "nh3_safe_max",
    "nh4_warning", "nh4_safe_max", "o2_safe_min",
    "par_safe_min", "par_safe_max", "lux_safe_min",
    "lux_safe_max", "kelvin_safe_min", "kelvin_safe_max",
})

# One warning per distinct parse problem per run: a corrupt
# field must be logged, not silently None, but a 5-minute poll
# must not spam the same line forever.
_LOGGED_PARSE_PROBLEMS: set[str] = set()


def _log_parse_problem(problem: str) -> None:
    if problem in _LOGGED_PARSE_PROBLEMS:
        return
    if len(_LOGGED_PARSE_PROBLEMS) < 200:
        _LOGGED_PARSE_PROBLEMS.add(problem)
    _LOGGER.warning("Seneye payload: %s", problem)


class SeneyeError(Exception):
    """Base class for Seneye errors."""


class SeneyeConnectionError(SeneyeError):
    """The Seneye cloud could not be reached."""


class SeneyeAuthError(SeneyeError):
    """The account email/password was rejected."""


class SeneyeInvalidResponseError(SeneyeError):
    """Something answered, but it was not Seneye device data."""


class SeneyeNoDevicesError(SeneyeInvalidResponseError):
    """Every answering endpoint reported an account with no devices."""


class SeneyeWriteError(SeneyeError):
    """A slide/maintenance write was rejected by Seneye."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


@dataclass
class SlideActivation:
    """Result of activating a slide, as the app reports it."""

    slide_serial: str | None = None
    slide_expires: datetime | None = None
    # True only when a follow-up poll showed the new slide;
    # None = accepted by Seneye, not yet confirmed by poll.
    confirmed: bool | None = None


@dataclass
class MaintenanceState:
    """Result of toggling maintenance.

    ``active`` is None when Seneye accepted the toggle
    (HTTP 2xx) but its answer carried no recognisable
    state -- reporter diagnostics 2027-01-02: the v1
    basic route answered HTTP 200 while the poll payload
    carries no maintenance fields at all, so treating
    that as a failure left the button "failing" forever
    even though the write landed. ``reported`` is False
    for that accepted-but-unreported answer; the
    coordinator derives the shown state (flip from the
    known state, else the requested state) and labels
    it in diagnostics, never as poll-proven.
    """

    active: bool | None
    ends: datetime | None = None
    reported: bool = True


def normalize_email(email: str) -> str:
    """Canonical account email for duplicate checks."""
    return email.strip().lower()


def account_unique_id(email: str) -> str:
    """Legacy stable ID for an account email.

    This is a hash, not encryption: anyone who guesses the email can
    hash it and match. New entries use a random identity instead so
    changing email does not orphan entities; this remains for
    duplicate detection against entries created by older versions.
    """
    return hashlib.sha256(normalize_email(email).encode()).hexdigest()


def account_label(email: str) -> str:
    """Short, partly masked account label for entry titles."""
    normalized = normalize_email(email)
    local, separator, domain = normalized.partition("@")
    if not separator or not local or not domain:
        return "Seneye"
    return f"Seneye ({local[0]}***@{domain})"



def _secret_variants(email: str | None, password: str | None) -> list[str]:
    """Exact, case, URL-encoded, and Basic-token forms of credentials."""
    variants: set[str] = set()
    for value in (password, email):
        if not value or not value.strip():
            continue
        forms = {value, value.strip(), value.lower(), value.upper()}
        for form in list(forms):
            forms.add(quote(form, safe=""))
            forms.add(quote_plus(form, safe=""))
            # Double-encoded forms appear when a URL is itself put in
            # another URL/query value in an error message.
            forms.add(quote(quote(form, safe=""), safe=""))
        variants.update(form for form in forms if form)
    if email and password:
        for email_form in {
            email,
            email.strip(),
            email.lower(),
            email.upper(),
            email.strip().lower(),
            email.strip().upper(),
        }:
            token = base64.b64encode(
                f"{email_form}:{password}".encode()
            ).decode()
            variants.add(token)
            variants.add(token.rstrip("="))
    return sorted(variants, key=len, reverse=True)


def scrub_secrets(
    text: str,
    email: str | None = None,
    password: str | None = None,
) -> str:
    """Remove credentials from text destined for logs/diagnostics.

    Strips known email/password in exact, case-changed, URL-encoded,
    and bare Basic-token forms, plus generic ``user=``/``pwd=``/
    ``password=``/``email=`` URL parameters, URL userinfo, and
    basic-auth headers, so a URL or error message can be shared.
    """
    scrubbed = text
    for secret in (password, email):
        if secret and secret.strip():
            # Match partial percent-encoding too (hunter%32), not
            # only whole-value quote() forms.
            parts = []
            for char in secret.strip():
                alternatives = [re.escape(char)]
                encoded = "".join(
                    f"%{byte:02X}" for byte in char.encode("utf-8")
                )
                alternatives.append(encoded)
                alternatives.append(encoded.replace("%", "%25"))
                alternatives.append(encoded.replace("%", "%2525"))
                if char == " ":
                    alternatives.append(r"\+")
                parts.append("(?:" + "|".join(alternatives) + ")")
            scrubbed = re.sub(
                "".join(parts), "**REDACTED**", scrubbed, flags=re.IGNORECASE
            )
    for variant in _secret_variants(email, password):
        scrubbed = re.sub(
            re.escape(variant), "**REDACTED**", scrubbed, flags=re.IGNORECASE
        )
    scrubbed = re.sub(
        r"([?&](?:user|pwd|password|email)=)[^&\s\"']+",
        r"\1**REDACTED**",
        scrubbed,
        flags=re.IGNORECASE,
    )
    scrubbed = re.sub(
        r"(Authorization:\s*(?:Basic|appsen)\s+)[A-Za-z0-9+/=_-]+",
        r"\1**REDACTED**",
        scrubbed,
        flags=re.IGNORECASE,
    )
    scrubbed = re.sub(
        r"(\bappsen\s+)[A-Za-z0-9+/]{8,}={0,2}\b",
        r"\1**REDACTED**",
        scrubbed,
        flags=re.IGNORECASE,
    )
    scrubbed = re.sub(
        r"(\bBasic\s+)[A-Za-z0-9+/]{8,}={0,2}\b",
        r"\1**REDACTED**",
        scrubbed,
        flags=re.IGNORECASE,
    )
    scrubbed = re.sub(
        r"(https?://)[^/\s\"'@]+(?::[^/\s\"'@]*)?@",
        r"\1**REDACTED**@",
        scrubbed,
        flags=re.IGNORECASE,
    )
    return scrubbed


def _get(raw: Any, *names: str) -> Any:
    """Case-insensitive dict lookup; first matching name wins."""
    if not isinstance(raw, dict):
        return None
    lowered: dict[str, Any] = {}
    for key, value in raw.items():
        # First spelling wins: a later case-variant key must
        # not silently overwrite the first reported value.
        lowered.setdefault(str(key).lower(), value)
    for name in names:
        if name.lower() in lowered:
            return lowered[name.lower()]
    return None


def _to_float(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        # Decimal comma ("8,12") and a trailing unit
        # ("25.0 °C", "12%") are real Seneye/locale shapes;
        # parse the number instead of dropping the reading.
        text = re.sub(r"\s*(?:°[CF]|%|ppm|ppb|mg/l|lx|k)$", "", text,
                      flags=re.IGNORECASE)
        if re.fullmatch(r"[+-]?\d+,\d+", text):
            text = text.replace(",", ".")
        value = text
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(number) or abs(number) > 1_000_000_000_000:
        return None
    return number


def _to_int(value: Any) -> int | None:
    number = _to_float(value)
    if number is None or abs(number) > 1_000_000_000:
        return None
    return int(number)


def _bounded_int(
    value: Any, minimum: int, maximum: int
) -> int | None:
    number = _to_int(value)
    if number is None or not minimum <= number <= maximum:
        return None
    return number


_TRUE_WORDS = frozenset(
    {"1", "2", "true", "yes", "y", "t", "on", "active", "enabled"}
)
_FALSE_WORDS = frozenset(
    {"0", "false", "no", "n", "f", "off", "inactive", "disabled"}
)


def _to_bool(value: Any) -> bool | None:
    """Tri-state flag parsing: True, False, or None (not reported).

    Missing, empty, and unrecognised values are None, never a
    guessed off. That matters most for maintenance: reading
    ``"on"``/``"active"``/``"2"`` (or garbage) as known-off would
    defeat the coordinator's unknown-state double-toggle guard.
    Numbers other than 0/1/2 are unrecognised, not truthy.
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        if not math.isfinite(value):
            return None
        if value == 0:
            return False
        if value in (1, 2):
            return True
        return None
    if isinstance(value, str):
        word = value.strip().lower()
        if word in _TRUE_WORDS:
            return True
        if word in _FALSE_WORDS:
            return False
        number = _to_float(word)
        if number is not None:
            return _to_bool(number)
    return None


_MIN_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc).timestamp()
_MAX_EPOCH = datetime(2100, 12, 31, tzinfo=timezone.utc).timestamp()


def _to_datetime(value: Any) -> datetime | None:
    """Epoch seconds/ms (or an ISO string) to an aware datetime."""
    if isinstance(value, bool):
        return None
    epoch = _to_float(value)
    if epoch is not None:
        if epoch <= 0:
            return None
        # Milliseconds since epoch, just in case a variant sends them.
        if epoch > 10_000_000_000:
            epoch /= 1000
        if not _MIN_EPOCH <= epoch <= _MAX_EPOCH:
            return None
        try:
            return datetime.fromtimestamp(epoch, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    if isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        parsed = parsed.astimezone(timezone.utc)
        if not _MIN_EPOCH <= parsed.timestamp() <= _MAX_EPOCH:
            return None
        return parsed
    return None


def _clean_text(value: Any, *, max_length: int = 128) -> str | None:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        return None
    text = str(value).strip()
    if not text or any(ord(char) < 32 for char in text):
        return None
    if len(text) > max_length:
        _log_parse_problem(
            f"text field truncated to {max_length} characters"
        )
        return text[:max_length]
    return text


@dataclass
class Reading:
    """One measured value from a device's ``exps`` dict."""

    key: str
    curr: float | None = None
    avg: float | None = None
    trend: int | None = None
    critical_in: int | None = None
    status: int | None = None
    max_value: float | None = None
    advises: tuple[Any, ...] = ()


@dataclass
class SeneyeDevice:
    """One Seneye monitor (one tank) from the cloud device list."""

    device_id: str
    description: str
    type_code: str
    # Tri-state: None means Seneye did not report the flag (or
    # reported something unrecognised). Never default to False:
    # that would render as Connected / in water / slide fine.
    disconnected: bool | None = None
    out_of_water: bool | None = None
    wrong_slide: bool | None = None
    slide_serial: str | None = None
    slide_expires: datetime | None = None
    last_experiment: datetime | None = None
    readings: dict[str, Reading] = field(default_factory=dict)
    # Cloud v2 / app model extras, present only when the payload
    # carries them.
    source: str | None = None
    maintenance_active: bool | None = None
    maintenance_ends: datetime | None = None
    slide_days_left_reported: int | None = None
    # Any other plain status fields the payload carried, cleaned
    # and bounded. Shown as status attributes, never in diagnostics.
    extra_status: dict[str, Any] = field(default_factory=dict)

    @property
    def model(self) -> str:
        if self.type_code in DEVICE_MODELS:
            return DEVICE_MODELS[self.type_code]
        if self.type_code:
            return f"Seneye (type {self.type_code})"
        return "Seneye"

    @property
    def status_text(self) -> str | None:
        """Community YAML wording; None when not reported.

        Unknown must not render as "Connected".
        """
        if self.disconnected is None:
            return None
        return "Disconnected" if self.disconnected else "Connected"

    def slide_expired(self, now: datetime | None = None) -> bool | None:
        """True/False when knowable, else None (not reported)."""
        if self.slide_expires is not None:
            return self.slide_expires <= (now or datetime.now(timezone.utc))
        if self.slide_days_left_reported is not None:
            # A reported zero means no slide life remains; do not
            # keep trusting pH/NH3. A positive figure is real
            # evidence the slide has life left.
            return self.slide_days_left_reported <= 0
        return None

    def slide_problem(self, now: datetime | None = None) -> bool | None:
        """Whether pH/NH3 cannot be trusted, tri-state.

        True on a known wrong/expired slide, False only when
        both are known fine, else None.
        """
        expired = self.slide_expired(now)
        if self.wrong_slide is True or expired is True:
            return True
        if self.wrong_slide is False and expired is False:
            return False
        return None

    def slide_days_left(self, now: datetime | None = None) -> int | None:
        """Whole days until the slide expires, if that is knowable.

        Derived from the expiry timestamp when there is one, else
        the device-reported figure when the payload carried one.
        Partial days round up, so 23 hours left is 1, not 0.
        """
        if self.slide_expires is not None:
            seconds = (
                self.slide_expires - (now or datetime.now(timezone.utc))
            ).total_seconds()
            if seconds <= 0:
                return 0
            return int((seconds + 86_399) // 86_400)
        return self.slide_days_left_reported

    def kelvin_is_dark(self) -> bool:
        """Lights off: Kelvin is 0, not unknown (v0.5.31).

        Seneye reports Kelvin 0 in darkness; sometimes it
        omits Kelvin while the other readings still arrive
        and every reported light reading (PAR/Lux/Light)
        is 0. Both are darkness, shown as 0 K. A missing
        Kelvin while any light reading is above 0 is not
        darkness, and no readings at all proves nothing.
        """
        kelvin = self.readings.get("kelvin")
        if kelvin is not None and kelvin.curr is not None:
            return kelvin.curr == 0
        light = [
            self.readings[key].curr
            for key in ("par", "lux", "light")
            if self.readings.get(key) is not None
            and self.readings[key].curr is not None
        ]
        others = any(
            reading.curr is not None
            for key, reading in self.readings.items()
            if key != "kelvin"
        )
        return bool(light) and others and all(
            value == 0 for value in light
        )

    def reading_age(self, now: datetime | None = None) -> timedelta | None:
        if self.last_experiment is None:
            return None
        return (now or datetime.now(timezone.utc)) - self.last_experiment

    def is_stale(self, now: datetime | None = None) -> bool | None:
        """True/False when the reading time is known, else None.

        No last-experiment time is unknown freshness, not fresh.
        """
        age = self.reading_age(now)
        if age is None:
            return None
        # A timestamp far in the future is corrupt/skewed, not fresh.
        return age > STALE_AFTER or age < -timedelta(minutes=15)


    def reading_is_live(
        self, key: str, now: datetime | None = None
    ) -> bool:
        """Whether this reading may be judged as live data.

        The judgement gate for banner/blueprint/card: a
        known disconnected/out-of-water monitor's values are
        its last values, not live; slide readings (pH/NH3)
        are not live on a known slide problem or stale
        experiment; a non-slide reading with a stale
        experiment is live only when the monitor is known
        connected (temperature curr keeps updating after
        the slide stops -- issue #1), otherwise its
        freshness cannot be proven and it must not be
        judged as live. Maintenance does not make a reading
        not-live; it suppresses alerts, separately.
        """
        reading = self.readings.get(key)
        if (reading is None or reading.curr is None) and not (
            key == "kelvin" and self.kelvin_is_dark()
        ):
            return False
        if self.disconnected is True or self.out_of_water is True:
            return False
        if key in SLIDE_READINGS:
            return not (
                self.slide_problem(now) is True
                or self.is_stale(now) is True
            )
        if self.is_stale(now) is True and (
            self.disconnected is not False
        ):
            return False
        return True


def _reading_value(key: str, value: Any) -> float | None:
    number = _to_float(value)
    if number is None:
        if value is not None and str(value).strip():
            _log_parse_problem(
                f"reading {key} value was not a number; "
                "shown unknown, not invented"
            )
        return None
    bounds = READING_RANGES.get(key)
    if bounds is None:
        # A reading this integration has no range for: keep the
        # finite number Seneye reported instead of dropping it.
        return number
    minimum, maximum = bounds
    if not minimum <= number <= maximum:
        _log_parse_problem(
            f"reading {key} value {number} outside plausible "
            f"range {minimum}..{maximum}; shown unknown"
        )
        return None
    return number


def _clean_advises(raw: Any) -> tuple[Any, ...]:
    """Bound advises to a few short scalar attributes."""
    if not isinstance(raw, list):
        return ()
    if len(raw) > 10:
        _log_parse_problem("advises list truncated to 10 entries")
    cleaned: list[Any] = []
    for item in raw[:10]:
        if isinstance(item, str):
            text = item.strip()[:200]
            if text:
                cleaned.append(text)
        elif isinstance(item, bool) or item is None:
            cleaned.append(item)
        elif isinstance(item, (int, float)):
            number = _to_float(item)
            if number is not None:
                cleaned.append(number)
        # Nested dicts/lists are dropped: entity attributes must stay
        # small, plain, and serialisable.
    return tuple(cleaned)


def _parse_reading(key: str, raw: Any) -> Reading | None:
    if isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float, str)):
        # Bare value variant: treat as the current reading.
        return Reading(key=key, curr=_reading_value(key, raw))
    if not isinstance(raw, dict):
        return None
    max_value = _to_float(_get(raw, "max_value"))
    if max_value is not None and not 0 <= max_value <= 1_000_000:
        max_value = None
    return Reading(
        key=key,
        curr=_reading_value(key, _get(raw, "curr", "current", "value")),
        avg=_reading_value(key, _get(raw, "avg", "average")),
        trend=_bounded_int(_get(raw, "trend"), -1000, 1000),
        critical_in=_bounded_int(
            _get(raw, "critical_in"), -100_000, 100_000
        ),
        status=_bounded_int(_get(raw, "status"), -1000, 1000),
        max_value=max_value,
        advises=_clean_advises(_get(raw, "advises", "advices")),
    )


def _first_parsed(parser, *values):
    """First value the parser recognises; unrecognised is skipped.

    A garbage value in one place must not hide a real value for
    the same field in another place (status vs top level), and
    no recognised value anywhere stays None, never a default.
    """
    for value in values:
        parsed = parser(value)
        if parsed is not None:
            return parsed
    return None


def _write_payload_shape(payload: Any) -> list[str]:
    """Field-name shape of a write answer, for diagnostics.

    Names and value types only, never values: the next
    diagnostics download then shows exactly what Seneye
    answered a maintenance/slide write with, without
    leaking a slide code, device id or tank name.
    """
    def describe(value: Any, prefix: str) -> list[str]:
        if isinstance(value, dict):
            out = []
            for key in sorted(str(k) for k in value)[:24]:
                item = value.get(key)
                kind = type(item).__name__
                out.append(f"{prefix}{key}:{kind}")
                if isinstance(item, dict) and not prefix:
                    out.extend(describe(item, f"{key}."))
            return out
        if isinstance(value, (list, tuple)):
            out = [f"{prefix}list[{len(value)}]"]
            if value:
                out.extend(describe(value[0], prefix))
            return out
        return [f"{prefix}{type(value).__name__}"]

    return describe(payload, "")[:48]


def _parse_maintenance_answer(
    payload: Any,
) -> tuple[bool | None, datetime | None]:
    """Maintenance state from a toggle answer, any known shape.

    The app shape is ``{"a": active, "e": ends}``; the v1
    route that answered HTTP 200 for the reporter
    (2027-01-02) may nest it, wrap it, or answer a bare
    flag, so all of those are read. Unrecognised stays
    None -- never a guessed off.
    """
    active = _to_bool(payload)
    ends: datetime | None = None
    sources: list[dict[str, Any]] = []

    def collect(value: Any) -> None:
        if isinstance(value, dict):
            sources.append(value)
            for name in ("maintenance", "status", "state",
                          "data", "result", "device", "sud"):
                nested = _get(value, name)
                if isinstance(nested, (dict, list, tuple)):
                    collect(nested)
        elif isinstance(value, (list, tuple)):
            for item in value[:4]:
                collect(item)

    collect(payload)
    for source in sources:
        if active is None:
            active = _first_parsed(
                _to_bool,
                _get(source, "maintenance"),
                _get(source, "a", "active", "is_active",
                     "isactive", "maintenance_active",
                     "maintenanceactive", "is_maintenance",
                     "in_maintenance", "enabled", "on",
                     "value", "state", "status"),
            )
        if ends is None:
            ends = _to_datetime(_get(
                source, "e", "ends", "end", "expires",
                "until", "maintenance_ends",
                "maintenance_until", "end_time", "ends_at",
                "expiry"))
        if active is not None and ends is not None:
            break
    return active, ends


def _parse_device(raw: Any) -> SeneyeDevice:
    if not isinstance(raw, dict):
        raise SeneyeInvalidResponseError(
            "Seneye device entry was not an object"
        )
    device_id = _clean_text(_get(raw, "id"))
    if device_id is None:
        raise SeneyeInvalidResponseError(
            "Seneye device entry had no usable id"
        )
    status = _get(raw, "status", "state")
    if status is None:
        status = {}
    if not isinstance(status, dict):
        raise SeneyeInvalidResponseError(
            "Seneye device status was not an object"
        )
    exps = _get(raw, "exps", "experiments", "readings")
    if exps is None:
        exps = {}
    if not isinstance(exps, dict):
        raise SeneyeInvalidResponseError(
            "Seneye device readings were not an object"
        )
    readings: dict[str, Reading] = {}
    for key in READING_KEYS:
        raw_reading = _get(exps, key)
        if raw_reading is not None:
            reading = _parse_reading(key, raw_reading)
            if reading is not None:
                readings[key] = reading
    # Every other reading the device reports, whatever it is called.
    seen_generic_keys: set[str] = set()
    for raw_key in sorted(exps, key=lambda name: str(name).lower()):
        key = str(raw_key).strip().lower()
        if key in READING_KEYS:
            continue  # known reading, handled above
        if (
            not key
            or len(key) > 64
            or not all(char.isalnum() or char in "_-" for char in key)
        ):
            _log_parse_problem(
                "reading key with unusable characters skipped"
            )
            continue
        if key in seen_generic_keys:
            # Same normalised key reported twice (case
            # variants): one reading, first value kept. This
            # is not a namespacing collision between two
            # different keys, which is kept distinct below.
            _log_parse_problem(
                f"duplicate reading key {key} skipped; "
                "first reported value kept"
            )
            continue
        if len(readings) >= 50:
            _log_parse_problem(
                "more than 50 readings reported; extra "
                "readings truncated"
            )
            break
        # Reserved entity keys are namespaced, never allowed
        # to collide with the real status/slide/limit entity.
        # Namespace until unique: a literal reading_<key>
        # reading reported beside the reserved <key> (e.g.
        # status + reading_status) is a different reading,
        # so neither is dropped — the later one takes
        # another reading_ prefix, whichever order they
        # arrive in, and the renaming is logged.
        stored_key = key
        reserved = (
            key in RESERVED_READING_KEYS
            or key.endswith("_setting")
        )
        if reserved:
            stored_key = f"reading_{key}"
        while stored_key in readings:
            stored_key = f"reading_{stored_key}"
        if stored_key != key:
            _log_parse_problem(
                f"generic reading {key} namespaced to "
                f"{stored_key} ("
                + (
                    "reserved entity key"
                    if reserved
                    else "reading key already in use"
                )
                + ")"
            )
        reading = _parse_reading(stored_key, exps[raw_key])
        if reading is not None and reading.curr is not None:
            readings[stored_key] = reading
            # Only a stored reading claims its normalised
            # key: an unusable first report must not block
            # a usable duplicate of the same key.
            seen_generic_keys.add(key)
    # Maintenance state shapes: {"maintenance": {"is_active":..,
    # "ends":..}} (assumed v2), the toggle answer's {"a":..,"e":..},
    # a bare bool/number/string, the same nested in status/state,
    # or flat maintenance_active-style fields. A payload with
    # none of these (e.g. the v1 list) leaves it unknown (None)
    # — never guessed. Every candidate is tried: a garbage value
    # in one shape must not hide a real one in another.
    maintenance_dicts = [
        value
        for value in (_get(raw, "maintenance"), _get(status, "maintenance"))
        if isinstance(value, dict)
    ]
    maintenance_bare = [
        value
        for value in (_get(raw, "maintenance"), _get(status, "maintenance"))
        if value is not None and not isinstance(value, dict)
    ]
    maintenance_active = _first_parsed(
        _to_bool,
        *(
            _get(maintenance, name)
            for maintenance in maintenance_dicts
            for name in ("is_active", "active", "isactive", "a", "on")
        ),
        *maintenance_bare,
        *(
            _get(container, name)
            for container in (raw, status)
            for name in (
                "maintenance_active", "maintenanceactive",
                "is_maintenance", "in_maintenance",
            )
        ),
    )
    maintenance_ends = _first_parsed(
        _to_datetime,
        *(
            _get(maintenance, name)
            for maintenance in maintenance_dicts
            for name in ("ends", "end", "expires", "until", "e")
        ),
        *(
            _get(container, name)
            for container in (raw, status)
            for name in ("maintenance_ends", "maintenance_until")
        ),
    )
    # Status/slide fields may sit in status/state, at the top
    # level of the device, or in a nested slide dict. All three
    # places are read; top-level slide fields used to be dropped.
    slide_dicts = [
        value
        for value in (_get(raw, "slide"), _get(status, "slide"))
        if isinstance(value, dict)
    ]

    def flat_bool(*names):
        return _first_parsed(
            _to_bool,
            *(
                _get(container, name)
                for container in (status, raw)
                for name in names
            ),
        )

    disconnected = flat_bool("disconnected", "is_disconnected")
    if disconnected is None:
        connected = flat_bool("connected", "is_connected")
        if connected is not None:
            disconnected = not connected
    out_of_water = flat_bool("out_of_water", "outofwater")
    wrong_slide = _first_parsed(
        _to_bool,
        *(
            _get(container, name)
            for container in (status, raw)
            for name in ("wrong_slide", "wrongslide")
        ),
        *(_get(slide, "wrong") for slide in slide_dicts),
    )
    slide_serial = _first_parsed(
        _clean_text,
        *(
            _get(container, name)
            for container in (status, raw)
            for name in ("slide_serial", "slideserial")
        ),
        *(
            _get(slide, name)
            for slide in slide_dicts
            for name in ("serial", "code", "slide_serial")
        ),
    )
    slide_expires = _first_parsed(
        _to_datetime,
        *(
            _get(container, name)
            for container in (status, raw)
            for name in (
                "slide_expires", "slideexpires",
                "slide_expiry", "slideexpiry",
            )
        ),
        *(
            _get(slide, name)
            for slide in slide_dicts
            for name in ("expires", "expiry", "slide_expires")
        ),
    )
    last_experiment = _first_parsed(
        _to_datetime,
        *(
            _get(container, name)
            for container in (status, raw)
            for name in ("last_experiment", "last_reading")
        ),
    )
    slide_days_left_reported = _first_parsed(
        lambda value: _bounded_int(value, 0, 3650),
        *(
            _get(container, name)
            for container in (status, raw)
            for name in ("slide_days_left", "slidedaysleft")
        ),
        *(
            _get(slide, name)
            for slide in slide_dicts
            for name in ("days_left", "daysleft", "slide_days_left")
        ),
    )
    known_status = {
        "disconnected", "is_disconnected", "connected", "is_connected",
        "out_of_water", "outofwater", "wrong_slide", "wrongslide",
        "slide_serial", "slideserial", "slide_expires", "slideexpires",
        "slide_expiry", "slideexpiry", "last_experiment", "last_reading",
        "slide_days_left", "slidedaysleft", "slide", "maintenance",
        "maintenance_active", "is_maintenance", "maintenance_ends",
        "maintenance_until",
    }
    extra_status: dict[str, Any] = {}
    for raw_key, value in status.items():
        key = str(raw_key).strip().lower()
        if (
            key in known_status
            or not key
            or len(key) > 64
            or not all(char.isalnum() or char in "_-" for char in key)
            or len(extra_status) >= 20
        ):
            if len(extra_status) >= 20:
                _log_parse_problem(
                    "extra status fields truncated to 20"
                )
            continue
        if isinstance(value, bool) or value is None:
            extra_status[key] = value
        elif isinstance(value, (int, float)):
            number = _to_float(value)
            if number is not None:
                extra_status[key] = number
        elif isinstance(value, str):
            number = _to_float(value)
            if number is not None:
                extra_status[key] = number
                continue
            text = _clean_text(value)
            if text is not None:
                extra_status[key] = text
    return SeneyeDevice(
        device_id=device_id,
        description=_first_parsed(
            _clean_text,
            _get(raw, "description"),
            _get(raw, "name"),
        )
        or "Seneye",
        type_code=_first_parsed(
            lambda value: _clean_text(value, max_length=16),
            _get(raw, "type"),
            _get(raw, "type_code"),
            _get(raw, "device_type"),
        )
        or "",
        disconnected=disconnected,
        out_of_water=out_of_water,
        wrong_slide=wrong_slide,
        slide_serial=slide_serial,
        slide_expires=slide_expires,
        last_experiment=last_experiment,
        readings=readings,
        source=_first_parsed(
            _clean_text, _get(raw, "source"), _get(status, "source")
        ),
        maintenance_active=maintenance_active,
        maintenance_ends=maintenance_ends,
        slide_days_left_reported=slide_days_left_reported,
        extra_status=extra_status,
    )


def parse_devices(payload: Any) -> list[SeneyeDevice]:
    """Parse a device-list payload in any shape seen in the wild.

    Accepts the documented list, a single device dict, or a dict
    wrapping the list under a ``devices``/``data``/``sud`` key.
    One malformed or duplicate device entry is skipped and
    logged, never failing the good tanks beside it; only a
    payload with no usable device at all raises. An
    empty list parses as empty; the client decides that persistent
    emptiness is a failed fetch.
    """
    candidates: list[Any]
    if isinstance(payload, list):
        candidates = payload
    elif isinstance(payload, dict):
        wrapped = _get(payload, "devices", "data", "sud", "suds")
        if isinstance(wrapped, list):
            candidates = wrapped
        elif isinstance(wrapped, dict):
            candidates = [wrapped]
        elif wrapped is not None:
            raise SeneyeInvalidResponseError(
                "Seneye response device list had an unexpected shape"
            )
        else:
            candidates = [payload]
    else:
        raise SeneyeInvalidResponseError(
            f"Unexpected Seneye response type: {type(payload).__name__}"
        )

    if len(candidates) > MAX_DEVICES:
        _log_parse_problem(
            f"device list truncated to {MAX_DEVICES} devices"
        )
        candidates = candidates[:MAX_DEVICES]
    devices: list[SeneyeDevice] = []
    seen: set[str] = set()
    for raw in candidates:
        try:
            device = _parse_device(raw)
        except SeneyeInvalidResponseError as err:
            # One malformed tank must not fail every good tank
            # on the account; skip it and say so.
            _log_parse_problem(
                f"malformed device entry skipped ({err})"
            )
            continue
        if device.device_id in seen:
            _log_parse_problem(
                "duplicate device id skipped; first entry kept"
            )
            continue
        seen.add(device.device_id)
        devices.append(device)
    if candidates and not devices:
        raise SeneyeInvalidResponseError(
            "Seneye response contained no usable device"
        )
    return devices


def _missing_fields(device: SeneyeDevice) -> tuple[str, ...]:
    """Expected fields Seneye did not report for this device.

    Drives completeness fetching: any entry here means another
    route may carry real data this answer lacks. Slide expiry
    is satisfied by either the timestamp or a reported
    days-left figure; maintenance ends is only expected while
    maintenance is known active. ``source`` and reading
    sub-fields other than ``curr`` are extras, not expected.
    """
    missing: list[str] = []
    if device.description == "Seneye":
        missing.append("description")
    if not device.type_code:
        missing.append("type_code")
    # Core readings each model reports. A temperature-only Home
    # answer is partial even when every status field arrived:
    # pH/NH3/NH4/O2/light may be on another route. NH4/O2 are
    # expected on every model: leaving them out meant a
    # primary list without them never triggered completeness
    # fetching and their entities stayed unavailable even
    # when another route carried them. A Reef reports
    # PAR/Lux/Kelvin beside each other, so each is expected:
    # Lux alone no longer satisfies "light" while PAR and
    # Kelvin sit on another route unfetched. Home/Pond
    # Lux/Kelvin count only when reported (below, via the
    # reported-keys union), never expected. An unknown type
    # is only expected to report something.
    expected_readings = {
        "1": (
            "temperature", "ph", "nh3", "nh4", "o2", "light",
        ),
        "2": (
            "temperature", "ph", "nh3", "nh4", "o2", "light",
        ),
        "3": (
            "temperature", "ph", "nh3", "nh4", "o2",
            "par", "lux", "kelvin",
        ),
    }.get(device.type_code, ())
    if not device.readings and not expected_readings:
        missing.append("readings")
    reported = set(device.readings)
    if device.type_code == "3":
        reported.discard("light")
    elif device.type_code in ("1", "2"):
        reported.difference_update(("par", "pur"))
    for key in sorted(set(expected_readings) | reported):
        reading = device.readings.get(key)
        if reading is None or reading.curr is None:
            missing.append(f"reading:{key}")
    for name in ("disconnected", "out_of_water", "wrong_slide"):
        if getattr(device, name) is None:
            missing.append(name)
    if device.slide_serial is None:
        missing.append("slide_serial")
    if (
        device.slide_expires is None
        and device.slide_days_left_reported is None
    ):
        missing.append("slide_expiry")
    if device.last_experiment is None:
        missing.append("last_experiment")
    if device.maintenance_active is None:
        missing.append("maintenance_active")
    elif device.maintenance_active and device.maintenance_ends is None:
        missing.append("maintenance_ends")
    return tuple(missing)


def _merge_device(target: SeneyeDevice, source: SeneyeDevice) -> None:
    """Fill target's missing fields from source, same device only.

    Callers match by device ID first. A reported value is never
    overwritten by another route's value for the same field.
    """
    if target.description == "Seneye" and source.description != "Seneye":
        target.description = source.description
    if not target.type_code:
        target.type_code = source.type_code
    for name in (
        "disconnected", "out_of_water", "wrong_slide",
        "slide_serial", "slide_expires", "last_experiment",
        "source", "maintenance_active", "maintenance_ends",
        "slide_days_left_reported",
    ):
        if getattr(target, name) is None:
            setattr(target, name, getattr(source, name))
    for key, value in source.extra_status.items():
        target.extra_status.setdefault(key, value)
    for key, reading in source.readings.items():
        existing = target.readings.get(key)
        if existing is None:
            target.readings[key] = reading
            continue
        for name in (
            "curr", "avg", "trend", "critical_in", "status", "max_value",
        ):
            if getattr(existing, name) is None:
                setattr(existing, name, getattr(reading, name))
        if not existing.advises:
            existing.advises = reading.advises


def _merge_device_lists(
    devices: list[SeneyeDevice], others: list[SeneyeDevice]
) -> bool:
    """Merge another list into devices by ID. True if a device was added."""
    by_id = {device.device_id: device for device in devices}
    added = False
    for other in others:
        existing = by_id.get(other.device_id)
        if existing is None:
            devices.append(other)
            by_id[other.device_id] = other
            added = True
        else:
            _merge_device(existing, other)
    return added


def _missing_signature(
    devices: list[SeneyeDevice],
) -> tuple[tuple[str, tuple[str, ...]], ...]:
    return tuple(
        (device.device_id, _missing_fields(device))
        for device in devices
        if _missing_fields(device)
    )


def _payload_shape(payload: Any) -> dict[str, Any]:
    """TEMPORARY: field names Seneye sent, never values.

    Shows whether readings/status arrived and under what names,
    without putting tank data or credentials in diagnostics.
    Remove once owner testing proves readings.
    """
    if isinstance(payload, list):
        candidates = payload
    elif isinstance(payload, dict):
        wrapped = _get(payload, "devices", "data", "sud", "suds")
        if isinstance(wrapped, list):
            candidates = wrapped
        elif isinstance(wrapped, dict):
            candidates = [wrapped]
        else:
            candidates = [payload]
    else:
        return {"payload_type": type(payload).__name__}

    def keys(value: Any) -> list[str]:
        if not isinstance(value, dict):
            return []
        return sorted(str(key)[:64] for key in list(value)[:50])

    devices = []
    for raw in candidates[:20]:
        if not isinstance(raw, dict):
            devices.append({"device_type": type(raw).__name__})
            continue
        devices.append(
            {
                "keys": keys(raw),
                "status_keys": keys(_get(raw, "status", "state")),
                "exps_keys": keys(_get(raw, "exps", "experiments")),
            }
        )
    return {"payload_type": type(payload).__name__, "devices": devices}


class SeneyeClient:
    """Minimal async client for the Seneye cloud API.

    ``session`` is an aiohttp session (Home Assistant's shared one in
    production, a fake in tests). One GET per fetch when the
    primary list is complete; supplemental routes only fill
    missing fields (see module docstring).
    """

    def __init__(
        self,
        session: Any,
        email: str,
        password: str,
        timeout: float = 15,
    ) -> None:
        self._session = session
        self._email = email
        self._password = password
        self._timeout = timeout
        # ("v2"/"v1", "appsen"/"basic"/"query") once one has worked.
        self.attempt: tuple[str, str] | None = None
        # Supplemental-fetch learning (monotonic deadlines).
        # Unavailable route/device: do not retry as a supplement
        # for an hour. No-help is keyed by route (list) or
        # device (per-device fill) alone, NOT by the exact
        # missing-field signature: a signature that fluctuates
        # poll to poll (a reading curr flickering to None,
        # maintenance ends appearing) bypassed the cooldown
        # and hammered every route every poll. The trade-off
        # is bounded: a genuinely new missing field waits out
        # the hour for that route, while primary data stays
        # live and a route that does help is still used every
        # poll. Blocked: a supplemental 429/5xx/redirect/
        # network error stops all supplemental fetching for
        # an hour. None of this ever blocks primary fallback
        # discovery.
        self._supplement_unavailable_until: dict[
            tuple[str, str], float
        ] = {}
        self._supplement_no_help_until: dict[Any, float] = {}
        self._fill_unavailable_until: dict[str, float] = {}
        self._fill_no_help_until: dict[Any, float] = {}
        self._supplement_blocked_until = 0.0
        self._fill_offset = 0
        # Auth backoff: after every route rejects the login,
        # do not re-present the same credentials every poll
        # (three attempts a poll risks account lockout).
        # Exponential, capped at an hour; a successful fetch
        # resets it, and reauth/reconfigure builds a fresh
        # client, so a corrected password is never delayed.
        self._auth_failures = 0
        self._auth_blocked_until = 0.0
        # TEMPORARY diagnostics (2026-12-21, Kris's order): shape
        # of the last payload Seneye sent, field names only, no
        # values. Remove once owner testing proves readings.
        self.debug_shape: dict[str, Any] = {}
        # Built-in debug logger capture (coordinator-owned
        # toggle): raw payloads of the current fetch, only
        # collected while capture is on, redacted by the
        # logger before storage. Never credentials: request
        # headers/params are not captured, only answers.
        self.debug_capture_enabled = False
        self.debug_payloads: list[dict[str, Any]] = []
        # Login form the last write POST was answered on (or
        # last tried), for diagnostics: "appsen"/"basic"/"query".
        self.last_write_auth: str | None = None
        # HTTP method the last write used: "MAINTENANCE"/
        # "ACTIVATE", or "POST" for the method-override retry.
        self.last_write_method: str | None = None
        # Every form the last write tried, oldest first, as
        # "METHOD /path/{id}/... auth HTTPstatus" -- path
        # template only, never the device id or credentials.
        self.last_write_attempts: list[str] = []
        self.last_write_status: int | None = None
        # Field-name shape of the last write answer (names
        # and types only, never values), so diagnostics
        # show what Seneye actually answered with.
        self.last_write_payload_keys: list[str] = []

    @property
    def endpoint(self) -> str | None:
        """Which API version answered last (``v2``/``v1``)."""
        return self.attempt[0] if self.attempt else None

    @property
    def auth_method(self) -> str | None:
        """Which login method answered last (``appsen``/``basic``/``query``)."""
        return self.attempt[1] if self.attempt else None

    @property
    def connection_method(self) -> str | None:
        """Endpoint + auth as one label, for diagnostics."""
        if self.attempt is None:
            return None
        return f"{self.attempt[0]}-{self.attempt[1]}"

    def _scrub(self, text: str) -> str:
        return scrub_secrets(text, self._email, self._password)

    async def _async_read_json(self, response: Any) -> Any:
        """Read a capped JSON body; return None if it is not JSON."""
        headers = getattr(response, "headers", {}) or {}
        try:
            content_length = int(headers.get("Content-Length", ""))
        except (TypeError, ValueError):
            content_length = None
        if content_length is not None and content_length > MAX_RESPONSE_BYTES:
            raise SeneyeInvalidResponseError(
                "Seneye response was larger than the safety limit"
            )
        body = bytearray()
        content = getattr(response, "content", None)
        iter_chunked = getattr(content, "iter_chunked", None)
        if callable(iter_chunked):
            async for chunk in iter_chunked(64 * 1024):
                body.extend(chunk)
                if len(body) > MAX_RESPONSE_BYTES:
                    raise SeneyeInvalidResponseError(
                        "Seneye response was larger than the safety limit"
                    )
        elif callable(getattr(response, "read", None)):
            raw = await response.read()
            if len(raw) > MAX_RESPONSE_BYTES:
                raise SeneyeInvalidResponseError(
                    "Seneye response was larger than the safety limit"
                )
            body.extend(raw)
        else:  # Very small fakes/legacy sessions.
            return await response.json(content_type=None)
        try:
            return json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return None

    async def _async_get(
        self, endpoint: str, method: str, device_id: str | None = None
    ) -> tuple[int, Any]:
        """One GET with the given endpoint/auth. Returns (status, json).

        ``device_id`` selects the documented per-device v1 call.
        IncludeState=1 is always sent: without it Seneye returns
        bare devices with no readings and no status.
        """
        params: dict[str, str] | None = {"IncludeState": "1"}
        if endpoint == "v2":
            url = f"{API_BASE}/v2/sud"
        elif device_id is not None:
            url = f"{API_BASE}/v1/devices/{quote(device_id, safe='')}"
        else:
            url = f"{API_BASE}/v1/devices"
        if method == "appsen":
            headers = {"Accept": "application/seneye"}
        else:
            headers = {"Accept": "application/json"}
        if method in ("basic", "appsen"):
            token = base64.b64encode(
                f"{self._email}:{self._password}".encode()
            ).decode()
            scheme = "appsen" if method == "appsen" else "Basic"
            headers["Authorization"] = f"{scheme} {token}"
        else:
            params = {
                **(params or {}),
                "user": self._email,
                "pwd": self._password,
            }
        try:
            async with self._session.get(
                url,
                headers=headers,
                params=params,
                timeout=self._timeout,
                allow_redirects=False,
            ) as response:
                status = response.status
                if status != 200:
                    if self.debug_capture_enabled:
                        self.debug_payloads.append({
                            "endpoint": endpoint,
                            "auth_method": method,
                            "status": status,
                            "payload": None,
                        })
                    return status, None
                try:
                    payload = await self._async_read_json(response)
                except SeneyeInvalidResponseError:
                    raise
                except Exception:
                    payload = None
                if self.debug_capture_enabled:
                    self.debug_payloads.append({
                        "endpoint": endpoint,
                        "auth_method": method,
                        "status": status,
                        "per_device": device_id is not None,
                        "payload": payload,
                    })
                return status, payload
        except SeneyeInvalidResponseError:
            raise
        except Exception as err:  # aiohttp errors, timeouts, DNS, ...
            # from None: the raw cause can contain the query-auth
            # URL, and traceback logging must not print credentials.
            raise SeneyeConnectionError(
                self._scrub(f"Could not reach the Seneye cloud: {err}")
            ) from None

    def _cooldown_active(self, deadline: float) -> bool:
        return time.monotonic() < deadline

    def _set_cooldown(self, store: dict, key: Any) -> None:
        store[key] = time.monotonic() + SUPPLEMENT_COOLDOWN_SECONDS

    async def async_fetch_devices(self) -> list[SeneyeDevice]:
        """Fetch every device on the account, merged across routes.

        The remembered endpoint/auth is tried first as the
        primary list, then every other combination once if it
        now rejects, disappears, answers invalid data, or
        reports no devices. Persistent emptiness raises
        SeneyeNoDevicesError so polling backs off and entities
        go unavailable instead of reporting success.

        A primary list with missing expected fields is not the
        end state: the remaining list combinations and then the
        per-device call fill the gaps field-by-field by device
        ID, subject to the supplemental cooldowns. Fields still
        missing after that stay None (unknown), never invented.
        """
        if self.debug_capture_enabled:
            self.debug_payloads = []
        if self._cooldown_active(self._auth_blocked_until):
            # Same credentials were just rejected on every
            # route: answer from the backoff, no network.
            raise SeneyeAuthError(
                "Seneye rejected the account login; "
                "waiting before trying the same login again"
            )
        if self.attempt in ATTEMPTS:
            attempts = (self.attempt,) + tuple(
                attempt for attempt in ATTEMPTS if attempt != self.attempt
            )
        else:
            attempts = ATTEMPTS
        last_status: int | None = None
        saw_auth_rejection = False
        saw_empty = False
        last_invalid: SeneyeInvalidResponseError | None = None
        tried: set[tuple[str, str]] = set()
        devices: list[SeneyeDevice] | None = None
        primary: tuple[str, str] | None = None
        primary_payload: Any = None
        for endpoint, method in attempts:
            tried.add((endpoint, method))
            try:
                status, payload = await self._async_get(endpoint, method)
            except SeneyeInvalidResponseError as err:
                # Oversized body: do not try other credential forms
                # against an endpoint behaving this badly.
                raise err
            last_status = status
            label = f"{endpoint}-{method}"
            if status in (401, 403):
                saw_auth_rejection = True
                self._set_cooldown(
                    self._supplement_unavailable_until, (endpoint, method)
                )
                _LOGGER.debug(
                    "Seneye %s rejected (HTTP %s)", label, status
                )
                continue
            if status in (404, 405):
                self._set_cooldown(
                    self._supplement_unavailable_until, (endpoint, method)
                )
                _LOGGER.debug(
                    "Seneye %s not available (HTTP %s)", label, status
                )
                continue
            if status != 200:
                # Redirects/429/5xx/anything else: stop. Redirects
                # are disabled so credentials are never forwarded;
                # do not triple load on a struggling API.
                raise SeneyeConnectionError(
                    f"Seneye cloud answered HTTP {status}"
                )
            try:
                parsed = parse_devices(payload)
            except SeneyeInvalidResponseError as err:
                last_invalid = err
                self._set_cooldown(
                    self._supplement_unavailable_until, (endpoint, method)
                )
                _LOGGER.debug(
                    "Seneye %s answered unparseable data", label
                )
                continue
            if not parsed:
                saw_empty = True
                self._set_cooldown(
                    self._supplement_unavailable_until, (endpoint, method)
                )
                _LOGGER.debug("Seneye %s reported no devices", label)
                continue
            devices = parsed
            primary = (endpoint, method)
            primary_payload = payload
            break
        if devices is None or primary is None:
            # An auth rejection anywhere beats an empty list
            # elsewhere: wrong password must never read as a
            # zero-tank account.
            if saw_auth_rejection:
                self._auth_failures += 1
                backoff = min(
                    AUTH_BACKOFF_BASE_SECONDS
                    * (2 ** min(self._auth_failures - 1, 4)),
                    AUTH_BACKOFF_MAX_SECONDS,
                )
                self._auth_blocked_until = (
                    time.monotonic() + backoff
                )
                raise SeneyeAuthError(
                    "Seneye rejected the account login "
                    f"(HTTP {last_status})"
                )
            if saw_empty:
                raise SeneyeNoDevicesError(
                    "Seneye account reported no devices"
                )
            if last_invalid is not None:
                raise last_invalid
            raise SeneyeConnectionError(
                f"Seneye cloud answered HTTP {last_status}"
            )
        self._auth_failures = 0
        self._auth_blocked_until = 0.0
        if self.attempt != primary:
            self.attempt = primary
            _LOGGER.debug(
                "Seneye connection method: %s-%s", primary[0], primary[1]
            )
        # TEMPORARY diagnostics: names only, see debug_shape.
        self.debug_shape = {
            "connection_method": f"{primary[0]}-{primary[1]}",
            "list": _payload_shape(primary_payload),
            "supplements": [],
            "fills": [],
        }
        # The v1 auth for per-device fill: the primary's when
        # the primary was v1, else the first supplemental v1
        # auth that answered (basic before query, so credentials
        # stay out of the URL when basic works), else basic.
        v1_method = primary[1] if primary[0] == "v1" else None
        if _missing_signature(devices):
            v1_method = await self._async_supplement_lists(
                devices, tried, v1_method
            )
        if _missing_signature(devices):
            await self._async_fill_devices(devices, v1_method or "basic")
        _LOGGER.debug(
            "Seneye poll ok via %s-%s: %d device(s), "
            "readings per device: %s, missing fields: %s",
            primary[0],
            primary[1],
            len(devices),
            ", ".join(str(len(device.readings)) for device in devices)
            or "none",
            ", ".join(
                f"{device_id}:{'/'.join(fields)}"
                for device_id, fields in _missing_signature(devices)
            )
            or "none",
        )
        return devices

    async def _async_supplement_lists(
        self,
        devices: list[SeneyeDevice],
        tried: set[tuple[str, str]],
        v1_method: str | None,
    ) -> str | None:
        """Merge the other list routes into devices, by device ID.

        Returns the v1 auth for per-device fill. A supplemental
        failure never fails the poll: the primary data is real,
        the missing fields stay unknown.
        """
        for endpoint, method in ATTEMPTS:
            if not _missing_signature(devices):
                break
            if (endpoint, method) in tried:
                continue
            if self._cooldown_active(self._supplement_blocked_until):
                break
            if self._cooldown_active(
                self._supplement_unavailable_until.get(
                    (endpoint, method), 0.0
                )
            ):
                continue
            signature = _missing_signature(devices)
            no_help_key = (endpoint, method)
            if self._cooldown_active(
                self._supplement_no_help_until.get(no_help_key, 0.0)
            ):
                continue
            label = f"{endpoint}-{method}"
            try:
                status, payload = await self._async_get(endpoint, method)
            except (SeneyeConnectionError, SeneyeInvalidResponseError):
                # Network error or oversized body on a supplement:
                # stop supplemental fetching, keep primary data.
                self._supplement_blocked_until = (
                    time.monotonic() + SUPPLEMENT_COOLDOWN_SECONDS
                )
                _LOGGER.debug(
                    "Seneye supplemental %s failed; keeping primary data",
                    label,
                )
                break
            if status in (401, 403, 404, 405):
                self._set_cooldown(
                    self._supplement_unavailable_until, (endpoint, method)
                )
                _LOGGER.debug(
                    "Seneye supplemental %s unavailable (HTTP %s)",
                    label,
                    status,
                )
                continue
            if status != 200:
                # 429/5xx/redirect: rate limit or outage. Stop all
                # supplemental fetching for the cooldown; do not
                # hammer the other routes or per-device calls.
                self._supplement_blocked_until = (
                    time.monotonic() + SUPPLEMENT_COOLDOWN_SECONDS
                )
                _LOGGER.debug(
                    "Seneye supplemental %s answered HTTP %s; "
                    "supplemental fetching paused",
                    label,
                    status,
                )
                break
            try:
                others = parse_devices(payload)
            except SeneyeInvalidResponseError:
                self._set_cooldown(
                    self._supplement_unavailable_until, (endpoint, method)
                )
                continue
            if not others:
                self._set_cooldown(
                    self._supplement_unavailable_until, (endpoint, method)
                )
                continue
            # TEMPORARY diagnostics: names only.
            self.debug_shape.setdefault("supplements", []).append(
                {"connection_method": label, "shape": _payload_shape(payload)}
            )
            if endpoint == "v1" and v1_method is None:
                v1_method = method
            missing_before = sum(
                len(fields) for _device_id, fields in signature
            )
            added = _merge_device_lists(devices, others)
            missing_after = sum(
                len(fields)
                for _device_id, fields in _missing_signature(devices)
            )
            if added or missing_after < missing_before:
                # This route carries real fields the primary
                # lacks: use it again next poll.
                self._supplement_no_help_until.pop(no_help_key, None)
                self._supplement_unavailable_until.pop(
                    (endpoint, method), None
                )
            else:
                self._set_cooldown(
                    self._supplement_no_help_until, no_help_key
                )
        return v1_method

    async def _async_fill_devices(
        self, devices: list[SeneyeDevice], fill_method: str
    ) -> None:
        """Fill still-missing fields from the per-device call.

        ``GET /v1/devices/{id}?IncludeState=1`` for each device
        with missing expected fields, merged field-by-field.
        Only an answer carrying that exact device ID is merged;
        another tank's readings are never attached. A failed
        fill keeps the device as known; the poll already
        succeeded on the list routes.
        """
        if self._cooldown_active(self._supplement_blocked_until):
            return
        # Cap per-device fills per poll (rate limit): at most
        # 5, rotating so later tanks are not starved forever.
        ordered = list(devices)
        if len(ordered) > 5:
            offset = self._fill_offset % len(ordered)
            ordered = ordered[offset:] + ordered[:offset]
            self._fill_offset = offset + 5
            ordered = ordered[:5]
        for device in ordered:
            missing = _missing_fields(device)
            if not missing:
                continue
            if self._cooldown_active(
                self._fill_unavailable_until.get(device.device_id, 0.0)
            ):
                continue
            no_help_key = device.device_id
            if self._cooldown_active(
                self._fill_no_help_until.get(no_help_key, 0.0)
            ):
                continue
            try:
                status, payload = await self._async_get(
                    "v1", fill_method, device_id=device.device_id
                )
            except (SeneyeConnectionError, SeneyeInvalidResponseError):
                self._supplement_blocked_until = (
                    time.monotonic() + SUPPLEMENT_COOLDOWN_SECONDS
                )
                _LOGGER.debug(
                    "Seneye per-device fill failed; keeping list data"
                )
                return
            # TEMPORARY diagnostics: names only.
            self.debug_shape.setdefault("fills", []).append(
                {
                    "http_status": status,
                    "shape": _payload_shape(payload),
                }
            )
            if status in (401, 403):
                # Auth rejected: every fill would fail the same
                # way. Stop and pause supplemental fetching.
                self._supplement_blocked_until = (
                    time.monotonic() + SUPPLEMENT_COOLDOWN_SECONDS
                )
                _LOGGER.debug(
                    "Seneye per-device fill rejected (HTTP %s)", status
                )
                return
            if status != 200 and status not in (404, 405):
                # 429/5xx/redirect: stop filling other devices too.
                self._supplement_blocked_until = (
                    time.monotonic() + SUPPLEMENT_COOLDOWN_SECONDS
                )
                _LOGGER.debug(
                    "Seneye per-device fill answered HTTP %s; "
                    "supplemental fetching paused",
                    status,
                )
                return
            if status != 200:
                self._set_cooldown(
                    self._fill_unavailable_until, device.device_id
                )
                continue
            try:
                candidates = parse_devices(payload)
            except SeneyeInvalidResponseError:
                self._set_cooldown(
                    self._fill_unavailable_until, device.device_id
                )
                continue
            match = next(
                (
                    candidate
                    for candidate in candidates
                    if candidate.device_id == device.device_id
                ),
                None,
            )
            if match is None:
                # ID mismatch (or empty): never attach another
                # tank's readings to this device.
                self._set_cooldown(
                    self._fill_no_help_until, no_help_key
                )
                _LOGGER.debug(
                    "Seneye per-device fill answered a different "
                    "device; ignoring it"
                )
                continue
            _merge_device(device, match)
            if len(_missing_fields(device)) < len(missing):
                self._fill_no_help_until.pop(no_help_key, None)
                self._fill_unavailable_until.pop(device.device_id, None)
            else:
                self._set_cooldown(
                    self._fill_no_help_until, no_help_key
                )

    async def _async_write_v2(
        self, method: str, v2_path: str, v1_path: str,
        body: dict[str, Any] | None,
        app_method: str | None = None,
    ) -> tuple[int, Any]:
        """One write, custom HTTP method, app login form first.

        Seneye's writes are custom methods (``MAINTENANCE`` /
        ``ACTIVATE``; the API ``Allow`` header lists them, not
        POST), with ``Authorization: appsen
        <base64(email:password)>`` and ``Accept:
        application/seneye`` (APK ``initClient``), exactly as
        the app sends them. Only a rejection that means the
        write did not land -- 401/403 (login form) or 405
        (method) -- falls back, so even the maintenance
        toggle can safely be re-sent. Fallback order: v2
        login/header variants (app-style User-Agent /
        X-Requested-With headers, lower-cased email, JSON vs
        seneye Accept, an MD5-hashed-password token,
        basic/query schemes, override POST last). Reporter
        2027-01-02 diagnostics: all ten v0.5.59 variants
        answered HTTP 403 while v1 basic polling worked, so
        the app must differ in headers or token form; the
        two new variants are unproven until a reporter
        account answers one of them, and diagnostics list
        every attempt either way. The v1 device path is never tried: it is a
        catch-all read route whose HTTP 200 never landed a
        write (reporter 2027-01-02). Any other status
        is returned at once: a 400/406/429 answer is the
        server judging the request, and re-sending could
        double-apply a slide activation. The slide code in
        ``body`` is never logged or echoed, and attempt
        records carry the path template, never the device
        id. Returns (status, parsed json).
        """
        def token_for(email: str) -> str:
            return base64.b64encode(
                f"{email}:{self._password}".encode()
            ).decode()
        token = token_for(self._email)
        lower_token = token_for(self._email.strip().lower())
        md5_token = base64.b64encode(
            f"{self._email}:"
            f"{hashlib.md5(self._password.encode()).hexdigest()}"
            .encode()
        ).decode()
        def auth_headers(scheme: str, tok: str, accept: str):
            return {"Accept": accept,
                    "Authorization": f"{scheme} {tok}"}
        query_params = {"user": self._email,
                        "pwd": self._password}
        def template(path: str) -> str:
            return re.sub(r"/(sud|devices)/[^/]+",
                          r"/\1/{id}", path)
        # v2 only: the v1 device path is a catch-all read
        # route whose 200 never landed a write (reporter
        # 2027-01-02, app showed no maintenance icon).
        app_headers = {
            **auth_headers("appsen", token,
                           "application/seneye"),
            "User-Agent": "Seneye - Home Assistant - "
                          "Android - App 2.1.2"}
        attempts = [
            (app_method or method, "appsen-uwp",
             app_headers, None, None, v2_path),
            (method, "appsen",
             auth_headers("appsen", token,
                          "application/seneye"),
             None, None, v2_path),
            (method, "appsen-app",
             {**auth_headers("appsen", token,
                             "application/seneye"),
              "User-Agent": "Seneye - Home Assistant - "
                            "Android - App 2.1.2",
              "X-Requested-With": "com.seneye.live",
              "Accept-Language": "en"},
             None, None, v2_path),
            (method, "appsen-lower",
             auth_headers("appsen", lower_token,
                          "application/seneye"),
             None, None, v2_path),
            (method, "appsen-json",
             auth_headers("appsen", token,
                          "application/json"),
             None, None, v2_path),
            (method, "appsen-md5",
             auth_headers("appsen", md5_token,
                          "application/seneye"),
             None, None, v2_path),
            (method, "basic-seneye",
             auth_headers("Basic", token,
                          "application/seneye"),
             None, None, v2_path),
            (method, "basic",
             auth_headers("Basic", token,
                          "application/json"),
             None, None, v2_path),
            (method, "query-seneye",
             {"Accept": "application/seneye"},
             query_params, None, v2_path),
            (method, "query", {"Accept": "application/json"},
             query_params, None, v2_path),
            ("POST", "appsen",
             auth_headers("appsen", token,
                          "application/seneye"),
             None, method, v2_path),
        ]
        self.last_write_attempts = []
        status = 0
        payload: Any = None
        for http_method, auth, headers, params, override, path \
                in attempts:
            self.last_write_auth = auth
            self.last_write_method = http_method
            headers = dict(headers)
            if override:
                headers["X-HTTP-Method-Override"] = override
            kwargs: dict[str, Any] = {}
            if params is not None:
                kwargs["params"] = params
            if body is not None:
                headers["Content-Type"] = "application/json"
                kwargs["data"] = json.dumps(body).encode()
            try:
                async with self._session.request(
                    http_method,
                    f"{API_BASE}{path}",
                    headers=headers,
                    timeout=self._timeout,
                    allow_redirects=False,
                    **kwargs,
                ) as response:
                    status = response.status
                    try:
                        payload = await self._async_read_json(response)
                    except Exception:
                        payload = None
            except Exception as err:
                self.last_write_attempts.append(
                    f"{http_method} {template(path)} {auth} "
                    "connection-error")
                raise SeneyeConnectionError(
                    self._scrub(
                        f"Could not reach the Seneye cloud: {err}")
                ) from None
            self.last_write_status = status
            self.last_write_payload_keys = _write_payload_shape(payload)
            self.last_write_attempts.append(
                f"{http_method} {template(path)} {auth} "
                f"HTTP {status}")
            if status not in (401, 403, 405):
                return status, payload
            _LOGGER.debug(
                "Seneye write %s %s/%s rejected (HTTP %s); "
                "trying the next form", http_method,
                template(path), auth, status)
        return status, payload

    @staticmethod
    def _clean_device_id(device_id: object) -> str:
        cleaned = _clean_text(device_id, max_length=64)
        if cleaned is None:
            raise SeneyeWriteError("Seneye device id is missing")
        return quote(cleaned, safe="")

    async def async_activate_slide(
        self, device_id: str, code: str
    ) -> SlideActivation:
        """Activate a new slide on one device (app: POST slide).

        ``code`` is the code from the slide packet, typed by the
        user. It is sent once, never stored or logged here.
        """
        cleaned_code = code.strip() if isinstance(code, str) else ""
        if (
            not cleaned_code
            or len(cleaned_code) > 128
            or any(ord(char) < 32 for char in cleaned_code)
        ):
            raise SeneyeWriteError("Enter the code from the slide packet")
        cleaned_id = self._clean_device_id(device_id)
        status, payload = await self._async_write_v2(
            "ACTIVATE",
            f"/v2/sud/{cleaned_id}/slide",
            f"/v1/devices/{cleaned_id}/slide",
            {"serial": cleaned_code},
            app_method="POST",
        )
        if status in (200, 201, 204):
            result = SlideActivation()
            if isinstance(payload, dict):
                result.slide_serial = _clean_text(
                    _get(payload, "code", "serial", "slide_serial")
                )
                result.slide_expires = _to_datetime(
                    _get(payload, "expires", "slide_expires", "expiry")
                )
            _LOGGER.debug("Seneye slide activation accepted")
            return result
        messages = {
            400: "Slide activation code not recognised",
            401: "Seneye rejected the slide activation login "
                 "on every login form (HTTP 401); readings "
                 "polling fine means the password itself is "
                 "not the problem",
            403: "Seneye rejected the slide activation login "
                 "on every login form (HTTP 403); readings "
                 "polling fine means the password itself is "
                 "not the problem",
            405: "This Seneye device does not exist",
            406: (
                "Slide code already registered; email "
                "support@seneye.com before using another slide"
            ),
            429: "Seneye slide service is not available now; try again later",
        }
        raise SeneyeWriteError(
            messages.get(
                status,
                f"Seneye slide activation failed (HTTP {status})",
            ),
            status=status,
        )

    async def async_toggle_maintenance(
        self, device_id: str
    ) -> MaintenanceState:
        """Toggle maintenance mode on one device (app: DELETE, no body).

        The server flips the current state; there is no
        set-to-value call. Callers check the known state first and
        only send when a change is wanted.
        """
        cleaned_id = self._clean_device_id(device_id)
        status, payload = await self._async_write_v2(
            "MAINTENANCE",
            f"/v2/sud/{cleaned_id}/maintenance",
            f"/v1/devices/{cleaned_id}/maintenance",
            None, app_method="DELETE")
        if status in (200, 201, 204):
            # Accepted on the v2 route: the toggle landed.
            # The answer may carry the new state in any of
            # the known shapes; when it carries none, that
            # is still a landed write, not a failure --
            # return it unreported and let the coordinator
            # derive and label the shown state.
            active, ends = _parse_maintenance_answer(payload)
            if active is None:
                _LOGGER.debug(
                    "Seneye maintenance toggle accepted "
                    "(HTTP %s) without a reported state; "
                    "answer shape %s", status,
                    self.last_write_payload_keys)
                return MaintenanceState(
                    active=None, ends=ends, reported=False)
            _LOGGER.debug(
                "Seneye maintenance now %s", "on" if active else "off"
            )
            return MaintenanceState(active=active, ends=ends)
        if status in (401, 403):
            raise SeneyeWriteError(
                "Seneye rejected the maintenance change on "
                f"every login form (HTTP {status}); readings "
                "polling fine means the password itself is "
                "not the problem, so no re-authentication is "
                "needed",
                status=status,
            )
        raise SeneyeWriteError(
            f"Seneye maintenance change failed (HTTP {status})",
            status=status,
        )
