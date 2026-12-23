"""Saved settings snapshots, so a removed entry can be restored.

While an entry is set up, a snapshot of its login (email and
password), options (including tweaked user-limit values),
title and unique ID is saved to Home Assistant storage
(``.storage/seneye.settings_backup``), one snapshot per
account. Removing the config entry does NOT delete the
snapshot: if Seneye is added again, the config flow offers to
restore the saved settings instead of starting blank.

Because the snapshot holds the account password, it is never
logged, and deleting it is explicit: the
``seneye.clear_settings_backup`` service and the config
flow's delete option both delete the snapshots for ALL
accounts, not just one. Changing an entry's account email
deletes the old account's snapshot (setup then saves a fresh
one under the new email), so a stale login is never left
behind under an address the entry no longer uses.

All read/modify/write cycles run under one lock, so two
entries setting up (or a clear racing a save) cannot lose
each other's snapshots. Stored data is type-validated on
load: a corrupt snapshot is refused, never restored with
guessed types.
"""

from __future__ import annotations

import asyncio
import copy
import math
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .api import account_unique_id, normalize_email
from .const import (
    CONF_EMAIL,
    CONF_GRAPH_RANGES,
    CONF_PASSWORD,
    CONF_RANGE_TWEAKS,
    DOMAIN,
    serialize_range_tweaks,
    validate_graph_ranges,
    validate_range_tweaks,
)

_STORAGE_VERSION = 1
_STORAGE_KEY = f"{DOMAIN}.settings_backup"
_HASS_DATA_KEY = f"{DOMAIN}_settings_backup_store"
_LOCK_DATA_KEY = f"{DOMAIN}_settings_backup_lock"


def _store(hass: HomeAssistant) -> Store:
    """One Store per Home Assistant run, shared by all callers."""
    store = hass.data.get(_HASS_DATA_KEY)
    if store is None:
        store = Store(hass, _STORAGE_VERSION, _STORAGE_KEY)
        hass.data[_HASS_DATA_KEY] = store
    return store


def _lock(hass: HomeAssistant) -> asyncio.Lock:
    """One lock per Home Assistant run, shared by all callers."""
    lock = hass.data.get(_LOCK_DATA_KEY)
    if lock is None:
        lock = asyncio.Lock()
        hass.data[_LOCK_DATA_KEY] = lock
    return lock


def snapshot_key(data: dict[str, Any]) -> str:
    """Storage key for a snapshot: hash of the normalized email.

    Returns "" when there is no usable email, which never matches a
    stored key, so a corrupt snapshot is refused by the flow.
    """
    email = data.get(CONF_EMAIL) if isinstance(data, dict) else None
    if not isinstance(email, str) or not normalize_email(email):
        return ""
    return account_unique_id(email)


def _json_like(value: Any, depth: int = 0) -> bool:
    """True for plain JSON-shaped data (what storage can hold)."""
    if depth > 8:
        return False
    if value is None or isinstance(value, (bool, str)):
        return True
    if isinstance(value, int):
        return True
    if isinstance(value, float):
        return math.isfinite(value)
    if isinstance(value, list):
        return all(_json_like(item, depth + 1) for item in value)
    if isinstance(value, dict):
        return all(
            isinstance(key, str) and _json_like(item, depth + 1)
            for key, item in value.items()
        )
    return False


def validate_snapshot(raw: Any) -> dict[str, Any] | None:
    """A cleaned snapshot, or None if the stored data is corrupt.

    Restore trusts nothing about types: the login must be a
    usable email string and a non-empty password string,
    options a plain JSON-shaped dict, title/unique ID strings
    or absent. Anything else refuses the whole snapshot
    rather than restoring half-guessed settings. Only the
    email/password login is kept from ``data``; tweaked
    user-limit values inside the options are sanitized to
    known line keys with clamped numbers (or dropped).
    """
    if not isinstance(raw, dict):
        return None
    data = raw.get("data")
    if not isinstance(data, dict):
        return None
    email = data.get(CONF_EMAIL)
    password = data.get(CONF_PASSWORD)
    if (
        not isinstance(email, str)
        or "@" not in normalize_email(email)
        or not isinstance(password, str)
        or not password
    ):
        return None
    options = raw.get("options", {})
    if not isinstance(options, dict) or not _json_like(options):
        return None
    options = copy.deepcopy(options)
    tweaks = validate_range_tweaks(options.get(CONF_RANGE_TWEAKS))
    if tweaks:
        options[CONF_RANGE_TWEAKS] = tweaks
    else:
        options.pop(CONF_RANGE_TWEAKS, None)
    title = raw.get("title")
    if title is not None and not isinstance(title, str):
        return None
    unique_id = raw.get("unique_id")
    if unique_id is not None and (
        not isinstance(unique_id, str) or not unique_id
    ):
        return None
    return {
        "data": {CONF_EMAIL: email.strip(), CONF_PASSWORD: password},
        "options": options,
        "title": title,
        "unique_id": unique_id,
    }


