"""Seneye website (seneye.me) spectrum client.

The official API sends no colour data. The seneye.me dashboard
does: its PAR and LUX widgets are separate widgets, and each
widget's history points carry that widget's own ``r``/``g``/``b``
percentages (``{x, y, r, g, b}``); the Kelvin widget points
carry ``{x, y, c}``. A board may expose both widgets, only
PAR, or only LUX — whichever widget supplied a point is the
only name that point may ever be shown under. LUX data is
never titled PAR and PAR data is never titled Lux. Seneye's
own docs describe one three-point RGB graph alongside separate
PAR/LUX/Kelvin values, so the two widgets' percentages are
reported per widget, not claimed as two physical spectra.
That is all the colour data there is: three percentages.
No wavelength points are sent, so no measured spectrum
can be drawn from it — the picture entity shows the reported
percentages as a curve through the three reported points
(blue, green, red), and no PAR/Lux weighting shape is ever
presented as measured.

This module logs in to the website the same way a browser does
(SAML SSO: www.seneye.me/login redirects through
accounts.seneye.com to a login form hosted on www.seneye.com,
which posts credentials back to accounts.seneye.com; the SAML
assertion then posts back to www.seneye.me), discovers the
dashboard boards/widgets, and reads the latest spectrum point
per tank. Observed live 2026-12-22; see _ALLOWED_HOSTS.

This is an unofficial, fragile route: if Seneye changes the
website, spectrum stops working. Every failure here is contained
by the coordinator — core API readings are never affected, and
the spectrum sensors simply go unavailable. Credentials come
from the config entry and are never logged;
errors are scrubbed before they leave this module. Read-only:
nothing on the account is ever changed.
"""

from __future__ import annotations

import asyncio
import html
import json
import logging
import math
import re
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from typing import Any
from urllib.parse import quote, urljoin, urlparse

try:  # Package import in HA; direct file load in offline tests.
    from .api import scrub_secrets
except ImportError:  # pragma: no cover - exercised by test loader
    from api import scrub_secrets  # type: ignore[no-redef]

_LOGGER = logging.getLogger(__name__)

WEB_BASE = "https://www.seneye.me"
# Start at the www https login URL: bare seneye.me/login first
# 301s to http://www.seneye.me/login, a hop we never need.
_LOGIN_URL = f"{WEB_BASE}/login"
# Credentials / SAML assertions are only ever posted to Seneye's
# own hosts, whatever a redirect or form action claims. The
# live chain (2026-12-22) is www.seneye.me/login -> 302
# accounts.seneye.com SAML SSO -> 302 loginuserpass -> 302
# www.seneye.com/customer/account/box (login form hosted there,
# action posts to accounts.seneye.com) -> SAMLResponse form ->
# POST www.seneye.me ACS -> seneye.me/<username>/. So
# seneye.com is a real hop, not an attacker: allow it, and
# nothing else. RelayState/ACS hops may claim http://; those
# are upgraded to https before requesting (see
# _normalize_allowed_url), never requested over http.
_ALLOWED_HOSTS = {
    "seneye.me",
    "www.seneye.me",
    "accounts.seneye.com",
    "seneye.com",
    "www.seneye.com",
}
# Path segments that are site routes, never a username.
_RESERVED_SEGMENTS = {
    "login", "logout", "customer", "dashboard", "accounts",
    "media", "static", "api", "admin", "checkout", "catalog",
}
_MAX_BODY_BYTES = 2_000_000
_MAX_BOARDS = 20
_MAX_WIDGETS = 100
_MAX_FORM_STEPS = 6
_MAX_REDIRECTS = 10
# Board/widget discovery is cached; refresh it occasionally so a
# tank added to the account eventually gets its spectrum.
_DISCOVERY_TTL = timedelta(hours=6)
_HEX_COLOUR = re.compile(r"^[0-9a-fA-F]{6}$")
# A spectrum point is current only inside this window: the
# device reports every 30 minutes and the website fetch runs
# every 30 minutes, so two hours (the same stale line the API
# readings use) is generous. Older, far-future, or undated
# points are not current data and are never shown as such.
SPECTRUM_MAX_AGE = timedelta(hours=2)
SPECTRUM_FUTURE_SKEW = timedelta(minutes=15)


class SeneyeWebError(Exception):
    """Website spectrum fetch failed (contained by coordinator)."""


class SeneyeWebAuthError(SeneyeWebError):
    """The site really rejected the credentials.

    Only this starts a reauthentication flow. A 5xx,
    maintenance page, changed layout or a 401/403 on a data
    page is never this.
    """


class SeneyeWebSessionError(SeneyeWebError):
    """Website session looks gone; one re-login is worth trying.

    Not an auth error: if the re-login succeeds and the data
    page still refuses, that is a website problem and the
    user is not asked for a new password.
    """


@dataclass
class SpectrumReading:
    """Latest light spectrum point for one tank.

    A channel is None when Seneye did not report it in the
    point; the reported channels still show. Values are kept
    exactly as reported, including above 100 — never clamped,
    rounded, or dropped for being out of the expected range.
    """

    red: float | None
    green: float | None
    blue: float | None
    measured_at: datetime | None = None
    kelvin_colour: str | None = None  # "#rrggbb" from Kelvin widget
    source: str = "par"  # widget the r/g/b rode in on: par/lux
    source_value: float | None = None
    kelvin_measured_at: datetime | None = None
    fetched_at: datetime | None = None
    # Fetch-based tracking (coordinator): when these exact
    # values were first seen unchanged. seneye.me can keep
    # sending fresh timestamps with static percentages
    # (lights off), so age alone does not prove live.
    values_unchanged_since: datetime | None = None
    # Distinct LUX-widget spectrum, only when the board exposes
    # both widgets and this reading came from PAR. When LUX is
    # the only source this stays None — the primary entities
    # already show that data (titled Lux), and a second copy
    # would be a fake duplicate.
    lux_reading: "SpectrumReading | None" = None

    def channels(self) -> dict[str, float | None]:
        return {
            "red": self.red,
            "green": self.green,
            "blue": self.blue,
        }

    def has_channel(self) -> bool:
        return any(v is not None for v in self.channels().values())


def spectrum_is_fresh(
    reading: SpectrumReading | None,
    now: datetime | None = None,
) -> bool:
    """True only for a dated point inside the current window."""
    if reading is None or reading.measured_at is None:
        return False
    age = (now or datetime.now(timezone.utc)) - reading.measured_at
    return -SPECTRUM_FUTURE_SKEW <= age <= SPECTRUM_MAX_AGE


@dataclass
class _Widget:
    entity_id: str
    title: str
    kind: str | None  # "par" / "lux" / "kelvin" / None
    identity_ids: set[str] = field(default_factory=set)
    identity_names: set[str] = field(default_factory=set)


