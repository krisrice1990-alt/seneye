"""Seneye cloud API client and payload parsing.

Pure module: no Home Assistant imports, so parsing, endpoint/auth
fallback, and credential scrubbing are unit-testable offline.

Write endpoints (the two controls the Seneye app has):

- ``POST /v2/sud/{device_id}/slide`` with JSON ``{"serial": code}``
  activates a new slide. The app answers 400 (code not
  recognised), 405 (device does not exist), 406 (code already
  registered), or 429 (service not available).
- ``POST /v2/sud/{device_id}/maintenance`` with no body toggles
  maintenance mode (alerts suppressed for 3 hours or until turned
  off). There is no set-to-value call in the app: the server flips
  the current state and answers ``{"a": active, "e": ends}``, so
  callers must only post when a change is actually wanted.

Both write calls use the app's exact headers, found by inspecting
the APK (``APICaller.initClient``): ``Authorization: appsen
<base64(email:password)>`` and ``Accept: application/seneye``.
That is not HTTP basic auth, whatever the read endpoints accept.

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

If a listed device still has no readings, the documented
per-device call ``GET /v1/devices/{id}?IncludeState=1`` is made
for that device and its readings/status replace the bare entry.

Whichever combination first returns devices is remembered, so
steady-state polling is one request per poll. If the remembered
combination later fails, the remaining combinations are retried
once in the same fetch. Fallback happens on an auth rejection
(401/403), a missing endpoint (404/405), an unparseable answer, or
an empty device list (a newer endpoint answering empty must not
hide devices the older one can see). If every answering endpoint
says the account has no devices, that is a failure, not a
successful empty poll. Network errors, redirects, oversized
bodies, and HTTP 429/5xx do not fall back: hammering a
rate-limited API three ways during an outage helps nobody.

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
# is expired or wrong those readings stop being recorded.
SLIDE_READINGS = ("ph", "nh3")

# (endpoint, auth) combinations in fallback order.
ATTEMPTS = (("v2", "appsen"), ("v1", "basic"), ("v1", "query"))

# A device list for a handful of tanks is a few KiB. Cap the body
# before JSON parsing so a broken/hostile endpoint cannot make HA
# buffer an unbounded response.
MAX_RESPONSE_BYTES = 1_000_000
MAX_DEVICES = 100

# Readings are recorded every 30 minutes. After two hours without a
# new experiment, the last values are stale even if the cloud still
# reports the monitor as connected.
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
}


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


@dataclass
class MaintenanceState:
    """Result of toggling maintenance, as the app reports it."""

    active: bool
    ends: datetime | None = None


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
    lowered = {str(key).lower(): value for key, value in raw.items()}
    for name in names:
        if name.lower() in lowered:
            return lowered[name.lower()]
    return None


def _to_float(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, str) and not value.strip():
        return None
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


def _to_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and math.isfinite(value):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes")
    return False


def _to_bool_or_none(value: Any) -> bool | None:
    if value is None:
        return None
    return _to_bool(value)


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
    return text[:max_length]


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
    disconnected: bool = False
    out_of_water: bool = False
    wrong_slide: bool = False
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
    def status_text(self) -> str:
        """Matches the community YAML status sensor wording."""
        return "Disconnected" if self.disconnected else "Connected"

    def slide_expired(self, now: datetime | None = None) -> bool:
        if self.slide_expires is not None:
            return self.slide_expires <= (now or datetime.now(timezone.utc))
        # With no expiry timestamp, a reported zero means no slide
        # life remains; do not keep trusting pH/NH3.
        return (
            self.slide_days_left_reported is not None
            and self.slide_days_left_reported <= 0
        )

    def slide_problem(self, now: datetime | None = None) -> bool:
        """True when pH/NH3 cannot be trusted (expired or wrong slide)."""
        return self.wrong_slide or self.slide_expired(now)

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

    def reading_age(self, now: datetime | None = None) -> timedelta | None:
        if self.last_experiment is None:
            return None
        return (now or datetime.now(timezone.utc)) - self.last_experiment

    def is_stale(self, now: datetime | None = None) -> bool:
        age = self.reading_age(now)
        if age is None:
            return False
        # A timestamp far in the future is corrupt/skewed, not fresh.
        return age > STALE_AFTER or age < -timedelta(minutes=15)


def _reading_value(key: str, value: Any) -> float | None:
    number = _to_float(value)
    if number is None:
        return None
    bounds = READING_RANGES.get(key)
    if bounds is None:
        # A reading this integration has no range for: keep the
        # finite number Seneye reported instead of dropping it.
        return number
    minimum, maximum = bounds
    return number if minimum <= number <= maximum else None


def _clean_advises(raw: Any) -> tuple[Any, ...]:
    """Bound advises to a few short scalar attributes."""
    if not isinstance(raw, list):
        return ()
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
    exps = _get(raw, "exps", "experiments")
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
    for raw_key in sorted(exps, key=lambda name: str(name).lower()):
        key = str(raw_key).strip().lower()
        if (
            key in readings
            or not key
            or len(key) > 64
            or not all(char.isalnum() or char in "_-" for char in key)
            or len(readings) >= 50
        ):
            continue
        reading = _parse_reading(key, exps[raw_key])
        if reading is not None and reading.curr is not None:
            readings[key] = reading
    # Maintenance state shapes: {"maintenance": {"is_active":..,
    # "ends":..}} (assumed v2), the toggle answer's {"a":..,"e":..},
    # a bare bool/number/string, the same nested in status/state,
    # or flat maintenance_active-style fields. A payload with
    # none of these (e.g. the v1 list) leaves it unknown (None)
    # — never guessed.
    maintenance = _get(raw, "maintenance")
    if maintenance is None:
        maintenance = _get(status, "maintenance")
    maintenance_active = None
    maintenance_ends = None
    if isinstance(maintenance, dict):
        maintenance_active = _to_bool_or_none(
            _get(
                maintenance,
                "is_active", "active", "isactive", "a", "on",
            )
        )
        maintenance_ends = _to_datetime(
            _get(maintenance, "ends", "end", "expires", "until", "e")
        )
    elif maintenance is not None:
        maintenance_active = _to_bool_or_none(maintenance)
    if maintenance_active is None:
        maintenance_active = _to_bool_or_none(
            _get(
                raw,
                "maintenance_active", "maintenanceactive",
                "is_maintenance", "in_maintenance",
            )
        )
    if maintenance_active is None:
        maintenance_active = _to_bool_or_none(
            _get(status, "maintenance_active", "is_maintenance")
        )
    if maintenance_ends is None:
        maintenance_ends = _to_datetime(
            _get(raw, "maintenance_ends", "maintenance_until")
        )
    slide_days_raw = _get(status, "slide_days_left", "slidedaysleft")
    if slide_days_raw is None:
        slide_days_raw = _get(raw, "slide_days_left", "slidedaysleft")
    known_status = {
        "disconnected", "out_of_water", "wrong_slide", "slide_serial",
        "slide_expires", "last_experiment", "last_reading",
        "slide_days_left", "slidedaysleft",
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
        description=_clean_text(_get(raw, "description", "name"))
        or "Seneye",
        type_code=_clean_text(_get(raw, "type"), max_length=16) or "",
        disconnected=_to_bool(_get(status, "disconnected")),
        out_of_water=_to_bool(_get(status, "out_of_water")),
        wrong_slide=_to_bool(_get(status, "wrong_slide")),
        slide_serial=_clean_text(_get(status, "slide_serial")),
        slide_expires=_to_datetime(_get(status, "slide_expires")),
        last_experiment=_to_datetime(
            _get(status, "last_experiment", "last_reading")
        ),
        readings=readings,
        source=_clean_text(_get(raw, "source")),
        maintenance_active=maintenance_active,
        maintenance_ends=maintenance_ends,
        slide_days_left_reported=_bounded_int(slide_days_raw, 0, 3650),
        extra_status=extra_status,
    )


def parse_devices(payload: Any) -> list[SeneyeDevice]:
    """Parse a device-list payload in any shape seen in the wild.

    Accepts the documented list, a single device dict, or a dict
    wrapping the list under a ``devices``/``data``/``sud`` key.
    Raises SeneyeInvalidResponseError for malformed or duplicate
    devices rather than silently dropping/overwriting a tank. An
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
        raise SeneyeInvalidResponseError(
            "Seneye response contained too many devices"
        )
    devices = [_parse_device(raw) for raw in candidates]
    seen: set[str] = set()
    for device in devices:
        if device.device_id in seen:
            raise SeneyeInvalidResponseError(
                "Seneye response contained a duplicate device id"
            )
        seen.add(device.device_id)
    return devices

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
    production, a fake in tests). One GET per fetch in steady state,
    for all devices.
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
        # TEMPORARY diagnostics (2026-12-21, Kris's order): shape
        # of the last payload Seneye sent, field names only, no
        # values. Remove once owner testing proves readings.
        self.debug_shape: dict[str, Any] = {}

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
                    return status, None
                try:
                    payload = await self._async_read_json(response)
                except SeneyeInvalidResponseError:
                    raise
                except Exception:
                    payload = None
                return status, payload
        except SeneyeInvalidResponseError:
            raise
        except Exception as err:  # aiohttp errors, timeouts, DNS, ...
            # from None: the raw cause can contain the query-auth
            # URL, and traceback logging must not print credentials.
            raise SeneyeConnectionError(
                self._scrub(f"Could not reach the Seneye cloud: {err}")
            ) from None

    async def async_fetch_devices(self) -> list[SeneyeDevice]:
        """Fetch every device on the account.

        The remembered endpoint/auth is tried first, then every
        other combination once if it now rejects, disappears,
        answers invalid data, or reports no devices. Persistent
        emptiness raises SeneyeNoDevicesError so polling backs off
        and entities go unavailable instead of reporting success.
        """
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
        for endpoint, method in attempts:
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
                _LOGGER.debug(
                    "Seneye %s rejected (HTTP %s)", label, status
                )
                continue
            if status in (404, 405):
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
                devices = parse_devices(payload)
            except SeneyeInvalidResponseError as err:
                last_invalid = err
                _LOGGER.debug(
                    "Seneye %s answered unparseable data", label
                )
                continue
            if not devices:
                saw_empty = True
                _LOGGER.debug("Seneye %s reported no devices", label)
                continue
            if self.attempt != (endpoint, method):
                self.attempt = (endpoint, method)
                _LOGGER.debug("Seneye connection method: %s", label)
            # TEMPORARY diagnostics: names only, see debug_shape.
            self.debug_shape = {
                "connection_method": label,
                "list": _payload_shape(payload),
                "fills": [],
            }
            devices = await self._async_fill_readings(
                devices, endpoint, method
            )
            _LOGGER.debug(
                "Seneye poll ok via %s: %d device(s), "
                "readings per device: %s",
                label,
                len(devices),
                ", ".join(str(len(device.readings)) for device in devices)
                or "none",
            )
            return devices
        if saw_empty:
            raise SeneyeNoDevicesError(
                "Seneye account reported no devices"
            )
        if saw_auth_rejection:
            raise SeneyeAuthError(
                f"Seneye rejected the account login (HTTP {last_status})"
            )
        if last_invalid is not None:
            raise last_invalid
        raise SeneyeConnectionError(
            f"Seneye cloud answered HTTP {last_status}"
        )

    async def _async_fill_readings(
        self,
        devices: list[SeneyeDevice],
        endpoint: str,
        method: str,
    ) -> list[SeneyeDevice]:
        """Fill bare devices from the documented per-device call.

        A list answer can carry devices with no readings and no
        status. For each such device, ``GET
        /v1/devices/{id}?IncludeState=1`` is the documented way
        to get its state and experiments. A failed fill keeps the
        bare device; the poll itself already succeeded.
        """
        if all(device.readings for device in devices):
            return devices
        fill_method = method if endpoint == "v1" else "basic"
        filled: list[SeneyeDevice] = []
        for device in devices:
            if device.readings:
                filled.append(device)
                continue
            try:
                status, payload = await self._async_get(
                    "v1", fill_method, device_id=device.device_id
                )
                # TEMPORARY diagnostics: names only.
                self.debug_shape.setdefault("fills", []).append(
                    {
                        "http_status": status,
                        "shape": _payload_shape(payload),
                    }
                )
                if status != 200:
                    raise SeneyeInvalidResponseError(
                        f"per-device call answered HTTP {status}"
                    )
                candidates = parse_devices(payload)
            except Exception:
                _LOGGER.debug(
                    "Seneye per-device fill failed for one device; "
                    "keeping the bare entry"
                )
                filled.append(device)
                continue
            match = next(
                (
                    candidate
                    for candidate in candidates
                    if candidate.device_id == device.device_id
                ),
                candidates[0] if len(candidates) == 1 else None,
            )
            if match is not None and match.readings:
                # Keep list-only fields the per-device answer may
                # not carry.
                if match.maintenance_active is None:
                    match.maintenance_active = device.maintenance_active
                    match.maintenance_ends = device.maintenance_ends
                filled.append(match)
            else:
                filled.append(device)
        return filled

    async def _async_post_v2(
        self, path: str, body: dict[str, Any] | None
    ) -> tuple[int, Any]:
        """One write POST exactly as the Seneye app sends it.

        ``Authorization: appsen <base64(email:password)>`` and
        ``Accept: application/seneye`` (APK ``initClient``). The
        slide code in ``body`` is never logged or echoed in errors.
        Returns (status, parsed json or None).
        """
        token = base64.b64encode(
            f"{self._email}:{self._password}".encode()
        ).decode()
        headers = {
            "Accept": "application/seneye",
            "Authorization": f"appsen {token}",
        }
        kwargs: dict[str, Any] = {}
        if body is not None:
            headers["Content-Type"] = "application/json"
            kwargs["data"] = json.dumps(body).encode()
        try:
            async with self._session.post(
                f"{API_BASE}{path}",
                headers=headers,
                timeout=self._timeout,
                allow_redirects=False,
                **kwargs,
            ) as response:
                status = response.status
                try:
                    payload = await self._async_read_json(response)
                except SeneyeInvalidResponseError:
                    payload = None
                except Exception:
                    payload = None
                return status, payload
        except Exception as err:
            raise SeneyeConnectionError(
                self._scrub(f"Could not reach the Seneye cloud: {err}")
            ) from None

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
        path = f"/v2/sud/{self._clean_device_id(device_id)}/slide"
        status, payload = await self._async_post_v2(
            path, {"serial": cleaned_code}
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
            401: "Seneye rejected the account login",
            403: "Seneye rejected the account login",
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
        """Toggle maintenance mode on one device (app: POST, no body).

        The server flips the current state; there is no
        set-to-value call. Callers check the known state first and
        only post when a change is wanted.
        """
        path = f"/v2/sud/{self._clean_device_id(device_id)}/maintenance"
        status, payload = await self._async_post_v2(path, None)
        if status in (200, 201, 204):
            active: bool | None = None
            ends: datetime | None = None
            if isinstance(payload, dict):
                active = _to_bool_or_none(
                    _get(payload, "a", "active", "is_active", "isactive")
                )
                ends = _to_datetime(
                    _get(payload, "e", "ends", "end", "expires", "until")
                )
            if active is None:
                raise SeneyeWriteError(
                    "Seneye answered the maintenance change without "
                    "the new state; check the next poll",
                    status=status,
                )
            _LOGGER.debug(
                "Seneye maintenance now %s", "on" if active else "off"
            )
            return MaintenanceState(active=active, ends=ends)
        if status in (401, 403):
            raise SeneyeWriteError(
                "Seneye rejected the account login", status=status
            )
        raise SeneyeWriteError(
            f"Seneye maintenance change failed (HTTP {status})",
            status=status,
        )
