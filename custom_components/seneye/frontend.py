"""Serve and register the custom Seneye Lovelace cards.

Robust route, following current HA guidance for an integration
that ships its own card JS:

1. ``frontend`` + ``http`` are hard ``dependencies`` in the
   manifest, so both are set up before Seneye.
2. The card *folder* is served with
   ``hass.http.async_register_static_paths`` in ``async_setup``
   (a static path maps a URL prefix to a directory; pointing it
   at a single file is not the documented shape and can 404).
3. ``add_extra_js_url`` adds the module to every frontend page.
4. The same URL is also registered as a Lovelace *resource*
   (storage mode), which is the load path dashboards use for
   custom cards. Resources load after the frontend has
   installed its scoped custom-element registry; a module that
   only runs early via extra-JS can define its elements in the
   wrong registry and dashboards then report "Custom element
   doesn't exist" / Configuration error (seen on HA 2026.12).
   The JS additionally defers ``customElements.define`` until
   ``home-assistant`` is defined, for the same reason.

Every step is feature-detected and guarded: on an HA shape
this does not recognise it logs and returns, and sensor setup
carries on. Static-path registration happens once per HA run;
extra-JS and resource registration are idempotent and retried
while Lovelace is still loading.
"""

from __future__ import annotations

import logging
from pathlib import Path

from .const import DOMAIN, VERSION

_LOGGER = logging.getLogger(__name__)

CARD_URL_BASE = "/seneye-card"
CARD_URL_PATH = f"{CARD_URL_BASE}/seneye-card.js"
CARD_DIR = Path(__file__).parent / "frontend"
CARD_FILE = CARD_DIR / "seneye-card.js"
_STATIC_KEY = f"{DOMAIN}_card_static_registered"
_RESOURCE_KEY = f"{DOMAIN}_card_resource_registered"
_RESOURCE_TRIES_KEY = f"{DOMAIN}_card_resource_tries"
_MAX_RESOURCE_TRIES = 24  # ~2 minutes at 5s intervals


def card_js_url() -> str:
    """Cache-busted URL the frontend loads the card from."""
    return f"{CARD_URL_PATH}?v={VERSION}"


def _data(hass) -> dict | None:
    data = getattr(hass, "data", None)
    return data if isinstance(data, dict) else None


async def _async_register_static_path(hass) -> bool:
    data = _data(hass)
    if data is not None and data.get(_STATIC_KEY):
        return True
    http = getattr(hass, "http", None)
    if http is None or not CARD_FILE.is_file():
        _LOGGER.warning(
            "Seneye card file or HTTP component not available; "
            "the card dashboard form will not render the card"
        )
        return False
    if hasattr(http, "async_register_static_paths"):
        from homeassistant.components.http import StaticPathConfig

        try:
            await http.async_register_static_paths(
                [StaticPathConfig(CARD_URL_BASE, str(CARD_DIR), False)]
            )
        except RuntimeError:
            # Already registered (e.g. entry reload in same run).
            _LOGGER.debug("Seneye card static path already registered")
    elif hasattr(http, "async_register_static_path"):
        # Older HA: single path, plain call.
        http.async_register_static_path(
            CARD_URL_BASE, str(CARD_DIR), False
        )
    else:
        _LOGGER.warning(
            "No static-path registration on this Home Assistant; "
            "Seneye card not served"
        )
        return False
    if data is not None:
        data[_STATIC_KEY] = True
    return True


def _register_extra_js(hass) -> bool:
    try:
        from homeassistant.components.frontend import add_extra_js_url
    except Exception:  # frontend not present on this HA shape
        _LOGGER.debug(
            "add_extra_js_url unavailable; relying on the "
            "Lovelace resource registration",
            exc_info=True,
        )
        return False
    # HA keeps each URL only once, however many entries add it.
    # Guard the call itself too: an extra-JS failure must never
    # block the Lovelace resource registration below.
    try:
        add_extra_js_url(hass, card_js_url())
    except Exception:
        _LOGGER.debug(
            "add_extra_js_url failed; relying on the Lovelace "
            "resource registration",
            exc_info=True,
        )
        return False
    return True


def _lovelace_resources(hass):
    """(collection, mode) for Lovelace resources, or (None, mode).

    Storage mode exposes a writable collection at
    ``hass.data["lovelace"].resources``; YAML resource mode has
    no writable collection and the user adds the URL by hand.
    """
    data = _data(hass)
    lovelace = data.get("lovelace") if data is not None else None
    if lovelace is None:
        return None, None
    if isinstance(lovelace, dict):
        collection = lovelace.get("resources")
        mode = lovelace.get("mode") or lovelace.get("resource_mode")
    else:
        collection = getattr(lovelace, "resources", None)
        mode = getattr(lovelace, "mode", None) or getattr(
            lovelace, "resource_mode", None
        )
    if collection is None or not hasattr(
        collection, "async_create_item"
    ):
        return None, mode
    return collection, mode


