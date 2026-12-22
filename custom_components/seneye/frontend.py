"""Serve the custom Seneye Lovelace card.

Best-practice route for a card shipped inside a custom
integration: register the JS file as a static path and add it
to the frontend with ``add_extra_js_url``. That loads the card
on every dashboard with no Lovelace resource for the user to
add by hand, and the ``?v=`` version query busts the browser
cache on every integration update.

Every step is feature-detected and guarded: on an HA shape
this does not recognise it logs and returns, and sensor setup
carries on. Registration happens once per HA run, however many
config entries exist.
"""

from __future__ import annotations

import logging
from pathlib import Path

from .const import DOMAIN, VERSION

_LOGGER = logging.getLogger(__name__)

CARD_URL_PATH = "/seneye-card/seneye-card.js"
CARD_FILE = Path(__file__).parent / "frontend" / "seneye-card.js"
_REGISTERED_KEY = f"{DOMAIN}_card_registered"


def card_js_url() -> str:
    """Cache-busted URL the frontend loads the card from."""
    return f"{CARD_URL_PATH}?v={VERSION}"


async def async_register_card(hass) -> bool:
    """Register static path + extra JS URL once. Never raises.

    Returns True when the card is (or already was) registered,
    False when this HA does not expose the needed pieces.
    """
    try:
        data = getattr(hass, "data", None)
        if isinstance(data, dict) and data.get(_REGISTERED_KEY):
            return True
        http = getattr(hass, "http", None)
        if http is None or not CARD_FILE.is_file():
            _LOGGER.warning(
                "Seneye card file or HTTP component not available; "
                "the card dashboard form will not render the card"
            )
            return False
        if hasattr(http, "async_register_static_paths"):
            # Current HA: StaticPathConfig list, awaitable.
            from homeassistant.components.http import StaticPathConfig

            await http.async_register_static_paths(
                [StaticPathConfig(CARD_URL_PATH, str(CARD_FILE), False)]
            )
        elif hasattr(http, "async_register_static_path"):
            # Older HA: single path, plain call.
            http.async_register_static_path(
                CARD_URL_PATH, str(CARD_FILE), False
            )
        else:
            _LOGGER.warning(
                "No static-path registration on this Home Assistant; "
                "Seneye card not served"
            )
            return False
        from homeassistant.components.frontend import add_extra_js_url

        add_extra_js_url(hass, card_js_url())
        if isinstance(data, dict):
            data[_REGISTERED_KEY] = True
        _LOGGER.debug("Seneye card served at %s", card_js_url())
        return True
    except Exception:  # card serving must never break setup
        _LOGGER.warning(
            "Registering the Seneye card failed; sensors are "
            "unaffected",
            exc_info=True,
        )
        return False
