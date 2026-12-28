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
from homeassistant.helpers.storage import Store

from .api import SeneyeClient
from .const import (
    CONF_DEBUG_LOGGER,
    CONF_EMAIL,
    CONF_PASSWORD,
    CONF_SPECTRUM,
    CONF_TEMPERATURE_UNIT,
    DOMAIN,
    REQUEST_TIMEOUT,
    entry_identity,
    parse_device_identifier,
    validate_debug_logger,
    validate_poll_interval,
    validate_spectrum,
    validate_temperature_unit,
)
from .coordinator import SeneyeCoordinator
from .dashboard import (
    async_invalidate_dashboard_cache,
    async_register_dashboard_websocket,
    async_watch_dashboard_registry,
)
from .entity import (
    async_apply_temperature_unit,
    async_repair_registry_entities,
)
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


async def _async_purge_legacy_settings_backup(
    hass: HomeAssistant,
) -> None:
    """Delete the pre-v0.5.12 settings-backup storage, if any.

    Older versions saved a copy of the account login and
    settings in ``.storage/seneye.settings_backup`` so a
    removed entry could be restored. That system is gone;
    without this purge the saved password copy would be
    orphaned in storage forever. Same key and version the
    old backup module used. Idempotent (removing storage
    that is not there is a no-op) and best-effort: a purge
    failure logs a warning and never breaks setup.
    """
    try:
        await Store(
            hass, 1, f"{DOMAIN}.settings_backup"
        ).async_remove()
    except Exception:  # noqa: BLE001 - purge is best-effort
        _LOGGER.warning(
            "Could not delete the old Seneye settings backup "
            "from Home Assistant storage; delete "
            ".storage/seneye.settings_backup by hand"
        )


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Register card JS + dashboard strategy command; purge backup."""
    await _async_purge_legacy_settings_backup(hass)
    await async_register_card(hass)
    async_register_dashboard_websocket(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Seneye from a config entry."""
    # No-op after the first call; covers entry setups that run
    # without async_setup having registered the card. The
    # legacy-backup purge runs here too, for the same reason.
    await _async_purge_legacy_settings_backup(hass)
    await async_register_card(hass)
    async_register_dashboard_websocket(hass)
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
        debug_logger_enabled=(
            validate_debug_logger(
                entry.options.get(CONF_DEBUG_LOGGER)
            ) == "on"
        ),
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
        _devices = getattr(coordinator, "data", None) or {}
        async_repair_registry_entities(
            hass,
            entry,
            list(_devices.keys()),
            par_device_ids=[
                device_id
                for device_id, device in _devices.items()
                if getattr(device, "type_code", None) == "3"
            ],
            device_type_codes={
                device_id: getattr(device, "type_code", None)
                for device_id, device in _devices.items()
            },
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
    # No dashboard is created here. The user adds one with the
    # custom:seneye strategy when they want it; this only keeps
    # the generated views fresh (entity renames drop the cache).
    async_watch_dashboard_registry(hass, entry, coordinator)
    return True


# Options that change entities/polling and need a reload.
# Dashboard-only picks (form, cards, look, graphs, banner...)
# only regenerate strategy views on next open: reloading the whole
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
    """Reload when credentials or a reload option changed.

    Entry data (email/password) is compared against the
    coordinator's snapshot: reauth/reconfigure on a loaded
    entry fires this listener, and treating it as a
    dashboard-only options change left the running clients
    polling with the old password. Dashboard-only option
    changes still only rebuild the dashboard.
    """
    coordinator = getattr(entry, "runtime_data", None)
    previous = getattr(coordinator, "options_snapshot", None)
    current = dict(entry.options)
    changed: set[str] = set()
    data_changed = False
    if coordinator is not None:
        previous_data = getattr(
            coordinator, "data_snapshot", None
        )
        if isinstance(previous_data, dict):
            data_changed = previous_data != dict(entry.data)
            coordinator.data_snapshot = dict(entry.data)
    if coordinator is not None and isinstance(previous, dict):
        changed = {
            key
            for key in set(previous) | set(current)
            if previous.get(key) != current.get(key)
        }
        coordinator.options_snapshot = current
    if coordinator is not None and CONF_DEBUG_LOGGER in changed:
        # Debug logger applies live, never a reload: a
        # reload would wipe the capture before download.
        coordinator.apply_debug_logger(
            validate_debug_logger(
                current.get(CONF_DEBUG_LOGGER)
            ) == "on"
        )
    if CONF_TEMPERATURE_UNIT in changed:
        # The one moment the registry unit is written: the
        # user just changed it in Seneye options. Setup never
        # writes it, so a unit picked in entity settings
        # survives restarts/reloads.
        async_apply_temperature_unit(
            hass,
            entry,
            list((getattr(coordinator, "data", None) or {}).keys()),
            validate_temperature_unit(
                current.get(CONF_TEMPERATURE_UNIT)
            ),
        )
    if coordinator is not None and isinstance(previous, dict):
        if not data_changed and not (
            changed & _RELOAD_OPTION_KEYS
        ):
            # Dashboard-only change: drop generated views so
            # the strategy dashboard regenerates on next open;
            # entities and polling carry on untouched.
            async_invalidate_dashboard_cache(hass, entry)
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


