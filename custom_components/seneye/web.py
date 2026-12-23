"""Seneye website (seneye.me) spectrum client.

The official API sends no colour data. The seneye.me dashboard
does: its PAR/LUX widget history points carry ``r``/``g``/``b``
percentages, and the Kelvin widget points carry a hex colour.
That is where seneye.me's spectrum curve comes from:

    [[400, 0], [465, b], [545, g], [620, r], [700, 0]]  (nm, %)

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
from the existing config entry only and are never logged;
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
from dataclasses import dataclass, field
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


class SeneyeWebError(Exception):
    """Website spectrum fetch failed (contained by coordinator)."""


class SeneyeWebAuthError(SeneyeWebError):
    """Website session is gone; one re-login is worth trying."""


@dataclass
class SpectrumReading:
    """Latest light spectrum point for one tank."""

    red: float
    green: float
    blue: float
    measured_at: datetime | None = None
    kelvin_colour: str | None = None  # "#rrggbb" from Kelvin widget
    source: str = "par"  # widget the r/g/b rode in on: par/lux
    source_value: float | None = None
    kelvin_value: float | None = None
    # Distinct LUX-widget spectrum, only when the board exposes
    # both widgets and this reading came from PAR. When LUX is
    # the fallback source this stays None — the primary entities
    # already show that data, and a second copy would be a fake
    # duplicate, not a lux spectrum.
    lux_reading: "SpectrumReading | None" = None


@dataclass
class _Widget:
    entity_id: str
    title: str
    kind: str | None  # "par" / "lux" / "kelvin" / None
    hints: set[str] = field(default_factory=set)


@dataclass
class _Board:
    board_id: str
    widgets: list[_Widget] = field(default_factory=list)
    hints: set[str] = field(default_factory=set)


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


def _is_allowed_url(url: str) -> bool:
    return _normalize_allowed_url(url) is not None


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


def _hints_from(raw: dict) -> set[str]:
    """Device-identifying strings a payload may carry, if any."""
    hints: set[str] = set()
    for key, value in raw.items():
        lowered = str(key).lower()
        if any(
            token in lowered
            for token in ("device", "sud", "tank", "description", "name")
        ) and isinstance(value, (str, int)):
            text = str(value).strip()
            if text and len(text) <= 128:
                hints.add(text)
                hints.add(text.lower())
    return hints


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
            widgets.append(
                _Widget(
                    entity_id=entity_id,
                    title=title,
                    kind=classify_widget(title),
                    hints=_hints_from(raw),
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


def _latest_point(points: list[dict], required: tuple[str, ...]):
    """Newest point (max x) carrying every required key, or None."""
    best = None
    best_x = None
    for point in points:
        if any(key not in point for key in required):
            continue
        x = _to_float(point.get("x"))
        if x is None:
            x = 0.0
        if best_x is None or x >= best_x:
            best, best_x = point, x
    return best


def parse_spectrum_point(payload: Any, source: str) -> SpectrumReading | None:
    """Latest r/g/b percentages from a PAR/LUX widget payload."""
    point = _latest_point(_points(payload), ("r", "g", "b"))
    if point is None:
        return None
    values = [_to_float(point.get(key)) for key in ("r", "g", "b")]
    if any(v is None or not 0 <= v <= 100 for v in values):
        return None
    measured_at = None
    epoch = _to_float(point.get("x"))
    if epoch is not None and 0 < epoch < 4_102_444_800:
        measured_at = datetime.fromtimestamp(epoch, tz=timezone.utc)
    return SpectrumReading(
        red=values[0],
        green=values[1],
        blue=values[2],
        measured_at=measured_at,
        source=source,
        source_value=_to_float(point.get("y")),
    )


def parse_kelvin_point(payload: Any) -> tuple[float | None, str | None]:
    """Latest (kelvin, "#rrggbb") from a Kelvin widget payload."""
    point = _latest_point(_points(payload), ("c",))
    if point is None:
        point = _latest_point(_points(payload), ("y",))
    if point is None:
        return None, None
    colour = point.get("c")
    if isinstance(colour, str) and _HEX_COLOUR.match(
        colour.strip().lstrip("#")
    ):
        colour = "#" + colour.strip().lstrip("#").lower()
    else:
        colour = None
    return _to_float(point.get("y")), colour


def _value_score(board_value: float | None, device_value: Any) -> float:
    """How well a widget's latest value matches a device reading."""
    device_number = _to_float(device_value)
    if board_value is None or device_number is None:
        return 0.0
    scale = max(abs(board_value), abs(device_number), 1.0)
    relative = abs(board_value - device_number) / scale
    if relative <= 0.02:
        return 30.0
    if relative <= 0.10:
        return 15.0
    if relative <= 0.25:
        return 5.0
    return 0.0


