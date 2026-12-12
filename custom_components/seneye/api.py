"""Seneye cloud API client and payload parsing.

Pure module: no Home Assistant imports, so parsing, endpoint/auth
fallback, and credential scrubbing are unit-testable offline.

Endpoints, in the order tried:

1. ``GET https://api.seneye.com/v2/sud?IncludeState=1`` with HTTP
   basic auth. This is what the Seneye V2 Android app (2.1.2,
   ``com.seneye.live``) uses, found by inspecting the APK: basic
   auth header, ``/v2/sud`` device list, device model with
   ``State``/``Exps``/``Maintenance``.
2. ``GET https://api.seneye.com/v1/devices`` with basic auth — the
   documented device list (https://api.seneye.com/), which the
   community YAML package uses.
3. ``GET /v1/devices`` with ``user``/``pwd`` query parameters — the
   older documented login from the forum thread / Node-RED flow.

Whichever combination first returns devices is remembered, so
steady-state polling is one request per poll. Fallback happens on
an auth rejection (401/403), a missing endpoint (404/405), an
unparseable answer, or an empty device list (a newer endpoint
answering empty must not hide devices the older one can see).
Network errors and HTTP 429/5xx do not fall back: hammering a
rate-limited API three ways during an outage helps nobody.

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
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

_LOGGER = logging.getLogger(__name__)

API_BASE = "https://api.seneye.com"

DEVICE_MODELS = {"1": "Seneye Home", "2": "Seneye Pond", "3": "Seneye Reef"}

# Reading keys the API may return under "exps". Only readings present
# in a device's payload get entities.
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
ATTEMPTS = (("v2", "basic"), ("v1", "basic"), ("v1", "query"))


class SeneyeError(Exception):
    """Base class for Seneye errors."""


class SeneyeConnectionError(SeneyeError):
    """The Seneye cloud could not be reached."""


class SeneyeAuthError(SeneyeError):
    """The account email/password was rejected."""


class SeneyeInvalidResponseError(SeneyeError):
    """Something answered, but it was not Seneye device data."""


def account_unique_id(email: str) -> str:
    """Stable, non-reversible ID for an account email."""
    return hashlib.sha256(email.strip().lower().encode()).hexdigest()



def scrub_secrets(
    text: str,
    email: str | None = None,
    password: str | None = None,
) -> str:
    """Remove credentials from text destined for logs/diagnostics.

    Strips the exact email/password when known, plus any
    ``user=``, ``pwd=``, or ``password=`` URL parameters and
    basic-auth headers, so a URL or error message can be shared
    as-is.
    """
    scrubbed = text
    for value in (password, email):
        if value:
            scrubbed = scrubbed.replace(value, "**REDACTED**")
    scrubbed = re.sub(
        r"([?&](?:user|pwd|password)=)[^&\s\"']+",
        r"\1**REDACTED**",
        scrubbed,
        flags=re.IGNORECASE,
    )
    scrubbed = re.sub(
        r"(Authorization:\s*Basic\s+)[A-Za-z0-9+/=]+",
        r"\1**REDACTED**",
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
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _to_int(value: Any) -> int | None:
    number = _to_float(value)
    return int(number) if number is not None else None


def _to_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes")
    return False


def _to_bool_or_none(value: Any) -> bool | None:
    if value is None:
        return None
    return _to_bool(value)


def _to_datetime(value: Any) -> datetime | None:
    """Epoch seconds (or an ISO string) to an aware datetime."""
    epoch = _to_float(value)
    if epoch is not None:
        if epoch <= 0:
            return None
        # Milliseconds since epoch, just in case a variant sends them.
        if epoch > 10_000_000_000:
            epoch /= 1000
        return datetime.fromtimestamp(epoch, tz=timezone.utc)
    if isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed
    return None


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

    @property
    def model(self) -> str:
        return DEVICE_MODELS.get(self.type_code, "Seneye")

    @property
    def status_text(self) -> str:
        """Matches the community YAML status sensor wording."""
        return "Disconnected" if self.disconnected else "Connected"

    def slide_expired(self, now: datetime | None = None) -> bool:
        if self.slide_expires is None:
            return False
        return self.slide_expires <= (now or datetime.now(timezone.utc))

    def slide_problem(self, now: datetime | None = None) -> bool:
        """True when pH/NH3 cannot be trusted (expired or wrong slide)."""
        return self.wrong_slide or self.slide_expired(now)

    def slide_days_left(self, now: datetime | None = None) -> int | None:
        """Whole days until the slide expires, if that is knowable.

        Derived from the expiry timestamp when there is one, else
        the device-reported figure when the payload carried one.
        """
        if self.slide_expires is not None:
            delta = self.slide_expires - (now or datetime.now(timezone.utc))
            return max(0, delta.days)
        return self.slide_days_left_reported



def _parse_reading(key: str, raw: Any) -> Reading | None:
    if isinstance(raw, (int, float, str)):
        # Bare value variant: treat as the current reading.
        return Reading(key=key, curr=_to_float(raw))
    if not isinstance(raw, dict):
        return None
    advises = _get(raw, "advises", "advices")
    return Reading(
        key=key,
        curr=_to_float(_get(raw, "curr", "current", "value")),
        avg=_to_float(_get(raw, "avg", "average")),
        trend=_to_int(_get(raw, "trend")),
        critical_in=_to_int(_get(raw, "critical_in")),
        status=_to_int(_get(raw, "status")),
        max_value=_to_float(_get(raw, "max_value")),
        advises=tuple(advises) if isinstance(advises, list) else (),
    )




def _parse_device(raw: Any) -> SeneyeDevice | None:
    if not isinstance(raw, dict) or _get(raw, "id") is None:
        return None
    status = _get(raw, "status", "state")
    status = status if isinstance(status, dict) else {}
    readings: dict[str, Reading] = {}
    exps = _get(raw, "exps", "experiments")
    exps = exps if isinstance(exps, dict) else {}
    for key in READING_KEYS:
        raw_reading = _get(exps, key)
        if raw_reading is not None:
            reading = _parse_reading(key, raw_reading)
            if reading is not None:
                readings[key] = reading
    slide_serial = _get(status, "slide_serial")
    maintenance = _get(raw, "maintenance")
    maintenance = maintenance if isinstance(maintenance, dict) else {}
    source = _get(raw, "source")
    return SeneyeDevice(
        device_id=str(_get(raw, "id")),
        description=str(_get(raw, "description", "name") or "Seneye"),
        type_code=str(_get(raw, "type") or ""),
        disconnected=_to_bool(_get(status, "disconnected")),
        out_of_water=_to_bool(_get(status, "out_of_water")),
        wrong_slide=_to_bool(_get(status, "wrong_slide")),
        slide_serial=str(slide_serial) if slide_serial else None,
        slide_expires=_to_datetime(_get(status, "slide_expires")),
        last_experiment=_to_datetime(
            _get(status, "last_experiment", "last_reading")
        ),
        readings=readings,
        source=str(source) if source else None,
        maintenance_active=_to_bool_or_none(
            _get(maintenance, "is_active", "active", "isactive")
        ),
        maintenance_ends=_to_datetime(
            _get(maintenance, "ends", "end", "expires", "until")
        ),
        slide_days_left_reported=_to_int(
            _get(status, "slide_days_left", "slidedaysleft")
            if _get(status, "slide_days_left", "slidedaysleft") is not None
            else _get(raw, "slide_days_left", "slidedaysleft")
        ),
    )


def parse_devices(payload: Any) -> list[SeneyeDevice]:
    """Parse a device-list payload in any shape seen in the wild.

    Accepts the documented list, a single device dict, or a dict
    wrapping the list under a ``devices``/``data``/``sud`` key.
    Raises SeneyeInvalidResponseError when nothing device-shaped is
    found. An empty list is a valid answer (account with no
    devices) and is returned as-is; the config flow turns it into
    its own error.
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
        else:
            candidates = [payload]
    else:
        raise SeneyeInvalidResponseError(
            f"Unexpected Seneye response type: {type(payload).__name__}"
        )

    devices = [
        device
        for device in (_parse_device(raw) for raw in candidates)
        if device is not None
    ]
    if candidates and not devices:
        raise SeneyeInvalidResponseError(
            "Seneye response contained no recognisable devices"
        )
    return devices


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
        # ("v2"/"v1", "basic"/"query") once one has worked.
        self.attempt: tuple[str, str] | None = None

    @property
    def endpoint(self) -> str | None:
        """Which API version answered last (``v2``/``v1``)."""
        return self.attempt[0] if self.attempt else None

    @property
    def auth_method(self) -> str | None:
        """Which login method answered last (``basic``/``query``)."""
        return self.attempt[1] if self.attempt else None

    @property
    def connection_method(self) -> str | None:
        """Endpoint + auth as one label, for diagnostics."""
        if self.attempt is None:
            return None
        return f"{self.attempt[0]}-{self.attempt[1]}"

    def _scrub(self, text: str) -> str:
        return scrub_secrets(text, self._email, self._password)

    async def _async_get(
        self, endpoint: str, method: str
    ) -> tuple[int, Any]:
        """One GET with the given endpoint/auth. Returns (status, json)."""
        if endpoint == "v2":
            url = f"{API_BASE}/v2/sud"
            params: dict[str, str] | None = {"IncludeState": "1"}
        else:
            url = f"{API_BASE}/v1/devices"
            params = None
        headers = {"Accept": "application/json"}
        if method == "basic":
            token = base64.b64encode(
                f"{self._email}:{self._password}".encode()
            ).decode()
            headers["Authorization"] = f"Basic {token}"
        else:
            params = {
                **(params or {}),
                "user": self._email,
                "pwd": self._password,
            }
        try:
            async with self._session.get(
                url, headers=headers, params=params, timeout=self._timeout
            ) as response:
                status = response.status
                try:
                    payload = await response.json(content_type=None)
                except Exception:
                    payload = None
                return status, payload
        except Exception as err:  # aiohttp errors, timeouts, DNS, ...
            raise SeneyeConnectionError(
                self._scrub(f"Could not reach the Seneye cloud: {err}")
            ) from err

    async def async_fetch_devices(self) -> list[SeneyeDevice]:
        """Fetch every device on the account.

        Tries v2 + basic auth first (what the Seneye app uses),
        then v1 + basic, then v1 + query login, and remembers the
        winner so steady state is one request per poll.
        """
        attempts = (self.attempt,) if self.attempt else ATTEMPTS
        last_status: int | None = None
        saw_auth_rejection = False
        first_empty_attempt: tuple[str, str] | None = None
        last_invalid: SeneyeInvalidResponseError | None = None
        for endpoint, method in attempts:
            status, payload = await self._async_get(endpoint, method)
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
                # 429 / 5xx / anything else: stop, do not fall back
                # and triple the load on a struggling API.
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
                # Empty may just mean this endpoint cannot see the
                # account's devices; check the next one before
                # believing it.
                if first_empty_attempt is None:
                    first_empty_attempt = (endpoint, method)
                continue
            if self.attempt != (endpoint, method):
                self.attempt = (endpoint, method)
                _LOGGER.debug("Seneye connection method: %s", label)
            _LOGGER.debug(
                "Seneye poll ok via %s: %d device(s), "
                "readings per device: %s",
                label,
                len(devices),
                ", ".join(
                    f"{device.description}={len(device.readings)}"
                    for device in devices
                )
                or "none",
            )
            return devices
        if first_empty_attempt is not None:
            # Every endpoint that answered said "no devices".
            self.attempt = first_empty_attempt
            return []
        if saw_auth_rejection:
            raise SeneyeAuthError(
                f"Seneye rejected the account login (HTTP {last_status})"
            )
        if last_invalid is not None:
            raise last_invalid
        raise SeneyeConnectionError(
            f"Seneye cloud answered HTTP {last_status}"
        )
