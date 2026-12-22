"""The Seneye integration.

Cloud polling of Seneye aquarium/pond monitors through Seneye's
API: the v2 device list the Seneye app uses, falling back to the
documented v1 list. One request per poll covers every tank on the
account.
"""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.exceptions import ConfigEntryError
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import SeneyeClient
from .const import (
    CONF_EMAIL,
    CONF_PASSWORD,
    REQUEST_TIMEOUT,
    validate_poll_interval,
)
from .coordinator import SeneyeCoordinator
from .dashboard import async_remove_dashboard, async_schedule_dashboard_sync

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.SWITCH,
    Platform.TEXT,
]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Seneye from a config entry."""
    email = entry.data.get(CONF_EMAIL)
    password = entry.data.get(CONF_PASSWORD)
    if not isinstance(email, str) or not email.strip() or not isinstance(
        password, str
    ) or not password:
        raise ConfigEntryError(
            "Seneye account details are missing; reconfigure the integration"
        )
    client = SeneyeClient(
        async_get_clientsession(hass),
        email.strip(),
        password,
        timeout=REQUEST_TIMEOUT,
    )
    poll_minutes = validate_poll_interval(
        entry.options.get("poll_interval_minutes")
    )
    # No email in this line: debug logs get pasted into bug reports.
    _LOGGER.debug("Setting up Seneye, polling every %d min", poll_minutes)
    coordinator = SeneyeCoordinator(hass, entry, client, poll_minutes)

    # Raises ConfigEntryNotReady if the cloud is unreachable at
    # startup (HA retries), ConfigEntryAuthFailed if the login is
    # rejected (HA asks the user to re-enter it).
    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = coordinator

    def _clear_runtime_data() -> None:
        # Also runs when setup fails after this point, so a later
        # reauth/reconfigure does not mistake a removed update
        # listener for a live one.
        entry.runtime_data = None

    entry.async_on_unload(_clear_runtime_data)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    # Build/update the picked dashboard form in the sidebar. Fully
    # guarded inside: a dashboard failure never breaks the sensors.
    async_schedule_dashboard_sync(hass, entry, coordinator)
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload the entry when options (poll interval) change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    _LOGGER.debug("Unloading Seneye")
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        entry.runtime_data = None
    return unload_ok


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Entry deleted: remove the generated dashboard if untouched.

    Unload (restart/reload) deliberately keeps it — it is a normal
    storage dashboard and survives restarts on its own.
    """
    await async_remove_dashboard(hass, entry)
