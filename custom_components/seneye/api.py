"""Seneye cloud API client and payload parsing.

Pure module: no Home Assistant imports, so parsing, auth fallback, and
credential scrubbing are unit-testable offline.

API shape (documented at https://api.seneye.com/, example payloads
checked 2026-12-12): ``GET /v1/devices`` returns a list of devices,
each with ``id``, ``description``, ``type`` (1 Home / 2 Pond /
3 Reef), a ``status`` dict, and an ``exps`` dict of readings. Values
are mostly strings. In the wild the same endpoint has also answered
with a single dict (community YAML users had to change
``value_json[0]`` to ``value_json``), so the parser accepts a list, a
single device dict, or a dict wrapping the list.

Auth is legacy. The thread/Node-RED route puts ``user``/``pwd`` in the
query string; the community YAML package sends HTTP basic auth and
reportedly works. This client tries basic auth first (credentials in
a header, never in a URL that might be logged) and falls back to
query parameters only if basic auth is rejected. Whichever worked is
remembered, so steady-state polling is one request per poll either
way. The password and the account email are never logged, and
``scrub_secrets`` strips them (plus any ``pwd=``/``user=`` URL
parameters) from error text before it reaches logs or diagnostics.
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

API_BASE = "https://api.seneye.com/v1"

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


class SeneyeError(Exception):
    """Base class for Seneye API errors."""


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
    text: str, email: str | None = None, password: str | None = None
) -> str:
    """Remove credentials from text destined for logs/diagnostics.

    Strips the exact email/password when known, plus any ``user=``,
    ``pwd=``, or ``password=`` URL parameters and basic-auth headers,
    so a URL or error message can be shared as-is.
    """
    scrubbed = text
    for secret in (password, email):
        if secret:
            scrubbed = scrubbed.replace(secret, "**REDACTED**")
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


def _to_datetime(value: Any) -> datetime | None:
    epoch = _to_float(value)
    if epoch is None or epoch <= 0:
        return None
    return datetime.fromtimestamp(epoch, tz=timezone.utc)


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
    """One Seneye monitor (one tank) from the device list."""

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


def _parse_reading(key: str, raw: Any) -> Reading | None:
    if not isinstance(raw, dict):
        return None
    advises = raw.get("advises")
    return Reading(
        key=key,
        curr=_to_float(raw.get("curr")),
        avg=_to_float(raw.get("avg")),
        trend=_to_int(raw.get("trend")),
        critical_in=_to_int(raw.get("critical_in")),
        status=_to_int(raw.get("status")),
        max_value=_to_float(raw.get("max_value")),
        advises=tuple(advises) if isinstance(advises, list) else (),
    )


def _parse_device(raw: Any) -> SeneyeDevice | None:
    if not isinstance(raw, dict) or raw.get("id") is None:
        return None
    status = raw.get("status") if isinstance(raw.get("status"), dict) else {}
    readings: dict[str, Reading] = {}
    exps = raw.get("exps") if isinstance(raw.get("exps"), dict) else {}
    for key in READING_KEYS:
        if key in exps:
            reading = _parse_reading(key, exps[key])
            if reading is not None:
                readings[key] = reading
    slide_serial = status.get("slide_serial")
    return SeneyeDevice(
        device_id=str(raw["id"]),
        description=str(raw.get("description") or "Seneye"),
        type_code=str(raw.get("type") or ""),
        disconnected=_to_bool(status.get("disconnected")),
        out_of_water=_to_bool(status.get("out_of_water")),
        wrong_slide=_to_bool(status.get("wrong_slide")),
        slide_serial=str(slide_serial) if slide_serial else None,
        slide_expires=_to_datetime(status.get("slide_expires")),
        last_experiment=_to_datetime(status.get("last_experiment")),
        readings=readings,
    )


def parse_devices(payload: Any) -> list[SeneyeDevice]:
    """Parse a device-list payload in any shape seen in the wild.

    Accepts the documented list, a single device dict, or a dict
    wrapping the list under a ``devices``/``data`` key. Raises
    SeneyeInvalidResponseError when nothing device-shaped is found.
    An empty list is a valid answer (account with no devices) and is
    returned as-is; the config flow turns it into its own error.
    """
    candidates: list[Any]
    if isinstance(payload, list):
        candidates = payload
    elif isinstance(payload, dict):
        wrapped = payload.get("devices", payload.get("data"))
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
    production, a fake in tests). One GET per fetch, for all devices.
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
        # "basic" or "query" once one has worked; None until then.
        self.auth_method: str | None = None

    def _scrub(self, text: str) -> str:
        return scrub_secrets(text, self._email, self._password)

    async def _async_get(self, method: str) -> tuple[int, Any]:
        """One GET with the given auth method. Returns (status, json)."""
        url = f"{API_BASE}/devices"
        headers = {"Accept": "application/json"}
        params: dict[str, str] | None = None
        if method == "basic":
            token = base64.b64encode(
                f"{self._email}:{self._password}".encode()
            ).decode()
            headers["Authorization"] = f"Basic {token}"
        else:
            params = {"user": self._email, "pwd": self._password}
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
        """Fetch every device on the account in one request.

        Tries basic auth first, falls back to query-parameter auth
        only on an auth rejection, and remembers the winner.
        """
        methods = (
            (self.auth_method,) if self.auth_method else ("basic", "query")
        )
        last_status: int | None = None
        for method in methods:
            status, payload = await self._async_get(method)
            last_status = status
            if status in (401, 403):
                _LOGGER.debug(
                    "Seneye %s auth rejected (HTTP %s)%s",
                    method,
                    status,
                    "; trying query auth" if method == "basic" else "",
                )
                continue
            if status != 200:
                raise SeneyeConnectionError(
                    f"Seneye cloud answered HTTP {status}"
                )
            devices = parse_devices(payload)
            if self.auth_method != method:
                self.auth_method = method
                _LOGGER.debug("Seneye auth method in use: %s", method)
            _LOGGER.debug(
                "Seneye poll ok: %d device(s), readings per device: %s",
                len(devices),
                ", ".join(
                    f"{device.description}={len(device.readings)}"
                    for device in devices
                )
                or "none",
            )
            return devices
        raise SeneyeAuthError(
            f"Seneye rejected the account login (HTTP {last_status})"
        )
