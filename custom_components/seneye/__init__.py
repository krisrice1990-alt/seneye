"""The Seneye integration.

Cloud polling of Seneye aquarium/pond monitors through Seneye's
API: the v2 device list the Seneye app uses, falling back to the
documented v1 list. One request per poll covers every tank on the
account.
"""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import SeneyeClient
from .const import (
    CONF_EMAIL,
    CONF_PASSWORD,
    DEFAULT_POLL_INTERVAL_MINUTES,
    DOMAIN,
    REQUEST_TIMEOUT,
)
from .coordinator import SeneyeCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Seneye from a config entry."""
    client = SeneyeClient(
        async_get_clientsession(hass),
        entry.data[CONF_EMAIL],
        entry.data[CONF_PASSWORD],
        timeout=REQUEST_TIMEOUT,
    )
    poll_minutes = entry.options.get(
        "poll_interval_minutes", DEFAULT_POLL_INTERVAL_MINUTES
    )
    # No email in this line: debug logs get pasted into bug reports.
    _LOGGER.debug("Setting up Seneye, polling every %d min", poll_minutes)
    coordinator = SeneyeCoordinator(hass, entry, client, poll_minutes)

    # Raises ConfigEntryNotReady if the cloud is unreachable at
    # startup (HA retries), ConfigEntryAuthFailed if the login is
    # rejected (HA asks the user to re-enter it).
    await coordinator.async_config_entry_first_refresh()

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload the entry when options (poll interval) change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    _LOGGER.debug("Unloading Seneye")
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unload_ok
