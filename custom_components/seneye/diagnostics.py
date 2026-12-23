"""Diagnostics download for Seneye.

Settings -> Devices & services -> Seneye -> three-dot menu
-> Download diagnostics. The account email and password are always
redacted, including where they might appear inside an error message
or a URL. The payload states plainly where credentials live: the
config entry and the settings-backup snapshot in Home Assistant
storage, which survives entry removal until cleared for all
accounts (see backup.py). Only the snapshot count and whether
this account has one are reported, never its contents. The
payload builder is a pure function so redaction is unit-testable
without Home Assistant.
"""

from __future__ import annotations

from typing import Any

try:  # Normal package imports inside Home Assistant.
    from .api import scrub_secrets
    from .const import CONF_EMAIL, CONF_PASSWORD, DOMAIN, VERSION
except ImportError:  # pragma: no cover - standalone unit tests load by path
    from api import scrub_secrets  # type: ignore[no-redef]
    from const import CONF_EMAIL, CONF_PASSWORD, DOMAIN, VERSION  # type: ignore[no-redef]

try:  # Home Assistant is present in production, absent in unit tests.
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant
    from homeassistant.loader import async_get_integration
except ImportError:  # pragma: no cover - exercised only outside HA
    ConfigEntry = Any  # type: ignore[assignment,misc]
    HomeAssistant = Any  # type: ignore[assignment,misc]
    async_get_integration = None  # type: ignore[assignment]

REDACTED = "**REDACTED**"


_SENSITIVE_KEYS = {
    "authorization",
    "email",
    "password",
    "pwd",
    "token",
    "user",
    "username",
}


def _scrub_any(
    value: Any, email: str | None, password: str | None
) -> Any:
    """Recursively scrub credentials out of plain data, keys too."""
    if isinstance(value, str):
        return scrub_secrets(value, email, password)
    if isinstance(value, dict):
        scrubbed: dict[Any, Any] = {}
        for key, item in value.items():
            clean_key = (
                scrub_secrets(key, email, password)
                if isinstance(key, str)
                else key
            )
            if isinstance(key, str) and key.lower() in _SENSITIVE_KEYS:
                scrubbed[clean_key] = REDACTED
            else:
                scrubbed[clean_key] = _scrub_any(item, email, password)
        return scrubbed
    if isinstance(value, (list, tuple)):
        return [_scrub_any(item, email, password) for item in value]
    return value


def build_diagnostics_payload(
    *,
    integration_version: str,
    home_assistant_version: str | None,
    config_data: dict[str, Any],
    config_options: dict[str, Any],
    snapshot: dict[str, Any],
    backup_account_count: int | None = None,
    backup_saved_for_this_account: bool | None = None,
) -> dict[str, Any]:
    """Build the diagnostics payload from plain data, credentials out."""
    email = config_data.get(CONF_EMAIL)
    email = email if isinstance(email, str) else None
    password = config_data.get(CONF_PASSWORD)
    password = password if isinstance(password, str) else None

    # Tweaked user limits are keyed by device id in the
    # options copy; diagnostics are meant to be shared, so
    # only the preset and counts are reported, never ids.
    options = dict(config_options)
    tweaks = options.get("range_tweaks")
    if isinstance(tweaks, dict):
        values = tweaks.get("values")
        options["range_tweaks"] = {
            "preset": tweaks.get("preset"),
            "device_count": (
                len(values) if isinstance(values, dict) else None
            ),
            "tweak_count": (
                sum(
                    len(lines)
                    for lines in values.values()
                    if isinstance(lines, dict)
                )
                if isinstance(values, dict)
                else None
            ),
        }

    redacted_data = {
        key: (
            REDACTED
            if key in (CONF_EMAIL, CONF_PASSWORD)
            else _scrub_any(value, email, password)
        )
        for key, value in config_data.items()
    }

    return {
        "integration": {
            "domain": DOMAIN,
            "version": integration_version,
            "home_assistant_version": home_assistant_version,
            "credentials": (
                "account email and password are stored in the config "
                "entry and in the settings-backup snapshot in Home "
                "Assistant storage (.storage/seneye.settings_backup), "
                "which survives entry removal until cleared for all "
                "accounts with the seneye.clear_settings_backup "
                "service or the config flow; both copies are "
                "redacted here and never logged"
            ),
        },
        "settings_backup": {
            "storage_key": "seneye.settings_backup",
            "saved_accounts": backup_account_count,
            "saved_for_this_account": (
                backup_saved_for_this_account
            ),
            "contents": "not included; holds the account login, "
            "options and tweaked user limits for restore",
        },
        "config_entry": {
            "data": redacted_data,
            "options": _scrub_any(options, email, password),
        },
        "connection": _scrub_any(
            dict(snapshot.get("connection", {})), email, password
        ),
        "spectrum": _scrub_any(
            snapshot.get("spectrum", {}), email, password
        ),
        "devices": _scrub_any(snapshot.get("devices"), email, password),
        # TEMPORARY (2026-12-21): remove once readings are proven.
        "debug_temporary": _scrub_any(
            snapshot.get("debug_temporary", {}), email, password
        ),
    }


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for one Seneye config entry."""
    coordinator = getattr(entry, "runtime_data", None)
    snapshot = coordinator.debug_snapshot() if coordinator is not None else {}

    # Fall back to the shipped const.VERSION, never a bare
    # "unknown" when the integration knows its own version.
    version = VERSION
    if async_get_integration is not None:
        try:
            integration = await async_get_integration(hass, DOMAIN)
            version = str(integration.version or VERSION)
        except Exception:  # diagnostics must never fail over a version
            version = VERSION

    # Backup presence only: count + this account, never contents.
    backup_count: int | None = None
    backup_saved: bool | None = None
    try:
        from .backup import async_load_snapshots, snapshot_key

        snapshots = await async_load_snapshots(hass)
        backup_count = len(snapshots)
        backup_saved = snapshot_key(dict(entry.data)) in snapshots
    except Exception:  # diagnostics must never fail over the backup
        backup_count = None
        backup_saved = None

    return build_diagnostics_payload(
        integration_version=version,
        home_assistant_version=getattr(hass.config, "version", None),
        config_data=dict(entry.data),
        config_options=dict(entry.options),
        snapshot=snapshot,
        backup_account_count=backup_count,
        backup_saved_for_this_account=backup_saved,
    )