async def _async_load_snapshots_unlocked(
    hass: HomeAssistant,
) -> dict[str, dict[str, Any]]:
    stored = await _store(hass).async_load()
    if not isinstance(stored, dict):
        return {}
    snapshots = stored.get("snapshots")
    if not isinstance(snapshots, dict):
        return {}
    cleaned: dict[str, dict[str, Any]] = {}
    for key, raw in snapshots.items():
        if not isinstance(key, str):
            continue
        snapshot = validate_snapshot(raw)
        # Identity check: the snapshot must belong to the
        # account its key claims.
        if snapshot is None or key != snapshot_key(snapshot["data"]):
            continue
        cleaned[key] = snapshot
    return cleaned


async def async_load_snapshots(
    hass: HomeAssistant,
) -> dict[str, dict[str, Any]]:
    """All saved snapshots, keyed by snapshot_key. Corrupt = none."""
    async with _lock(hass):
        return await _async_load_snapshots_unlocked(hass)


async def async_save_snapshot(
    hass: HomeAssistant,
    entry: Any,
    *,
    reset_range_tweaks: bool = False,
) -> None:
    """Save (or refresh) one entry's settings snapshot.

    The snapshot's copy of the options carries the current
    tweaked user-limit values from the coordinator, so a
    restore brings the tweaks back with the preset. When the
    entry is not set up (no coordinator), the options are
    saved as they stand. ``reset_range_tweaks`` is for an
    options save that just switched preset: the coordinator
    still holds the old preset's tweaks until the reload,
    and serialising them under the new preset would
    resurrect limits the switch was meant to reset.
    """
    # Build the snapshot inside the lock: concurrent saves
    # (two entries, or several number entities restoring
    # tweaks at once) must not construct from a stale view
    # and then overwrite a newer snapshot.
    async with _lock(hass):
        data = dict(entry.data or {}) if isinstance(
            getattr(entry, "data", None), dict
        ) else {}
        options = dict(entry.options or {}) if isinstance(
            getattr(entry, "options", None), dict
        ) else {}
        coordinator = getattr(entry, "runtime_data", None)
        range_values = getattr(coordinator, "range_values", None)
        if reset_range_tweaks:
            options.pop(CONF_RANGE_TWEAKS, None)
        elif isinstance(range_values, dict):
            tweaks = serialize_range_tweaks(
                range_values,
                validate_graph_ranges(options.get(CONF_GRAPH_RANGES)),
            )
            if tweaks:
                options[CONF_RANGE_TWEAKS] = tweaks
            else:
                # No tweaks (or a preset switch reset them): the
                # snapshot must not resurrect stale ones.
                options.pop(CONF_RANGE_TWEAKS, None)
        snapshot = validate_snapshot({
            "data": data,
            "options": options,
            "title": getattr(entry, "title", None),
            "unique_id": getattr(entry, "unique_id", None),
        })
        if snapshot is None:
            return
        key = snapshot_key(snapshot["data"])
        snapshots = await _async_load_snapshots_unlocked(hass)
        snapshots[key] = snapshot
        await _store(hass).async_save({"snapshots": snapshots})


async def async_delete_snapshot_for_email(
    hass: HomeAssistant, email: str
) -> bool:
    """Delete one account's snapshot. True if one was removed."""
    if not isinstance(email, str) or not normalize_email(email):
        return False
    key = account_unique_id(email)
    async with _lock(hass):
        snapshots = await _async_load_snapshots_unlocked(hass)
        if key not in snapshots:
            return False
        del snapshots[key]
        await _store(hass).async_save({"snapshots": snapshots})
        return True


async def async_clear_snapshots(hass: HomeAssistant) -> None:
    """Delete every saved snapshot, for ALL accounts."""
    async with _lock(hass):
        await _store(hass).async_remove()