@dataclass
class _Board:
    board_id: str
    widgets: list[_Widget] = field(default_factory=list)
    # Tank name as shown next to this board in the shell page,
    # when the shell carries one (see parse_shell_boards).
    name: str | None = None
    identity_ids: set[str] = field(default_factory=set)
    identity_names: set[str] = field(default_factory=set)


# ------------------------------------------------------------------
# Pure parsing helpers (unit-tested offline with fixture shapes)
# ------------------------------------------------------------------


class _FormParser(HTMLParser):
    """Collect forms with their inputs from an HTML page."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.forms: list[dict[str, Any]] = []
        self._current: dict[str, Any] | None = None

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        if tag == "form":
            self._current = {
                "action": attr.get("action") or "",
                "method": (attr.get("method") or "get").lower(),
                "inputs": {},
                "types": {},
            }
            self.forms.append(self._current)
        elif tag == "input" and self._current is not None:
            name = attr.get("name")
            if name:
                self._current["inputs"][name] = attr.get("value") or ""
                self._current["types"][name] = (
                    attr.get("type") or "text"
                ).lower()

    def handle_endtag(self, tag):
        if tag == "form":
            self._current = None


def parse_forms(page_html: str) -> list[dict[str, Any]]:
    """All forms on a page: action, method, input name->value/type."""
    parser = _FormParser()
    try:
        parser.feed(page_html or "")
    except Exception:
        return []
    return parser.forms


def _normalize_allowed_url(url: str) -> str | None:
    """The https URL to request, or None if not a Seneye host.

    Only _ALLOWED_HOSTS pass. An http:// hop to an allowed host
    (Seneye's own chain does this) is upgraded to https before
    anything is requested, so credentials and SAML bodies are
    never sent over http; the caller only ever requests the
    returned URL. Embedded userinfo and non-standard ports are
    refused outright — Seneye's chain uses neither.
    """
    parsed = urlparse(url or "")
    host = (parsed.hostname or "").lower()
    if host not in _ALLOWED_HOSTS:
        return None
    if parsed.scheme not in ("https", "http"):
        return None
    if parsed.username or parsed.password:
        return None
    try:
        port = parsed.port
    except ValueError:
        return None
    if port is not None and port not in (80, 443):
        return None
    normalized = parsed._replace(scheme="https", netloc=host)
    return normalized.geturl()


def username_from_url(url: str) -> str | None:
    """Username path segment from a seneye.me dashboard URL.

    After SAML login the site lands on ``seneye.me/<username>/``;
    that segment is the base for every dashboard widget call.
    """
    parsed = urlparse(url or "")
    if (parsed.hostname or "").lower() not in (
        "seneye.me",
        "www.seneye.me",
    ):
        return None
    segments = [s for s in parsed.path.split("/") if s]
    if not segments:
        return None
    first = segments[0]
    if first.lower() in _RESERVED_SEGMENTS:
        return None
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", first):
        return None
    return first


class _ShellBoardParser(HTMLParser):
    """Board links in the shell: ``#p=<id>`` anchors + their text.

    Seneye's dashboard overview puts the device name at the top
    of the dashboard and clicking it opens that device's page,
    so an anchor to a board fragment whose text is the tank
    name is the shell's own identity for that board. Only
    anchor text (or its title attribute) is taken as a name;
    surrounding page text is never guessed into one.
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.boards: list[tuple[str, str | None]] = []
        self._current: list | None = None  # [board_id, title, text]

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        attr = dict(attrs)
        href = attr.get("href") or ""
        match = re.search(r"[#?&]p=(\d{1,12})\b", href)
        if match:
            title = (attr.get("title") or "").strip() or None
            self._current = [match.group(1), title, []]

    def handle_data(self, data):
        if self._current is not None:
            self._current[2].append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._current is not None:
            board_id, title, chunks = self._current
            name = " ".join("".join(chunks).split()) or title
            if name and len(name) > 128:
                name = None
            self.boards.append((board_id, name))
            self._current = None


def parse_shell_boards(
    page_html: str,
) -> list[tuple[str, str | None]]:
    """(board_id, shell tank name or None) pairs, in page order.

    Names come only from board anchors (see _ShellBoardParser).
    Ids also found by the looser patterns in parse_board_ids
    are appended with no name — an id alone is not a name.
    """
    parser = _ShellBoardParser()
    try:
        parser.feed(page_html or "")
    except Exception:
        parser.boards = []
    boards: list[tuple[str, str | None]] = []
    seen: dict[str, int] = {}
    names_seen: dict[str, set[str]] = {}
    for board_id, name in parser.boards:
        if name:
            names_seen.setdefault(board_id, set()).add(
                name.casefold()
            )
        if board_id in seen:
            # A later anchor may carry the name the first lacked.
            index = seen[board_id]
            if boards[index][1] is None and name:
                boards[index] = (board_id, name)
            continue
        seen[board_id] = len(boards)
        boards.append((board_id, name))
    # Two different names for one board is ambiguous identity,
    # not a name: drop it rather than pick one.
    boards = [
        (board_id, name if len(names_seen.get(board_id, ())) <= 1
         else None)
        for board_id, name in boards
    ]
    for board_id in parse_board_ids(page_html):
        if board_id not in seen:
            seen[board_id] = len(boards)
            boards.append((board_id, None))
    return boards[:_MAX_BOARDS]


def parse_board_ids(page_html: str) -> list[str]:
    """Dashboard board ids from the shell page, in page order.

    Boards appear as device fragments (``#p=<id>``); also accept
    ``?p=`` links, board-init URLs, and data attributes so a
    shell markup change degrades gracefully.
    """
    found: list[str] = []
    patterns = (
        r"#p=(\d{1,12})\b",
        r"dashboard/board/init\?p=(\d{1,12})\b",
        r"[?&]p=(\d{1,12})\b",
        r"data-(?:board|device)-id=[\"'](\d{1,12})[\"']",
    )
    for pattern in patterns:
        for match in re.findall(pattern, page_html or ""):
            if match not in found:
                found.append(match)
    return found[:_MAX_BOARDS]


def classify_widget(title: str) -> str | None:
    """Which light reading a dashboard widget shows, from its title."""
    text = f" {(title or '').lower()} "
    if re.search(r"\bpar\b", text):
        return "par"
    if re.search(r"\blux\b", text):
        return "lux"
    if "kelvin" in text or "colour temp" in text or "color temp" in text:
        return "kelvin"
    return None


# Identity fields only. A generic "name" on a widget is its
# title ("PAR"), not a tank name, and any key merely containing
# "device"/"tank" is not identity — the old broad hint scan
# could match a tank named after a widget title. Only fields
# whose whole meaning is which device this is count, and only
# an exact value match assigns (see assign_boards). None of
# these fields is proven live yet; if Seneye sends none of
# them and the shell carries no board name, spectrum is left
# unattributed rather than guessed onto a tank.
_IDENTITY_ID_KEYS = {
    "device_id", "deviceid", "sud_id", "sudid",
    "tank_id", "tankid", "monitor_id", "monitorid",
}
_IDENTITY_NAME_KEYS = {
    "device_name", "devicename", "tank_name", "tankname",
    "description", "device_description", "tank_description",
}


def _identity_from(
    raw: Any, *, allow_description: bool = False
) -> tuple[set[str], set[str]]:
    """(device ids, tank names) a payload explicitly carries.

    ``description`` counts only at board level: on a widget it
    describes the widget, not the tank.
    """
    ids: set[str] = set()
    names: set[str] = set()
    if not isinstance(raw, dict):
        return ids, names
    for key, value in raw.items():
        lowered = str(key).lower()
        if not isinstance(value, (str, int)) or isinstance(
            value, bool
        ):
            continue
        text = str(value).strip()
        if not text or len(text) > 128:
            continue
        if lowered in _IDENTITY_ID_KEYS:
            ids.add(text)
        elif lowered in _IDENTITY_NAME_KEYS and (
            allow_description or "description" not in lowered
        ):
            names.add(text)
    return ids, names


def _board_identity(
    payload: Any,
) -> tuple[set[str], set[str]]:
    """Board-level identity from a board-init payload.

    Top level, plus a nested board/device/tank object when
    present. Widget entries are not scanned here — their
    identity is read per widget in parse_board_widgets, and
    a widget's description is not a tank name.
    """
    ids, names = _identity_from(payload, allow_description=True)
    if isinstance(payload, dict):
        for key in ("board", "device", "tank", "sud", "monitor"):
            child = payload.get(key)
            if isinstance(child, dict):
                child_ids, child_names = _identity_from(
                    child, allow_description=True
                )
                ids |= child_ids
                names |= child_names
    return ids, names


def parse_board_widgets(payload: Any) -> list[_Widget]:
    """Widgets from a board-init payload, however it is wrapped.

    Live shape: a widget list with ``entity_id``/``title``/
    ``period``. Wrapping keys and id/title aliases are accepted
    defensively; anything without a usable id is skipped.
    """
    candidates: list[Any] = []
    if isinstance(payload, list):
        candidates = payload
    elif isinstance(payload, dict):
        for key in ("widgets", "data", "d", "items", "board"):
            value = payload.get(key)
            if isinstance(value, list):
                candidates = value
                break
            if isinstance(value, dict):
                candidates = list(value.values())
                break
        else:
            candidates = [payload]

    widgets: list[_Widget] = []
    seen: set[str] = set()

    def visit(raw: Any, depth: int = 0) -> None:
        if len(widgets) >= _MAX_WIDGETS or depth > 4:
            return
        if isinstance(raw, list):
            for item in raw:
                visit(item, depth + 1)
            return
        if not isinstance(raw, dict):
            return
        entity_id = None
        for key in ("entity_id", "widget_id", "id"):
            value = raw.get(key)
            if isinstance(value, (str, int)) and str(value).strip():
                entity_id = str(value).strip()
                break
        title = ""
        for key in ("title", "name", "code", "type", "label"):
            value = raw.get(key)
            if isinstance(value, str) and value.strip():
                title = value.strip()
                break
        if entity_id and entity_id not in seen and (
            title or "period" in raw or "entity_id" in raw
        ):
            seen.add(entity_id)
            identity_ids, identity_names = _identity_from(raw)
            widgets.append(
                _Widget(
                    entity_id=entity_id,
                    title=title,
                    kind=classify_widget(title),
                    identity_ids=identity_ids,
                    identity_names=identity_names,
                )
            )
        for value in raw.values():
            if isinstance(value, (list, dict)):
                visit(value, depth + 1)

    visit(candidates)
    return widgets


def _to_float(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _points(payload: Any) -> list[dict]:
    """History points from a widget-rest payload ({d: [...]})."""
    if isinstance(payload, dict):
        for key in ("d", "data", "points"):
            value = payload.get(key)
            if isinstance(value, list):
                return [p for p in value if isinstance(p, dict)]
        return []
    if isinstance(payload, list):
        return [p for p in payload if isinstance(p, dict)]
    return []


def _point_time(point: dict) -> datetime | None:
    """Point timestamp from epoch-seconds ``x``, or None."""
    epoch = _to_float(point.get("x"))
    if epoch is None or not 0 < epoch < 4_102_444_800:
        return None
    try:
        return datetime.fromtimestamp(epoch, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None


def _fresh_points(
    points: list[dict], now: datetime
) -> list[tuple[datetime, dict]]:
    """Dated points inside the current window, newest first.

    Undated points have unproven age, stale points are not
    current, and far-future points are corrupt/skewed: none
    of them is ever presented as the latest reading. A
    future point does not hide an older real point still
    inside the window.
    """
    dated = []
    for point in points:
        measured_at = _point_time(point)
        if measured_at is None:
            continue
        age = now - measured_at
        if -SPECTRUM_FUTURE_SKEW <= age <= SPECTRUM_MAX_AGE:
            dated.append((measured_at, point))
    dated.sort(key=lambda item: item[0], reverse=True)
    return dated


def parse_spectrum_point(
    payload: Any,
    source: str,
    now: datetime | None = None,
) -> SpectrumReading | None:
    """Latest current r/g/b percentages from one widget payload.

    ``source`` is the widget this payload came from ("par" or
    "lux") and stays attached to the reading: the curve is
    only ever titled by that widget. The newest fresh point
    carrying at least one channel wins; a missing/invalid
    channel is None (not reported) and never hides the real
    channels beside it. Values pass through exactly as
    reported, above 100 included.
    """
    if source not in ("par", "lux"):
        return None
    now = now or datetime.now(timezone.utc)
    for measured_at, point in _fresh_points(_points(payload), now):
        values = [
            _to_float(point.get(key)) for key in ("r", "g", "b")
        ]
        if all(value is None for value in values):
            continue
        return SpectrumReading(
            red=values[0],
            green=values[1],
            blue=values[2],
            measured_at=measured_at,
            source=source,
            source_value=_to_float(point.get("y")),
        )
    return None


def parse_kelvin_point(
    payload: Any,
    now: datetime | None = None,
) -> tuple[float | None, str | None, datetime | None]:
    """Latest current (kelvin, "#rrggbb", measured_at).

    Same freshness window as the spectrum points: a stale or
    undated Kelvin colour is not current data.
    """
    now = now or datetime.now(timezone.utc)
    for measured_at, point in _fresh_points(_points(payload), now):
        if "c" not in point and "y" not in point:
            continue
        colour = point.get("c")
        if isinstance(colour, str) and _HEX_COLOUR.match(
            colour.strip().lstrip("#")
        ):
            colour = "#" + colour.strip().lstrip("#").lower()
        else:
            colour = None
        return _to_float(point.get("y")), colour, measured_at
    return None, None, None


def _model_key(device: dict[str, Any]) -> str | None:
    """reef/home/pond for a coordinator device dict, or None."""
    type_code = str(device.get("type_code") or "")
    if type_code in ("1", "2", "3"):
        return {"1": "home", "2": "pond", "3": "reef"}[type_code]
    model = str(device.get("model") or "").strip().lower()
    if model in ("home", "pond", "reef"):
        return model
    for key in ("reef", "pond", "home"):
        if key in model:
            return key
    return None


def _for_model(
    reading: SpectrumReading, device: dict[str, Any]
) -> SpectrumReading | None:
    """The reading as this tank's model may show it, or None.

    Reef: PAR primary with the distinct Lux reading beside
    it. Home/Pond: Lux spectrum only — a PAR-widget point is
    never shown for them, and when both widgets exist the
    Lux point becomes the one spectrum shown. Unknown model:
    as reported, titled by its source widget.
    """
    if _model_key(device) in ("home", "pond"):
        if reading.lux_reading is not None:
            lux = replace(
                reading.lux_reading,
                kelvin_colour=reading.kelvin_colour,
                kelvin_measured_at=reading.kelvin_measured_at,
                fetched_at=reading.fetched_at,
                lux_reading=None,
            )
            return lux
        if reading.source != "lux":
            return None
    return reading


def assign_boards(
    boards: list[tuple[_Board, SpectrumReading]],
    devices: list[dict[str, Any]],
) -> dict[str, SpectrumReading]:
    """Match website boards to API devices by identity only.

    A board is attributed to a tank only on proven identity:
    the board id or an explicit identity field equals the
    device id, or the shell/payload tank name exactly matches
    one device's name (and no other board claims that name).
    Value similarity never assigns — two tanks under the same
    light, or both dark, match each other's values — and
    neither does there being only one tank and one board:
    that board could be a different device on the account
    that the API list did not return. Anything unproven is
    left unattributed (spectrum unavailable) rather than put
    on the wrong tank. If Seneye's shell/payloads carry no
    identity field live, spectrum stays unavailable until
    the real field is known; that is the safe failure.
    """
    by_id: dict[str, dict[str, Any]] = {}
    name_counts: dict[str, int] = {}
    for device in devices:
        device_id = str(device.get("device_id") or "")
        if not device_id:
            continue
        by_id[device_id] = device
        name = " ".join(
            str(device.get("name") or "").split()
        ).casefold()
        if name:
            name_counts[name] = name_counts.get(name, 0) + 1

    # Per board: (strength, device_id) claims. Id identity
    # (2) outranks name identity (1); a board claiming two
    # different tanks at its best strength claims neither.
    claims: list[tuple[int, str, SpectrumReading]] = []
    for board, reading in boards:
        identity_ids = set(board.identity_ids)
        identity_names = set(board.identity_names)
        if board.name:
            identity_names.add(board.name)
        for widget in board.widgets:
            identity_ids |= widget.identity_ids
            identity_names |= widget.identity_names
        id_claims: set[str] = set()
        if board.board_id and board.board_id in by_id:
            id_claims.add(board.board_id)
        id_claims |= {
            identity_id
            for identity_id in identity_ids
            if identity_id in by_id
        }
        folded_names = {
            " ".join(name.split()).casefold()
            for name in identity_names
            if name.strip()
        }
        name_claims: set[str] = set()
        for device_id, device in by_id.items():
            name = " ".join(
                str(device.get("name") or "").split()
            ).casefold()
            if (
                name
                and name in folded_names
                and name_counts.get(name) == 1
            ):
                name_claims.add(device_id)
        # Identity evidence pointing at two different tanks
        # (e.g. a board id that happens to equal another
        # tank's device id while the shell name says this
        # one) is ambiguous: attribute to neither.
        if id_claims and name_claims and id_claims.isdisjoint(
            name_claims
        ):
            continue
        if id_claims:
            if len(id_claims) != 1:
                continue
            claims.append((2, id_claims.pop(), reading))
        elif len(name_claims) == 1:
            claims.append((1, name_claims.pop(), reading))

    # Two boards claiming one tank: only a strictly stronger
    # identity wins; equal claims are ambiguous, so neither
    # board's spectrum is attributed to that tank.
    by_device: dict[str, list[tuple[int, SpectrumReading]]] = {}
    for strength, device_id, reading in claims:
        by_device.setdefault(device_id, []).append((strength, reading))
    assigned: dict[str, SpectrumReading] = {}
    for device_id, device_claims in by_device.items():
        device_claims.sort(key=lambda item: item[0], reverse=True)
        if (
            len(device_claims) > 1
            and device_claims[0][0] == device_claims[1][0]
        ):
            continue
        reading = _for_model(
            device_claims[0][1], by_id[device_id]
        )
        if reading is not None:
            assigned[device_id] = reading
    return assigned


# Spectrum picture. Seneye sends only the three r/g/b
# percentages — no wavelength data — so the picture is a
# curve through those three reported points, ordered blue,
# green, red (short to long wavelength order), each point
# at exactly its reported percentage and labelled B/G/R
# with the exact value. The curve only connects the three
# reported points; it is not a measured wavelength
# spectrum and no weighting/reference shape is drawn.
_CURVE_CHANNELS = (
    ("blue", "B", "#42a5f5"),
    ("green", "G", "#66bb6a"),
    ("red", "R", "#ef5350"),
)
# Representative wavelengths the curve points sit at.
_WAVELENGTH_NM = {"blue": 450, "green": 530, "red": 660}


def _exact(value: float) -> str:
    """A reported number as reported: no rounding, no clamp.

    Full repr, never a fixed-precision format: .10g rounded
    a reported 12.345678901234 to 12.3456789 in the label
    while the point drew the real value. An integral float
    drops only its trailing ".0" (50.0 labels 50, exactly).
    """
    text = repr(value)
    if text.endswith(".0"):
        text = text[:-2]
    return text


def _curve_path(points: list[tuple[float, float]]) -> str:
    """Smooth path through every point, in order.

    Catmull-Rom segments converted to cubic Beziers pass
    through each reported point exactly (a single quadratic
    through B/G/R would miss G). Fewer than two points: no
    line, just the point markers the caller draws.
    """
    if len(points) < 2:
        return ""
    path = f"M {points[0][0]:.1f} {points[0][1]:.1f}"
    for index in range(len(points) - 1):
        p0 = points[index - 1] if index else points[index]
        p1 = points[index]
        p2 = points[index + 1]
        p3 = (
            points[index + 2]
            if index + 2 < len(points)
            else p2
        )
        # Control points clamped to the segment's own
        # height range: the curve never overshoots above
        # or below the reported points it connects.
        lo_y, hi_y = min(p1[1], p2[1]), max(p1[1], p2[1])
        c1 = (
            p1[0] + (p2[0] - p0[0]) / 6,
            min(max(p1[1] + (p2[1] - p0[1]) / 6, lo_y), hi_y),
        )
        c2 = (
            p2[0] - (p3[0] - p1[0]) / 6,
            min(max(p2[1] - (p3[1] - p1[1]) / 6, lo_y), hi_y),
        )
        path += (
            f" C {c1[0]:.1f} {c1[1]:.1f}, "
            f"{c2[0]:.1f} {c2[1]:.1f}, "
            f"{p2[0]:.1f} {p2[1]:.1f}"
        )
    return path


def spectrum_svg(
    reading: SpectrumReading,
    title: str = "RAW Spectrum",
) -> bytes:
    """Curve through Seneye's reported B/G/R percentages.

    Points are ordered blue, green, red; each point's
    height and label are Seneye's exact percentage (tester
    R50 G100 B83 draws B83, G100, R50 in that order; R50.6
    labels 50.6). A value above 100 (or below 0) rescales
    the axis so point and label still agree — never
    clamped. Two anchor points at the graph extremities
    sit at 0, so the curve rises from 0 to blue and falls
    from red to 0 (no anchor on a side whose channel was
    not reported), and
    the area under the curve is shaded with the same
    blue-green-red gradient. A channel Seneye did not
    report gets no point and a "not reported" label, and
    no curve segment is drawn across it; the reported
    channels beside it still show. The title the caller passes carries the source
    widget's name (PAR only from the PAR widget, Lux only
    from the LUX widget). Served through an image
    entity because HA's markdown card strips inline SVG.
    """
    width, height = 640, 320
    left, right, top, bottom = 48, 16, 52, 54
    plot_w = width - left - right
    plot_h = height - top - bottom
    values = reading.channels()
    present = [v for v in values.values() if v is not None]
    axis_lo = min([0.0, *present])
    axis_hi = max([100.0, *present])
    span = axis_hi - axis_lo or 100.0

    def py(pct: float) -> float:
        return top + (axis_hi - pct) / span * plot_h

    grid = []
    for pct in dict.fromkeys([axis_lo, 0.0, 50.0, 100.0, axis_hi]):
        if not axis_lo <= pct <= axis_hi:
            continue
        y = py(pct)
        grid.append(
            f'<line x1="{left}" y1="{y:.1f}" x2="{width - right}" '
            f'y2="{y:.1f}" stroke="#3a3f4a" stroke-width="1"/>'
            f'<text x="{left - 6}" y="{y + 4:.1f}" fill="#9aa3b2" '
            f'font-size="12" text-anchor="end">{_exact(pct)}</text>'
        )
    # Points sit at representative wavelengths on a
    # 400-700 nm scale (blue 450, green 530, red 660);
    # Seneye reports no wavelength, so the caption says
    # representative.
    centres = [
        left + (nm - 400) / 300 * plot_w
        for nm in (450, 530, 660)
    ]
    # Curve segments only between neighbouring reported
    # channels: a missing channel breaks the curve instead
    # of the line implying a value for it. The extremities
    # anchor at 0; a missing blue or red gets no anchor
    # segment on that side.
    segments = []
    run: list[tuple[float, float]] = []
    for index, (channel, _label, _colour) in enumerate(
        _CURVE_CHANNELS
    ):
        value = values[channel]
        if value is None:
            if len(run) > 1:
                segments.append(run)
            run = []
        else:
            if channel == "blue":
                run.append((left, py(0.0)))
            run.append((centres[index], py(value)))
            if channel == "red":
                run.append((width - right, py(0.0)))
    if len(run) > 1:
        segments.append(run)
    baseline = py(max(axis_lo, 0.0))
    curve = "".join(
        f'<path class="spectrum-shade" '
        f'd="{_curve_path(segment)} '
        f'L {segment[-1][0]:.1f} {baseline:.1f} '
        f'L {segment[0][0]:.1f} {baseline:.1f} Z" '
        f'fill="url(#seneye-spectrum-gradient)" '
        f'fill-opacity="0.28" stroke="none"/>'
        f'<path d="{_curve_path(segment)}" fill="none" '
        f'stroke="url(#seneye-spectrum-gradient)" stroke-width="3" '
        f'stroke-linecap="round"/>'
        for segment in segments
    )
    anchors = "".join(
        f'<circle class="spectrum-anchor" cx="{x:.1f}" '
        f'cy="{py(0.0):.1f}" r="5" '
        f'fill="{colour}"/>'
        # Extreme anchors coloured per spectrum position:
        # violet at the 400 nm end, deep red at 700 nm.
        for channel, x, colour in (
            ("blue", left, "#7e57c2"),
            ("red", width - right, "#b71c1c"),
        )
        if values[channel] is not None
    )
    marks = []
    for index, (channel, label, colour) in enumerate(
        _CURVE_CHANNELS
    ):
        centre = centres[index]
        value = values[channel]
        if value is None:
            marks.append(
                f'<text x="{centre:.1f}" y="{py(0) - 10:.1f}" '
                f'fill="#9aa3b2" font-size="13" font-weight="bold" '
                f'text-anchor="middle">{label} not reported</text>'
            )
        else:
            label_y = (
                max(py(value) - 14, 14)
                if value >= 0
                else min(py(value) + 24, height - bottom)
            )
            marks.append(
                f'<circle cx="{centre:.1f}" cy="{py(value):.1f}" '
                f'r="7" fill="{colour}"/>'
                f'<text x="{centre:.1f}" y="{label_y:.1f}" '
                f'fill="{colour}" font-size="15" '
                f'font-weight="bold" text-anchor="middle">'
                f"{label} {_exact(value)}%</text>"
            )
        # X-axis: colour word (in its channel colour) over
        # the representative wavelength, per tester ask.
        marks.append(
            f'<text x="{centre:.1f}" y="{height - 30}" '
            f'fill="{colour}" font-size="14" '
            f'font-weight="bold" text-anchor="middle">'
            f'{channel.capitalize()}</text>'
            f'<text x="{centre:.1f}" y="{height - 12}" '
            f'fill="#9aa3b2" font-size="12" '
            f'text-anchor="middle">'
            f'{_WAVELENGTH_NM[channel]} nm</text>'
        )
    # Count-aware caption: never claim three points (or a
    # connecting curve) when channels are missing. Edge
    # anchors sit at 0, never extra channels.
    if values["blue"] is not None and values["red"] is not None:
        anchor_text = "; edges anchor at 0"
    elif values["blue"] is not None:
        anchor_text = "; left edge anchors at 0"
    elif values["red"] is not None:
        anchor_text = "; right edge anchors at 0"
    else:
        anchor_text = ""
    reported = len(present)
    if reported == 3:
        caption_text = (
            "Seneye reports only B/G/R %; curve connects "
            "those three reported points" + anchor_text +
            "; points at representative wavelengths (blue 450 nm, "
            "green 530 nm, red 660 nm), not a measured "
            "wavelength spectrum"
        )
    elif reported == 2 and values["green"] is not None:
        # Two neighbouring channels (B+G or G+R) connect;
        # B+R with green missing must not claim a curve
        # across it just because both edge anchors drew.
        caption_text = (
            "Seneye reports only B/G/R %; curve connects "
            "the two reported points" + anchor_text +
            "; points at representative wavelengths (blue 450 nm, "
            "green 530 nm, red 660 nm), not a measured "
            "wavelength spectrum"
        )
    elif reported == 2:
        caption_text = (
            "Seneye reports only B/G/R %; only the two "
            "reported points are shown, no curve across "
            "the missing channel" + anchor_text +
            "; points at representative wavelengths (blue 450 nm, "
            "green 530 nm, red 660 nm), not a measured "
            "wavelength spectrum"
        )
    elif reported == 1:
        caption_text = (
            "Seneye reports only B/G/R %; only the one "
            "reported point is shown" + anchor_text +
            "; points at representative wavelengths (blue 450 nm, "
            "green 530 nm, red 660 nm), not a measured "
            "wavelength spectrum"
        )
    else:
        caption_text = (
            "Seneye reports only B/G/R %; no reported "
            "points to show, not a measured wavelength "
            "spectrum"
        )
    if reading.measured_at is not None:
        caption_text += (
            f" · measured {reading.measured_at.isoformat()}"
        )
    if reading.values_unchanged_since is not None:
        caption_text += (
            " · values unchanged since "
            f"{reading.values_unchanged_since.isoformat()}"
        )
    caption = (
        f'<text x="{left}" y="20" fill="#9aa3b2" font-size="12">'
        f"{html.escape(caption_text)}</text>"
    )
    safe_title = html.escape(title)
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" '
        f'height="{height}" viewBox="0 0 {width} {height}">'
        f"<title>{safe_title}</title>"
        f'<rect width="{width}" height="{height}" fill="#14171d"/>'
        f'<defs><linearGradient id="seneye-spectrum-gradient" '
        f'x1="{left}" y1="0" x2="{width - right}" '
        f'y2="0" gradientUnits="userSpaceOnUse">'
        f'<stop offset="0" stop-color="#7e57c2"/>'
        f'<stop offset="0.167" stop-color="#42a5f5"/>'
        f'<stop offset="0.433" stop-color="#66bb6a"/>'
        f'<stop offset="0.867" stop-color="#ef5350"/>'
        f'<stop offset="1" stop-color="#b71c1c"/>'
        f'</linearGradient></defs>'
        + caption
        + "".join(grid)
        + curve
        + anchors
        + "".join(marks)
        + "</svg>"
    )
    return svg.encode("utf-8")


# ------------------------------------------------------------------
# Website client
# ------------------------------------------------------------------


class SeneyeWebClient:
    """Read-only seneye.me session for spectrum data only.

    ``session`` is a dedicated aiohttp session (own cookie jar,
    created by the integration, closed on unload). The session
    is reused across polls; re-login happens only when the
    website says the session is gone, once per fetch attempt.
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
        self._base_url: str | None = None  # seneye.me/<username>/
        self._boards: list[_Board] = []
        self._discovered_at: datetime | None = None
        self._lock = asyncio.Lock()
        self._shell_html = ""
        # Counts only (no names/ids): diagnostics for a
        # spectrum that could not be matched to a tank.
        self.last_assignment: dict[str, int] = {}
        # Built-in debug logger capture: raw board/widget
        # payloads of the current spectrum fetch, only
        # while capture is on; redacted by the logger.
        self.debug_capture_enabled = False
        self.debug_payloads: list[dict[str, Any]] = []

    def _scrub(self, text: str) -> str:
        return scrub_secrets(text, self._email, self._password)

    async def async_close(self) -> None:
        close = getattr(self._session, "close", None)
        if callable(close):
            try:
                await close()
            except Exception:
                pass

    async def _request(
        self,
        method: str,
        url: str,
        *,
        data: dict[str, str] | None = None,
    ) -> tuple[int, str, str]:
        """One request. Returns (status, final_url, body_text).

        Redirects are followed manually, validating every hop
        against _ALLOWED_HOSTS before it is requested. With
        allow_redirects=True a 307/308 from a Seneye host could
        re-POST the login/SAML body to an off-host Location
        without ever being checked; here an untrusted hop is
        refused and nothing is sent there. An http hop to an
        allowed host is upgraded to https first, so a preserved
        307/308 body only ever travels over https to Seneye.
        """
        normalized = _normalize_allowed_url(url)
        if normalized is None:
            raise SeneyeWebError("Seneye website URL was not trusted")
        url = normalized
        try:
            for _hop in range(_MAX_REDIRECTS + 1):
                request = (
                    self._session.post
                    if method == "POST"
                    else self._session.get
                )
                async with request(
                    url,
                    data=data,
                    timeout=self._timeout,
                    allow_redirects=False,
                ) as response:
                    status = int(response.status)
                    location = None
                    if status in (301, 302, 303, 307, 308):
                        headers = getattr(response, "headers", {}) or {}
                        location = headers.get("Location") or headers.get(
                            "location"
                        )
                    if not location:
                        body = await self._read_body(response)
                        return status, url, body
                target = _normalize_allowed_url(
                    urljoin(url, location)
                )
                if target is None:
                    raise SeneyeWebError(
                        "Seneye website redirected somewhere untrusted"
                    )
                if status == 303 or (
                    status in (301, 302) and method == "POST"
                ):
                    # Browser behaviour: the follow-up is a GET
                    # with no body.
                    method, data = "GET", None
                # 307/308 preserve method + body, but only ever
                # to an allowed host (checked above).
                url = target
            raise SeneyeWebError(
                "Seneye website redirected too many times"
            )
        except SeneyeWebError:
            raise
        except Exception as err:
            raise SeneyeWebError(
                self._scrub(f"Could not reach seneye.me: {err}")
            ) from None

    async def _read_body(self, response: Any) -> str:
        content = getattr(response, "content", None)
        iter_chunked = getattr(content, "iter_chunked", None)
        if callable(iter_chunked):
            body = bytearray()
            async for chunk in iter_chunked(64 * 1024):
                body.extend(chunk)
                if len(body) > _MAX_BODY_BYTES:
                    raise SeneyeWebError(
                        "Seneye website response was too large"
                    )
            return body.decode("utf-8", errors="replace")
        text = await response.text()
        if len(text) > _MAX_BODY_BYTES:
            raise SeneyeWebError("Seneye website response was too large")
        return text

    def _looks_logged_in(self, url: str, body: str) -> bool:
        # Landing on seneye.me/<username>/ with no login form is
        # the dashboard shell, whatever markup it carries.
        if username_from_url(url) is None:
            return False
        form = self._pick_form(body)
        return form is None or "password" not in form["types"].values()

    async def _async_login(self) -> None:
        """SAML login dance, following forms like a browser.

        GET seneye.me/login -> SSO login form (username/password)
        -> SAMLResponse form -> POST to the seneye.me ACS ->
        landing on seneye.me/<username>/.

        SeneyeWebAuthError only when the site really rejects
        the credentials: a 401/403 answering the credential
        POST, or the password form coming back with a login
        error after the credentials were submitted. A 5xx,
        maintenance page, other error status or a changed
        layout is SeneyeWebError, so a website problem never
        starts a reauthentication flow for a good password.
        """
        self._base_url = None
        self._boards = []
        self._discovered_at = None
        submitted_credentials = False
        status, url, body = await self._request("GET", _LOGIN_URL)
        for _step in range(_MAX_FORM_STEPS):
            if status >= 400:
                if (
                    status in (401, 403)
                    and submitted_credentials
                    and "password" in body.lower()
                ):
                    raise SeneyeWebAuthError(
                        "seneye.me rejected the website login"
                    )
                raise SeneyeWebError(
                    f"seneye.me login page failed (HTTP {status})"
                )
            if self._looks_logged_in(url, body):
                username = username_from_url(url)
                self._base_url = f"{WEB_BASE}/{quote(username, safe='')}/"
                self._shell_html = body
                return
            form = self._pick_form(body)
            if form is None:
                break
            if submitted_credentials and "password" in (
                form["types"].values()
            ):
                # Back at the password form after submitting:
                # only an explicit login error proves the
                # credentials were rejected. A bare form again
                # is a layout/session problem, not a password
                # problem.
                lowered = body.lower()
                if any(
                    marker in lowered
                    for marker in (
                        "invalid",
                        "incorrect",
                        "wrong password",
                        "login failed",
                        "authentication failed",
                        "credentials",
                    )
                ):
                    raise SeneyeWebAuthError(
                        "seneye.me rejected the website login"
                    )
                break
            # Form may live on www.seneye.com and post to
            # accounts.seneye.com (live chain); an http action
            # to a Seneye host upgrades to https, anything
            # off-host is refused before credentials are filled.
            action = _normalize_allowed_url(
                urljoin(url, form["action"] or url)
            )
            if action is None:
                raise SeneyeWebError(
                    "Seneye login form pointed somewhere untrusted"
                )
            fields = dict(form["inputs"])
            self._fill_credentials(form, fields)
            if "password" in form["types"].values():
                submitted_credentials = True
            if form["method"] == "post":
                status, url, body = await self._request(
                    "POST", action, data=fields
                )
            else:
                status, url, body = await self._request("GET", action)
        raise SeneyeWebError(
            "seneye.me website login did not reach the dashboard "
            "(site layout or session problem, not a rejected "
            "password)"
        )

    @staticmethod
    def _pick_form(body: str) -> dict[str, Any] | None:
        """The login or SAML form on a page, if there is one."""
        forms = parse_forms(body)
        for form in forms:
            if "SAMLResponse" in form["inputs"]:
                return form
        for form in forms:
            if "password" in form["types"].values():
                return form
        for form in forms:
            if "login" in (form["action"] or "").lower():
                return form
        return None

    def _fill_credentials(
        self, form: dict[str, Any], fields: dict[str, str]
    ) -> None:
        for name, field_type in form["types"].items():
            lowered = name.lower()
            if field_type == "password" or lowered == "password":
                fields[name] = self._password
            elif lowered in ("username", "user", "email", "login"):
                fields[name] = self._email

    async def _async_discover(self, *, force: bool = False) -> None:
        """Find boards/widgets. Cached; see _DISCOVERY_TTL."""
        now = datetime.now(timezone.utc)
        if (
            not force
            and self._boards
            and self._discovered_at is not None
            and now - self._discovered_at < _DISCOVERY_TTL
        ):
            return
        if self._base_url is None:
            await self._async_login()
        shell = getattr(self, "_shell_html", "")
        if not shell or force:
            status, url, shell = await self._request(
                "GET", self._base_url
            )
            self._check_auth(status, url, shell)
        shell_boards = parse_shell_boards(shell)
        if not shell_boards:
            # No fragments in the shell: try the account devices
            # page, then a bare board init, before giving up.
            for path in ("customer/devices/",):
                try:
                    _status, _url, page = await self._request(
                        "GET", urljoin(WEB_BASE + "/", path)
                    )
                except SeneyeWebError:
                    continue
                shell_boards = parse_shell_boards(page)
                if shell_boards:
                    break
        boards: list[_Board] = []
        if shell_boards:
            failures: list[SeneyeWebError] = []
            for board_id, board_name in shell_boards:
                try:
                    boards.append(
                        await self._async_board(
                            board_id, board_name
                        )
                    )
                except SeneyeWebError as err:
                    # One board's init failure must not kill
                    # every other tank's spectrum. The failed
                    # board's tank is left unassigned, which
                    # triggers a rediscovery on the next
                    # fetch (see _async_fetch_once).
                    failures.append(err)
                    _LOGGER.debug(
                        "Seneye spectrum board %s failed to "
                        "initialise; other boards continue",
                        board_id,
                    )
            if not boards and failures:
                # Nothing initialised at all: keep the real
                # error (an auth failure still earns its one
                # re-login) instead of a generic no-widget.
                for err in failures:
                    if isinstance(
                        err,
                        (SeneyeWebAuthError, SeneyeWebSessionError),
                    ):
                        raise err
                raise failures[0]
        else:
            board = await self._async_board(None)
            if board.widgets:
                boards.append(board)
        if not any(
            widget.kind in ("par", "lux")
            for board in boards
            for widget in board.widgets
        ):
            raise SeneyeWebError(
                "No PAR/LUX spectrum widget found on seneye.me"
            )
        self._boards = boards
        self._discovered_at = now
        self._shell_html = ""

    async def _async_board(
        self, board_id: str | None, name: str | None = None
    ) -> _Board:
        url = f"{self._base_url}dashboard/board/init"
        if board_id is not None:
            url += f"?p={quote(board_id, safe='')}"
        status, final_url, body = await self._request("GET", url)
        self._check_auth(status, final_url, body)
        if status != 200:
            raise SeneyeWebError(
                f"seneye.me board request failed (HTTP {status})"
            )
        try:
            payload = json.loads(body)
        except ValueError:
            raise SeneyeWebError(
                "seneye.me board answer was not JSON"
            ) from None
        if self.debug_capture_enabled:
            self.debug_payloads.append({
                "kind": "board_init",
                "status": status,
                "payload": payload,
            })
        board = _Board(board_id=board_id or "", name=name)
        board.widgets = parse_board_widgets(payload)
        board.identity_ids, board.identity_names = _board_identity(
            payload
        )
        return board

    def _check_auth(self, status: int, url: str, body: str) -> None:
        if status in (401, 403):
            raise SeneyeWebSessionError(
                f"seneye.me session rejected (HTTP {status})"
            )
        if status >= 400:
            return
        if "loginuserpass" in url or (
            self._pick_form(body) is not None
            and "password" in body.lower()
            and "dashboard/board" not in body
        ):
            raise SeneyeWebSessionError("seneye.me session expired")

    async def _async_widget_payload(self, widget: _Widget) -> Any:
        url = (
            f"{self._base_url}dashboard/widget/rest"
            f"?id={quote(widget.entity_id, safe='')}"
            f"&a=load&p%5Bperiod%5D=t"
        )
        status, final_url, body = await self._request("GET", url)
        self._check_auth(status, final_url, body)
        if status != 200:
            raise SeneyeWebError(
                f"seneye.me widget request failed (HTTP {status})"
            )
        try:
            payload = json.loads(body)
        except ValueError:
            raise SeneyeWebError(
                "seneye.me widget answer was not JSON"
            ) from None
        if self.debug_capture_enabled:
            self.debug_payloads.append({
                "kind": f"widget_{widget.kind or 'unknown'}",
                "status": status,
                "payload": payload,
            })
        return payload

    async def _async_fetch_boards(
        self,
    ) -> list[tuple[_Board, SpectrumReading]]:
        results: list[tuple[_Board, SpectrumReading]] = []
        for board in self._boards:
            # Fetch both widgets: each widget's points carry
            # their own r/g/b, titled only by that widget.
            # PAR stays the primary reading (existing entities
            # unchanged) with a distinct LUX reading beside
            # it; LUX alone is the primary, titled Lux, with
            # no duplicate copy.
            by_kind: dict[str, SpectrumReading] = {}
            for kind in ("par", "lux", "kelvin"):
                candidates = [
                    w for w in board.widgets if w.kind == kind
                ]
                if len(candidates) > 1:
                    # Several widgets of one kind on a board:
                    # only one whose own identity matches this
                    # board may be used; picking the first
                    # could read another tank's widget.
                    candidates = [
                        w for w in candidates
                        if w.identity_ids & board.identity_ids
                        or (
                            board.name
                            and board.name.casefold()
                            in {
                                n.casefold()
                                for n in w.identity_names
                            }
                        )
                    ]
                widget = (
                    candidates[0] if len(candidates) == 1 else None
                )
                if kind == "kelvin":
                    kelvin_widget = widget
                    continue
                if widget is None:
                    continue
                try:
                    payload = await self._async_widget_payload(widget)
                except (SeneyeWebAuthError, SeneyeWebSessionError):
                    raise  # one re-login is worth trying
                except SeneyeWebError:
                    # One widget failing must not lose the other.
                    continue
                point = parse_spectrum_point(payload, kind)
                if point is not None:
                    by_kind[kind] = point
            reading = by_kind.get("par") or by_kind.get("lux")
            if reading is None:
                continue
            if reading.source == "par" and "lux" in by_kind:
                reading.lux_reading = by_kind["lux"]
            if kelvin_widget is not None:
                try:
                    payload = await self._async_widget_payload(
                        kelvin_widget
                    )
                    _kelvin, colour, kelvin_at = parse_kelvin_point(
                        payload
                    )
                    reading.kelvin_colour = colour
                    reading.kelvin_measured_at = kelvin_at
                except SeneyeWebError:
                    # Kelvin colour is a bonus; r/g/b already in hand.
                    pass
            fetched_at = datetime.now(timezone.utc)
            reading.fetched_at = fetched_at
            if reading.lux_reading is not None:
                reading.lux_reading.fetched_at = fetched_at
            results.append((board, reading))
        if not results:
            raise SeneyeWebError(
                "seneye.me widgets carried no spectrum points"
            )
        return results

    async def async_fetch_spectrum(
        self, devices: list[dict[str, Any]]
    ) -> dict[str, SpectrumReading]:
        """Latest spectrum per device_id. Raises SeneyeWebError.

        ``devices`` is plain data from the coordinator:
        [{device_id, name, model, type_code}]. Boards are
        attributed by identity only (see assign_boards); the
        reading values play no part in matching. One re-login
        is attempted if the session has expired; never more.
        """
        async with self._lock:
            if self.debug_capture_enabled:
                self.debug_payloads = []
            try:
                return await self._async_fetch_once(devices)
            except SeneyeWebSessionError:
                _LOGGER.debug(
                    "seneye.me session expired; logging in once more"
                )
                self._base_url = None
                self._boards = []
                self._discovered_at = None
                return await self._async_fetch_once(devices)

    async def _async_fetch_once(
        self, devices: list[dict[str, Any]]
    ) -> dict[str, SpectrumReading]:
        await self._async_discover()
        boards = await self._async_fetch_boards()
        assigned = assign_boards(boards, devices)
        eligible_ids = {
            str(device.get("device_id") or "")
            for device in devices
            if str(device.get("device_id") or "")
        }
        if eligible_ids - set(assigned):
            # Any eligible tank unassigned — not just all of
            # them — may mean discovery is stale: a tank
            # added/renamed since the cached shell, or one
            # board's init failed while others succeeded.
            # Returning the partial assignment here would
            # strand that tank behind the 6-hour discovery
            # cache, so rediscover once and try again.
            try:
                await self._async_discover(force=True)
                boards = await self._async_fetch_boards()
            except (SeneyeWebAuthError, SeneyeWebSessionError):
                raise  # one re-login is worth trying
            except SeneyeWebError:
                if not assigned:
                    raise
                # Rediscovery failed but the first pass
                # already proved some tanks' spectrum:
                # keep that fresh partial data rather than
                # losing every tank to the retry.
                _LOGGER.debug(
                    "Seneye spectrum rediscovery failed; "
                    "keeping the tanks already matched"
                )
            else:
                # Merge over the first pass: a board that
                # transiently failed on rediscovery must
                # not unassign a tank just matched.
                assigned = {
                    **assigned,
                    **assign_boards(boards, devices),
                }
        self.last_assignment = {
            "boards": len(boards),
            "assigned": len(assigned),
            "unassigned": len(eligible_ids - set(assigned)),
        }
        if not assigned:
            raise SeneyeWebError(
                "Could not match seneye.me spectrum to a tank "
                "by board identity (tank name or device id); "
                "spectrum left unattributed rather than guessed"
            )
        return assigned