# Board matching thresholds. A value match scores 30 (exact),
# 15 (within 10%) or 5 (within 25%); a device id/name hint is
# 100. Assignment needs real evidence, not the weakest signal:
# a lone 25%-off value (5) or a lone 10%-off value (15) never
# assigns, and the winner must beat the next-best tank by a
# clear margin — two dark tanks (PAR 0, Kelvin 0) score
# identically against two dark boards, and picking either
# would be a guess, so ties stay unassigned.
_MATCH_MIN_SCORE = 30.0
_MATCH_MARGIN = 15.0


def assign_boards(
    boards: list[tuple[_Board, SpectrumReading]],
    devices: list[dict[str, Any]],
) -> dict[str, SpectrumReading]:
    """Match website boards to API devices, never guessing a tank.

    A board is assigned only on clear evidence: a device
    id/name hint in the payload, the widget's latest
    PAR/LUX/Kelvin values matching that device's API readings
    strongly (score >= _MATCH_MIN_SCORE) and by a clear margin
    over the next-best tank, or there being exactly one
    eligible tank and one board. Ties and weak-only matches
    are left unassigned (spectrum unavailable) rather than put
    on the wrong tank.
    """
    single_pair = len(devices) == 1 and len(boards) == 1
    # Per board: its best device, only if the evidence is
    # strong and unambiguous.
    candidates: list[tuple[float, str, SpectrumReading]] = []
    for board, reading in boards:
        hints = set(board.hints)
        for widget in board.widgets:
            hints |= widget.hints
        scores: list[tuple[float, str]] = []
        for device in devices:
            device_id = str(device.get("device_id") or "")
            if not device_id:
                continue
            score = 0.0
            name = str(device.get("name") or "").strip()
            if device_id in hints or (
                name and (name in hints or name.lower() in hints)
            ):
                score += 100.0
            if reading.source == "par":
                score += _value_score(
                    reading.source_value, device.get("par")
                )
            elif reading.source == "lux":
                score += _value_score(
                    reading.source_value, device.get("lux")
                )
            if reading.lux_reading is not None:
                score += _value_score(
                    reading.lux_reading.source_value,
                    device.get("lux"),
                )
            score += _value_score(
                reading.kelvin_value, device.get("kelvin")
            )
            scores.append((score, device_id))
        if not scores:
            continue
        scores.sort(key=lambda item: item[0], reverse=True)
        best_score, best_id = scores[0]
        next_score = scores[1][0] if len(scores) > 1 else 0.0
        if single_pair:
            candidates.append((best_score, best_id, reading))
        elif (
            best_score >= _MATCH_MIN_SCORE
            and best_score - next_score >= _MATCH_MARGIN
        ):
            candidates.append((best_score, best_id, reading))
    # Two boards claiming the same tank: only a clear winner
    # assigns; near-ties for one tank are a guess too.
    by_device: dict[str, list[tuple[float, SpectrumReading]]] = {}
    for score, device_id, reading in candidates:
        by_device.setdefault(device_id, []).append((score, reading))
    assigned: dict[str, SpectrumReading] = {}
    for device_id, claims in by_device.items():
        claims.sort(key=lambda item: item[0], reverse=True)
        if (
            len(claims) > 1
            and claims[0][0] - claims[1][0] < _MATCH_MARGIN
        ):
            continue
        assigned[device_id] = claims[0][1]
    return assigned


# Spectrum curve model. seneye.me's dashboard JS is behind
# login (the public bundle is libraries only, checked
# 2026-12-22), so its exact formula is not available. What is
# known: Seneye's own docs describe a three-point RGB graph
# with a human-eye response overlay and a PAR (photosynthesis)
# overlay, and tester screenshots of seneye.me (2026-12-22,
# R50 G100 B83) show the PAR curve with peaks ~450nm/~100 and
# ~660nm/~90 and a near-zero dip ~550nm, while the LUX curve
# is a single bell peaking ~550nm. The model below reproduces
# those shapes honestly as an approximation, not Seneye's
# formula: each channel is a Gaussian, weighted per curve.
# PAR weights follow chlorophyll absorption (blue/red used,
# green reflected); LUX weights are the photopic V(lambda)
# values at the channel centres (465/545/620nm).
_CURVE_CHANNELS = {
    # kind: ((centre_nm, channel, gain, sigma_nm), ...)
    "par": (
        (450, "blue", 1.20, 30),
        (550, "green", 0.04, 32),
        (660, "red", 1.80, 30),
    ),
    "lux": (
        (465, "blue", 0.073, 42),
        (545, "green", 0.95, 42),
        (620, "red", 0.381, 42),
    ),
}


