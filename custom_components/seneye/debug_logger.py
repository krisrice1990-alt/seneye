"""Built-in debug logger: bounded, redacted poll capture.

Configure -> Readings -> Debug logger (default off). While
on, each poll and each spectrum fetch records one entry:
timestamps, endpoint, the raw Seneye payloads, the parsed
readings and any error. Entries live in a small in-memory
ring buffer and ride along in the diagnostics download, so
a reporter never has to find Home Assistant's own debug
logging: turn it on, wait two polls, download diagnostics,
attach, turn it off. Turning it off keeps the capture (the
download can happen after); a restart/reload clears it.

Credentials, tokens, emails, device/board/widget ids, tank
names and slide serials are redacted before anything is
stored. Pure module (no Home Assistant imports) so capture
and redaction are unit-testable offline.
"""

from __future__ import annotations

import json
import re
from collections import deque
from datetime import datetime, timezone
from typing import Any

try:  # Normal package imports inside Home Assistant.
    from .api import scrub_secrets
except ImportError:  # pragma: no cover - standalone unit tests
    from api import scrub_secrets  # type: ignore[no-redef]

REDACTED = "**REDACTED**"

# Ring bounds: enough polls to catch a lights-off stretch,
# small enough to attach to an issue.
MAX_ENTRIES = 20
MAX_TOTAL_BYTES = 256 * 1024
_MAX_STRING = 2000
_MAX_LIST = 60
_MAX_DICT = 80
_MAX_DEPTH = 8

# Keys whose values never enter the capture, whatever shape
# Seneye sends them in. "id" covers device/board/widget ids;
# name/description are tank names.
_SENSITIVE_KEYS = {
    "authorization",
    "board_id",
    "cookie",
    "description",
    "device_id",
    "email",
    "entity_id",
    "id",
    "name",
    "password",
    "pwd",
    "serial",
    "session",
    "slide_serial",
    "token",
    "user",
    "username",
    "widget_id",
}

_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def redact_payload(
    value: Any,
    email: str | None = None,
    password: str | None = None,
    *,
    _depth: int = 0,
) -> Any:
    """Deep-copy plain data with secrets/ids out, size capped."""
    if _depth > _MAX_DEPTH:
        return "<truncated: too deep>"
    if isinstance(value, str):
        # Cap before scrubbing: scrub regexes over a huge
        # string are slow, and nothing past the cap is kept.
        text = value[: _MAX_STRING * 2]
        text = scrub_secrets(text, email, password)
        text = _EMAIL_RE.sub(REDACTED, text)
        if len(text) > _MAX_STRING:
            text = text[:_MAX_STRING] + "<truncated>"
        return text
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for key, item in list(value.items())[:_MAX_DICT]:
            clean_key = redact_payload(
                str(key), email, password, _depth=_depth + 1
            )
            if str(key).strip().lower() in _SENSITIVE_KEYS:
                out[clean_key] = REDACTED
            else:
                out[clean_key] = redact_payload(
                    item, email, password, _depth=_depth + 1
                )
        if len(value) > _MAX_DICT:
            out["<truncated_keys>"] = len(value) - _MAX_DICT
        return out
    if isinstance(value, (list, tuple)):
        items = [
            redact_payload(item, email, password, _depth=_depth + 1)
            for item in list(value)[:_MAX_LIST]
        ]
        if len(value) > _MAX_LIST:
            items.append(
                f"<truncated: {len(value) - _MAX_LIST} more>"
            )
        return items
    if isinstance(value, (bool, int, float)) or value is None:
        return value
    # Datetimes and anything exotic: text form, scrubbed.
    return redact_payload(
        str(value), email, password, _depth=_depth + 1
    )


def _entry_bytes(entry: dict[str, Any]) -> int:
    try:
        return len(json.dumps(entry, default=str).encode())
    except (TypeError, ValueError):
        return MAX_TOTAL_BYTES + 1


class DebugLogger:
    """Ring buffer of redacted poll/spectrum captures."""

    def __init__(
        self,
        email: str | None = None,
        password: str | None = None,
        *,
        enabled: bool = False,
    ) -> None:
        self._email = email
        self._password = password
        self.enabled = bool(enabled)
        self._entries: deque[dict[str, Any]] = deque(
            maxlen=MAX_ENTRIES
        )

    def set_enabled(self, enabled: bool) -> None:
        """Toggle capture. Turning off keeps what was captured."""
        self.enabled = bool(enabled)

    def record(self, entry: dict[str, Any]) -> None:
        """Store one redacted entry; no-op while off."""
        if not self.enabled:
            return
        clean = redact_payload(entry, self._email, self._password)
        if not isinstance(clean, dict):
            clean = {"entry": clean}
        clean.setdefault(
            "captured_at",
            datetime.now(timezone.utc).isoformat(),
        )
        if _entry_bytes(clean) > MAX_TOTAL_BYTES:
            # One huge payload must not evict everything or
            # bloat diagnostics: keep the summary, drop raw.
            clean = {
                key: value
                for key, value in clean.items()
                if key not in ("raw_payloads", "payload")
            }
            clean["raw_payloads"] = (
                "<dropped: entry over size cap>"
            )
        self._entries.append(clean)
        while (
            len(self._entries) > 1
            and sum(_entry_bytes(e) for e in self._entries)
            > MAX_TOTAL_BYTES
        ):
            self._entries.popleft()

    def snapshot(self) -> dict[str, Any]:
        """Diagnostics section: state + captured entries."""
        return {
            "enabled": self.enabled,
            "entry_count": len(self._entries),
            "max_entries": MAX_ENTRIES,
            "max_bytes": MAX_TOTAL_BYTES,
            "note": (
                "In-memory capture from Configure -> Readings "
                "-> Debug logger. Credentials, tokens, emails, "
                "device/board ids, tank names and slide "
                "serials are redacted. Cleared on restart/"
                "reload; turning the logger off keeps the "
                "capture for the diagnostics download."
            ),
            "entries": list(self._entries),
        }