async def _async_register_resource(hass) -> bool:
    """Create/dedupe the Lovelace module resource. Never raises.

    Returns True when done (or YAML mode: nothing to do),
    False when Lovelace is not ready yet and a retry is due.
    """
    data = _data(hass)
    if data is not None and data.get(_RESOURCE_KEY):
        return True
    collection, mode = _lovelace_resources(hass)
    if collection is None:
        if mode == "yaml":
            _LOGGER.info(
                "Lovelace resources are in YAML mode; add %s as a "
                "JavaScript module resource to use the Seneye cards",
                card_js_url(),
            )
            if data is not None:
                data[_RESOURCE_KEY] = True
            return True
        return False
    if not getattr(collection, "loaded", True):
        # Storage collection exists but has not read its file
        # yet; creating now could be overwritten on load.
        load = getattr(collection, "async_load", None)
        if load is not None:
            try:
                await load()
            except Exception:
                _LOGGER.debug(
                    "Lovelace resources load failed; will retry",
                    exc_info=True,
                )
                return False
        if not getattr(collection, "loaded", True):
            return False
    wanted = card_js_url()
    items = list(collection.async_items())
    # Every module resource pointing at our card file is ours,
    # whatever ?v= it carries. Leaving an older one beside the
    # current one is a real bug (issue #2): both files load,
    # the older one defines the card/editor elements first,
    # and the user gets the old editor with no entity pickers.
    # So keep exactly one, at the current URL: update the
    # first of ours in place when none is current yet, delete
    # the rest. Other paths and other resource types (a css
    # resource, someone else's card) are never touched.
    ours = [
        item for item in items
        if isinstance(item, dict)
        and item.get("res_type") == "module"
        and str(item.get("url") or "").split("?")[0].split("#")[0]
        == CARD_URL_PATH
    ]
    exact = [item for item in ours if item.get("url") == wanted]
    keep = exact[0] if exact else (ours[0] if ours else None)
    delete = getattr(collection, "async_delete_item", None)
    if keep is None:
        await collection.async_create_item(
            {"res_type": "module", "url": wanted}
        )
        _LOGGER.debug("Seneye card resource registered: %s", wanted)
    else:
        if not exact:
            update = getattr(collection, "async_update_item", None)
            if update is not None and keep.get("id") is not None:
                await update(
                    keep["id"],
                    {"res_type": "module", "url": wanted},
                )
            elif delete is not None and keep.get("id") is not None:
                await delete(keep["id"])
                await collection.async_create_item(
                    {"res_type": "module", "url": wanted}
                )
            _LOGGER.debug(
                "Seneye card resource updated to %s", wanted
            )
        if delete is not None:
            for duplicate in ours:
                if duplicate is not keep and \
                        duplicate.get("id") is not None:
                    await delete(duplicate["id"])
    if data is not None:
        data[_RESOURCE_KEY] = True
    return True


def _schedule_resource_retry(hass) -> None:
    data = _data(hass)
    tries = 0
    if data is not None:
        tries = int(data.get(_RESOURCE_TRIES_KEY) or 0) + 1
        data[_RESOURCE_TRIES_KEY] = tries
    if tries > _MAX_RESOURCE_TRIES:
        _LOGGER.warning(
            "Lovelace resources never became ready; Seneye cards "
            "may not render. Add %s as a JavaScript module "
            "resource in Settings > Dashboards > Resources",
            card_js_url(),
        )
        return
    try:
        from homeassistant.helpers.event import async_call_later
    except Exception:
        _LOGGER.debug(
            "async_call_later unavailable; no resource retry",
            exc_info=True,
        )
        return

    async def _retry(_now=None) -> None:
        try:
            if not await _async_register_resource(hass):
                _schedule_resource_retry(hass)
        except Exception:
            _LOGGER.warning(
                "Registering the Seneye card resource failed; "
                "sensors are unaffected",
                exc_info=True,
            )
            _schedule_resource_retry(hass)

    async_call_later(hass, 5, _retry)


async def async_register_card(hass) -> bool:
    """Serve the card and register it for loading. Never raises.

    Called from both ``async_setup`` and ``async_setup_entry``;
    every step is idempotent. Returns True when the JS is
    served and at least one load path (extra-JS URL or Lovelace
    resource, possibly still retrying) is in place.
    """
    try:
        # Each load path is guarded on its own: one failing
        # must not stop the others being attempted.
        try:
            static_ok = await _async_register_static_path(hass)
        except Exception:
            _LOGGER.warning(
                "Serving the Seneye card failed; sensors are "
                "unaffected",
                exc_info=True,
            )
            static_ok = False
        extra_js = _register_extra_js(hass)
        try:
            resource_done = await _async_register_resource(hass)
        except Exception:
            _LOGGER.warning(
                "Registering the Seneye card resource failed; "
                "sensors are unaffected",
                exc_info=True,
            )
            resource_done = False
        retrying = False
        if not resource_done and static_ok:
            _schedule_resource_retry(hass)
            retrying = True
        _LOGGER.debug("Seneye card served at %s", card_js_url())
        return bool(
            static_ok and (extra_js or resource_done or retrying)
        )
    except Exception:  # card serving must never break setup
        _LOGGER.warning(
            "Registering the Seneye card failed; sensors are "
            "unaffected",
            exc_info=True,
        )
        return False
