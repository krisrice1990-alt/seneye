"""The Seneye integration.

Cloud polling of Seneye aquarium/pond monitors through Seneye's
API: the v2 device list the Seneye app uses, falling back to the
documented v1 list. The primary list usually covers every tank
on the account in one request; when it is missing fields, other
Seneye routes are fetched and merged field-by-field (api.py).
"""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.exceptions import ConfigEntryError
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import (
    async_create_clientsession,
    async_get_clientsession,
)

from .api import SeneyeClient
from .backup import async_clear_snapshots, async_save_snapshot
from .const import (
    CONF_EMAIL,
    CONF_PASSWORD,
    CONF_SPECTRUM,
    DOMAIN,
    REQUEST_TIMEOUT,
    SERVICE_CLEAR_SETTINGS_BACKUP,
    validate_poll_interval,
    validate_spectrum,
)
from .coordinator import SeneyeCoordinator
from .dashboard import async_remove_dashboard, async_schedule_dashboard_sync
from .frontend import async_register_card
from .web import SeneyeWebClient

_LOGGER = logging.getLogger(__name__)

# Config-entry only: YAML config for this domain is rejected.
# hassfest requires a CONFIG_SCHEMA when async_setup is defined.
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

PLATFORMS = [
    Platform.SENSOR,
    Platform.IMAGE,
    Platform.BINARY_SENSOR,
    Platform.NUMBER,
    Platform.SWITCH,
    Platform.TEXT,
]


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Register the custom card JS and the backup-clear service.

    The service is registered here, not per entry, so it stays
    available after the entry is removed -- that is when deleting
    the saved settings backup matters.
    """
    await async_register_card(hass)
    if not hass.services.has_service(
        DOMAIN, SERVICE_CLEAR_SETTINGS_BACKUP
    ):

        async def _async_clear_settings_backup(call) -> None:
            await async_clear_snapshots(hass)

        hass.services.async_register(
            DOMAIN,
            SERVICE_CLEAR_SETTINGS_BACKUP,
            _async_clear_settings_backup,
        )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Seneye from a config entry."""
    # No-op after the first call; covers entry setups that run
    # without async_setup having registered the card.
    await async_register_card(hass)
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
    spectrum_enabled = (
        validate_spectrum(entry.options.get(CONF_SPECTRUM)) == "on"
    )
    # Spectrum comes from the seneye.me website login, which needs
    # its own cookie jar; core API polling keeps the shared session.
    # Off means no website session is ever created.
    web_client = (
        SeneyeWebClient(
            async_create_clientsession(hass),
            email.strip(),
            password,
            timeout=REQUEST_TIMEOUT,
        )
        if spectrum_enabled
        else None
    )
    coordinator = SeneyeCoordinator(
        hass,
        entry,
        client,
        poll_minutes,
        spectrum_enabled=spectrum_enabled,
        web_client=web_client,
    )

    # Close the website session even if setup fails below.
    entry.async_on_unload(coordinator.async_close)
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
    # Refresh the saved settings snapshot so removing and re-adding
    # the entry can restore it. A backup failure never breaks setup.
    try:
        await async_save_snapshot(hass, entry)
    except Exception:  # noqa: BLE001 - backup is best-effort
        _LOGGER.warning("Could not save the Seneye settings backup")
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload the entry when options (poll interval) change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    _LOGGER.debug("Unloading Seneye")
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    coordinator = getattr(entry, "runtime_data", None)
    if coordinator is not None:
        await coordinator.async_close()
    if unload_ok:
        entry.runtime_data = None
    return unload_ok


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Entry deleted: remove the generated dashboard if untouched.

    Unload (restart/reload) deliberately keeps it — it is a normal
    storage dashboard and survives restarts on its own.
    """
    await async_remove_dashboard(hass, entry)