def spectrum_curve_points(
    reading: SpectrumReading, kind: str | None = None
) -> list[tuple[int, float]]:
    """(nm, %) curve points 400-700 for a spectrum reading.

    ``kind`` is "par" (two-peak photosynthesis shape) or "lux"
    (single human-eye bell); defaults to the widget the
    reading came from. Values are capped at 100, not
    renormalised: a green-only light honestly shows a small
    PAR curve. Approximation of seneye.me's shapes — see
    _CURVE_CHANNELS.
    """
    channels = _CURVE_CHANNELS.get(
        kind or reading.source, _CURVE_CHANNELS["par"]
    )
    values = {
        "red": reading.red,
        "green": reading.green,
        "blue": reading.blue,
    }
    points = []
    for nm in range(400, 701, 5):
        total = 0.0
        for centre, channel, gain, sigma in channels:
            total += (
                values[channel]
                * gain
                * math.exp(-((nm - centre) ** 2) / (2 * sigma**2))
            )
        # Taper to zero at the 400/700nm edges, where the
        # visible band ends; peaks are untouched.
        edge = min(1.0, (nm - 400) / 30, (700 - nm) / 30)
        taper = edge * edge * (3 - 2 * edge)
        points.append((nm, min(100.0, total * taper)))
    return points


def spectrum_svg(
    reading: SpectrumReading,
    title: str = "Light spectrum",
    kind: str | None = None,
) -> bytes:
    """The spectrum curve as a standalone SVG image.

    PAR readings draw the two-peak photosynthesis shape, LUX
    readings the single human-eye bell, matching the shapes
    seneye.me shows (model in spectrum_curve_points). Served
    through an image entity: HA's markdown card strips inline
    SVG, so the curve cannot live in a markdown card.
    """
    kind = kind or reading.source
    if kind not in _CURVE_CHANNELS:
        kind = "par"
    width, height = 640, 320
    left, right, top, bottom = 48, 16, 28, 36
    plot_w = width - left - right
    plot_h = height - top - bottom

    def px(nm: float) -> float:
        return left + (nm - 400) / 300 * plot_w

    def py(pct: float) -> float:
        return top + (100 - max(0.0, min(100.0, pct))) / 100 * plot_h

    points = spectrum_curve_points(reading, kind)
    coords = [(px(nm), py(pct)) for nm, pct in points]
    path = f"M {coords[0][0]:.1f} {coords[0][1]:.1f}" + "".join(
        f" L {x:.1f} {y:.1f}" for x, y in coords[1:]
    )
    baseline = py(0)
    fill_path = (
        f"{path} L {coords[-1][0]:.1f} {baseline:.1f}"
        f" L {coords[0][0]:.1f} {baseline:.1f} Z"
    )
    grid = []
    for pct in (0, 50, 100):
        y = py(pct)
        grid.append(
            f'<line x1="{left}" y1="{y:.1f}" x2="{width - right}" '
            f'y2="{y:.1f}" stroke="#3a3f4a" stroke-width="1"/>'
            f'<text x="{left - 6}" y="{y + 4:.1f}" fill="#9aa3b2" '
            f'font-size="12" text-anchor="end">{pct}</text>'
        )
    ticks = (
        (400, 450, 550, 660, 700)
        if kind == "par"
        else (400, 465, 545, 620, 700)
    )
    for nm in ticks:
        x = px(nm)
        grid.append(
            f'<text x="{x:.1f}" y="{height - 12}" fill="#9aa3b2" '
            f'font-size="12" text-anchor="middle">{nm}</text>'
        )
    by_nm = dict(points)
    markers = []
    for centre, channel, _gain, _sigma in _CURVE_CHANNELS[kind]:
        colour = {
            "blue": "#42a5f5",
            "green": "#66bb6a",
            "red": "#ef5350",
        }[channel]
        label = channel[0].upper()
        # Marker sits on the drawn curve at the channel centre
        # and the label is the curve height there, so the number
        # matches the graph: the raw green channel can be 100%
        # (strongest channel) while the PAR curve dips near zero
        # at green, and labelling that dip "G 100%" read as a
        # bug (tester, 2026-12-22). The raw Seneye channel
        # percentages are captioned on the graph instead.
        curve_pct = by_nm.get(centre, 0.0)
        markers.append(
            f'<circle cx="{px(centre):.1f}" cy="{py(curve_pct):.1f}" '
            f'r="5" fill="{colour}"/>'
            f'<text x="{px(centre):.1f}" '
            f'y="{max(py(curve_pct) - 10, 14):.1f}" '
            f'fill="{colour}" font-size="13" font-weight="bold" '
            f'text-anchor="middle">{label} {curve_pct:.0f}%</text>'
        )
    caption = (
        f'<text x="{left}" y="18" fill="#9aa3b2" font-size="12">'
        f"Seneye R {reading.red:g}% · G {reading.green:g}% "
        f"· B {reading.blue:g}%</text>"
    )
    safe_title = html.escape(title)
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" '
        f'height="{height}" viewBox="0 0 {width} {height}">'
        f"<title>{safe_title}</title>"
        f'<rect width="{width}" height="{height}" fill="#14171d"/>'
        + caption
        + "".join(grid)
        + f'<path d="{fill_path}" fill="#7e57c2" fill-opacity="0.35"/>'
        + f'<path d="{path}" fill="none" stroke="#b39ddb" '
        f'stroke-width="3" stroke-linecap="round"/>'
        + "".join(markers)
        + f'<text x="{width - right}" y="{height - 12}" fill="#9aa3b2" '
        f'font-size="12" text-anchor="end">nm</text>'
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
        """
        self._base_url = None
        self._boards = []
        self._discovered_at = None
        status, url, body = await self._request("GET", _LOGIN_URL)
        for _step in range(_MAX_FORM_STEPS):
            if self._looks_logged_in(url, body):
                username = username_from_url(url)
                self._base_url = f"{WEB_BASE}/{quote(username, safe='')}/"
                self._shell_html = body
                return
            form = self._pick_form(body)
            if form is None:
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
            if form["method"] == "post":
                status, url, body = await self._request(
                    "POST", action, data=fields
                )
            else:
                status, url, body = await self._request("GET", action)
            if status in (401, 403) and "password" in body.lower():
                raise SeneyeWebAuthError(
                    "seneye.me rejected the website login"
                )
        raise SeneyeWebAuthError(
            "seneye.me website login did not reach the dashboard"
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
        board_ids = parse_board_ids(shell)
        if not board_ids:
            # No fragments in the shell: try the account devices
            # page, then a bare board init, before giving up.
            for path in ("customer/devices/",):
                try:
                    _status, _url, page = await self._request(
                        "GET", urljoin(WEB_BASE + "/", path)
                    )
                except SeneyeWebError:
                    continue
                board_ids = parse_board_ids(page)
                if board_ids:
                    break
        boards: list[_Board] = []
        if board_ids:
            for board_id in board_ids:
                boards.append(await self._async_board(board_id))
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

    async def _async_board(self, board_id: str | None) -> _Board:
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
        board = _Board(board_id=board_id or "")
        board.widgets = parse_board_widgets(payload)
        if isinstance(payload, dict):
            board.hints = _hints_from(payload)
        return board

    def _check_auth(self, status: int, url: str, body: str) -> None:
        if status in (401, 403):
            raise SeneyeWebAuthError(
                f"seneye.me session rejected (HTTP {status})"
            )
        if "loginuserpass" in url or (
            self._pick_form(body) is not None
            and "password" in body.lower()
            and "dashboard/board" not in body
        ):
            raise SeneyeWebAuthError("seneye.me session expired")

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
            return json.loads(body)
        except ValueError:
            raise SeneyeWebError(
                "seneye.me widget answer was not JSON"
            ) from None

    async def _async_fetch_boards(
        self,
    ) -> list[tuple[_Board, SpectrumReading]]:
        results: list[tuple[_Board, SpectrumReading]] = []
        for board in self._boards:
            # Fetch both widgets: seneye.me draws a spectrum
            # curve on PAR and on LUX, and each widget's points
            # carry their own r/g/b. PAR stays the primary
            # reading (existing entities unchanged); a distinct
            # LUX reading rides along as lux_reading. LUX alone
            # is still the fallback primary, with no duplicate.
            by_kind: dict[str, SpectrumReading] = {}
            for kind in ("par", "lux"):
                widget = next(
                    (w for w in board.widgets if w.kind == kind), None
                )
                if widget is None:
                    continue
                try:
                    payload = await self._async_widget_payload(widget)
                except SeneyeWebAuthError:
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
            kelvin_widget = next(
                (w for w in board.widgets if w.kind == "kelvin"), None
            )
            if kelvin_widget is not None:
                try:
                    payload = await self._async_widget_payload(
                        kelvin_widget
                    )
                    kelvin, colour = parse_kelvin_point(payload)
                    reading.kelvin_value = kelvin
                    reading.kelvin_colour = colour
                except SeneyeWebError:
                    # Kelvin colour is a bonus; r/g/b already in hand.
                    pass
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
        [{device_id, name, par, lux, kelvin}]. One re-login is
        attempted if the session has expired; never more.
        """
        async with self._lock:
            try:
                return await self._async_fetch_once(devices)
            except SeneyeWebAuthError:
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
        if not assigned and len(devices) > len(boards):
            # A tank may have been added since discovery; refresh
            # discovery once and try again before giving up.
            await self._async_discover(force=True)
            boards = await self._async_fetch_boards()
            assigned = assign_boards(boards, devices)
        if not assigned:
            raise SeneyeWebError(
                "Could not match seneye.me spectrum to a tank"
            )
        return assigned
