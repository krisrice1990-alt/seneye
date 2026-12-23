"""The Seneye integration.

Cloud polling of Seneye aquarium/pond monitors through Seneye's
API: the v2 device list the Seneye app uses, falling back to the
documented v1 list. The primary list usually covers every tank
on the account in one request; when it is missing fields, other
Seneye routes are fetched and merged field-by-field (api.py).
"""

from __future__ import annotations

import logging
import uuid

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
    CONF_GRAPH_RANGES,
    CONF_PASSWORD,
    CONF_SPECTRUM,
    DOMAIN,
    REQUEST_TIMEOUT,
    SERVICE_CLEAR_SETTINGS_BACKUP,
    entry_identity,
    parse_device_identifier,
    validate_graph_ranges,
    validate_poll_interval,
    validate_spectrum,
)
from .coordinator import SeneyeCoordinator
from .dashboard import async_remove_dashboard, async_schedule_dashboard_sync
from .entity import async_repair_registry_entities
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
    if not getattr(entry, "unique_id", None):
        # Older/hand-made entry with no identity: assign one
        # now so its devices/entities can never collide with
        # another identity-less entry under "None_".
        try:
            hass.config_entries.async_update_entry(
                entry, unique_id=uuid.uuid4().hex
            )
        except Exception:
            _LOGGER.warning(
                "Could not assign a Seneye entry identity; "
                "using the entry id instead"
            )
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

    # Partial-setup cleanup: any failure below closes the
    # coordinator (single close path) and clears runtime
    # data, so no website session or spectrum task leaks and
    # a later reauth/reconfigure does not mistake a removed
    # update listener for a live one.
    try:
        # Raises ConfigEntryNotReady if the cloud is
        # unreachable at startup (HA retries),
        # ConfigEntryAuthFailed if the login is rejected.
        await coordinator.async_config_entry_first_refresh()
        entry.runtime_data = coordinator
        # Before platforms load: unhide entities earlier
        # versions created hidden, and adopt orphaned
        # entities for these tanks onto the current identity
        # (keeping entity_ids) instead of duplicating them.
        # Guarded inside; never breaks setup.
        async_repair_registry_entities(
            hass, entry, list((getattr(coordinator, "data", None) or {}).keys())
        )

        def _clear_runtime_data() -> None:
            entry.runtime_data = None

        entry.async_on_unload(_clear_runtime_data)
        entry.async_on_unload(
            entry.add_update_listener(_async_update_listener)
        )
        await hass.config_entries.async_forward_entry_setups(
            entry, PLATFORMS
        )
    except Exception:
        entry.runtime_data = None
        await coordinator.async_close()
        raise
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


# Options that change entities/polling and need a reload.
# Dashboard-only picks (form, cards, look, graphs, banner...)
# only rebuild the generated dashboard: reloading the whole
# entry for them dropped every entity for nothing.
_RELOAD_OPTION_KEYS = frozenset({
    "poll_interval_minutes",
    "concentration_unit",
    "temperature_unit",
    "nh4_unit",
    "nh4_decimals",
    "spectrum",
    "graph_ranges",
    "graph_ranges_confirmed",
})


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload only when an option that needs it changed.

    Every options save refreshes the settings-backup
    snapshot first. Dashboard-only saves never reload, so
    without this their snapshot copy stayed stale until the
    next setup/tweak and a remove/re-add restored the old
    dashboard picks; reload saves are covered too, in case
    the reload itself then fails.
    """
    coordinator = getattr(entry, "runtime_data", None)
    previous = getattr(coordinator, "options_snapshot", None)
    current = dict(entry.options)
    changed: set[str] = set()
    if coordinator is not None and isinstance(previous, dict):
        changed = {
            key
            for key in set(previous) | set(current)
            if previous.get(key) != current.get(key)
        }
        coordinator.options_snapshot = current
    # A preset switch resets tweaks (the unconfirmed/Reef
    # pair is the same numbers, so confirming keeps them);
    # the coordinator still holds the old preset's tweaks
    # until the reload, so do not serialise them under the
    # new preset.
    reset_tweaks = False
    if isinstance(previous, dict) and (
        "graph_ranges" in changed
        or "graph_ranges_confirmed" in changed
    ):
        old_preset = validate_graph_ranges(
            previous.get(CONF_GRAPH_RANGES)
        )
        new_preset = validate_graph_ranges(
            current.get(CONF_GRAPH_RANGES)
        )
        reset_tweaks = old_preset != new_preset and {
            old_preset, new_preset
        } != {"unconfirmed", "reef"}
    try:
        await async_save_snapshot(
            hass, entry, reset_range_tweaks=reset_tweaks
        )
    except Exception:  # noqa: BLE001 - backup is best-effort
        _LOGGER.warning("Could not save the Seneye settings backup")
    if coordinator is not None and isinstance(previous, dict):
        if not (changed & _RELOAD_OPTION_KEYS):
            # Dashboard-only change: rebuild the dashboard,
            # entities and polling carry on untouched.
            async_schedule_dashboard_sync(hass, entry, coordinator)
            return
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry.

    A failed platform unload leaves entities live, so the
    coordinator must NOT be closed under them: report the
    failure and keep everything running. Only a successful
    unload closes the coordinator (single close path).
    """
    _LOGGER.debug("Unloading Seneye")
    unload_ok = await hass.config_entries.async_unload_platforms(
        entry, PLATFORMS
    )
    if not unload_ok:
        _LOGGER.warning(
            "Seneye platform unload failed; keeping the "
            "coordinator running for the live entities"
        )
        return False
    coordinator = getattr(entry, "runtime_data", None)
    if coordinator is not None:
        await coordinator.async_close()
    entry.runtime_data = None
    return True


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: ConfigEntry, device_entry
) -> bool:
    """Allow deleting a tank device that left the account.

    The integration never removes registry devices/entities
    itself (a partial account list must not delete a live
    tank's customizations), so a tank removed from Seneye
    stays as unavailable entities until the user deletes
    the device here. A tank still on the account cannot be
    deleted out from under its live entities.
    """
    coordinator = getattr(entry, "runtime_data", None)
    current = set((getattr(coordinator, "data", None) or {}).keys())
    identity = entry_identity(entry)
    for ident in getattr(device_entry, "identifiers", set()) or set():
        if len(ident) != 2 or ident[0] != DOMAIN:
            continue
        parsed = parse_device_identifier(ident[1], identity)
        if parsed is not None:
            return parsed[1] not in current
    return False


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Entry deleted: remove the generated dashboard if untouched.

    Unload (restart/reload) deliberately keeps it — it is a normal
    storage dashboard and survives restarts on its own.
    """
    await async_remove_dashboard(hass, entry)
