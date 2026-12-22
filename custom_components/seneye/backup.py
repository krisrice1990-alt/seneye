"""Saved settings snapshots, so a removed entry can be restored.

While an entry is set up, its data/options/title/unique ID are
saved to Home Assistant storage (``.storage``). If the entry is
later removed and Seneye is added again, the config flow offers to
restore the saved settings instead of starting blank. The backup
holds the account password, same as the config entry itself, so it
is never logged and can be deleted with the
``seneye.clear_settings_backup`` service or from the config flow.
"""

from __future__ import annotations

import copy
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .api import account_unique_id, normalize_email
from .const import CONF_EMAIL, DOMAIN

_STORAGE_VERSION = 1
_STORAGE_KEY = f"{DOMAIN}.settings_backup"
_HASS_DATA_KEY = f"{DOMAIN}_settings_backup_store"


def _store(hass: HomeAssistant) -> Store:
    """One Store per Home Assistant run, shared by all callers."""
    store = hass.data.get(_HASS_DATA_KEY)
    if store is None:
        store = Store(hass, _STORAGE_VERSION, _STORAGE_KEY)
        hass.data[_HASS_DATA_KEY] = store
    return store


def snapshot_key(data: dict[str, Any]) -> str:
    """Storage key for a snapshot: hash of the normalized email.

    Returns "" when there is no usable email, which never matches a
    stored key, so a corrupt snapshot is refused by the flow.
    """
    email = data.get(CONF_EMAIL) if isinstance(data, dict) else None
    if not isinstance(email, str) or not normalize_email(email):
        return ""
    return account_unique_id(email)


async def async_load_snapshots(
    hass: HomeAssistant,
) -> dict[str, dict[str, Any]]:
    """All saved snapshots, keyed by snapshot_key. Corrupt = none."""
    stored = await _store(hass).async_load()
    if not isinstance(stored, dict):
        return {}
    snapshots = stored.get("snapshots")
    if not isinstance(snapshots, dict):
        return {}
    return {
        key: copy.deepcopy(snapshot)
        for key, snapshot in snapshots.items()
        if isinstance(key, str)
        and isinstance(snapshot, dict)
        and isinstance(snapshot.get("data"), dict)
    }


async def async_save_snapshot(hass: HomeAssistant, entry: Any) -> None:
    """Save (or refresh) one entry's settings snapshot."""
    data = dict(entry.data or {})
    key = snapshot_key(data)
    if not key:
        return
    snapshots = await async_load_snapshots(hass)
    snapshots[key] = {
        "data": data,
        "options": dict(entry.options or {}),
        "title": entry.title,
        "unique_id": entry.unique_id,
    }
    await _store(hass).async_save({"snapshots": snapshots})


async def async_clear_snapshots(hass: HomeAssistant) -> None:
    """Delete every saved snapshot."""
    await _store(hass).async_remove()
