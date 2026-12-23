"""Config flow for Seneye.

New entries get a random stable identity, independent of the account
email, so reconfiguring to a new email preserves devices/entities.
Older entries keep their existing unique ID untouched. Duplicate
accounts are detected from stored email (and the legacy hashed ID)
before any validation request is sent. The password is stored in
the config entry and in the settings-backup snapshot in Home
Assistant storage (see backup.py), which survives entry removal
until explicitly cleared for all accounts; it is never logged.
"""

from __future__ import annotations

import asyncio
import copy
import logging
import time
import uuid
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    ColorRGBSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .backup import (
    async_clear_snapshots,
    async_delete_snapshot_for_email,
    async_load_snapshots,
    snapshot_key,
    validate_snapshot,
)
from .api import (
    SeneyeAuthError,
    SeneyeClient,
    SeneyeConnectionError,
    SeneyeInvalidResponseError,
    SeneyeNoDevicesError,
    account_label,
    account_unique_id,
    normalize_email,
)
from .const import (
    CONCENTRATION_UNITS,
    CONF_CONCENTRATION_UNIT,
    CONF_DASHBOARD_ACCENT,
    CONF_DASHBOARD_ACCENT_MODE,
    CONF_DASHBOARD_BUTTONS,
    CONF_DASHBOARD_CARD_SET,
    CONF_DASHBOARD_ALERT_BANNER,
    CONF_DASHBOARD_BIG_SPECTRUM,
    CONF_DASHBOARD_GAUGES,
    CONF_DASHBOARD_LONG_TERM_STATS,
    CONF_DASHBOARD_SLIDE_COUNTDOWN,
    CONF_DASHBOARD_TANK_COMPARE,
    CONF_DASHBOARD_THEME,
    CONF_DASHBOARD_CARD_LOOK,
    CONF_DASHBOARD_TILE_SIZE,
    CONF_DASHBOARD_CARD_ORDER,
    CONF_DASHBOARD_CARDS,
    CONF_DASHBOARD_FEED_ENTITY,
    CONF_DASHBOARD_FORM,
    CONF_DASHBOARD_GRAPH_HOURS,
    CONF_DASHBOARD_HEADER,
    CONF_DASHBOARD_LANGUAGE,
    CONF_DASHBOARD_LAYOUT,
    CONF_DASHBOARD_PHOTO,
    CONF_DASHBOARD_PRESET,
    CONF_DASHBOARD_RANGE_LINES,
    CONF_DASHBOARD_READINGS,
    CONF_GRAPH_RANGES,
    CONF_GRAPH_RANGES_CONFIRMED,
    CONF_SPECTRUM,
    DASHBOARD_ACCENT_MODE_LABELS,
    DASHBOARD_ACCENT_MODES,
    DASHBOARD_CARD_KEYS,
    DASHBOARD_CARD_LABELS,
    DASHBOARD_CARD_ORDER_LABELS,
    DASHBOARD_CARD_ORDERS,
    DASHBOARD_CARD_SET_LABELS,
    DASHBOARD_CARD_SETS,
    DASHBOARD_FORM_LABELS,
    DASHBOARD_LANGUAGE_LABELS,
    DASHBOARD_LANGUAGES,
    DASHBOARD_LAYOUT_LABELS,
    DASHBOARD_LAYOUTS,
    DASHBOARD_FORMS,
    DASHBOARD_GRAPH_HOUR_CHOICES,
    DASHBOARD_GRAPH_HOUR_LABELS,
    DASHBOARD_RANGE_LINE_CHOICES,
    DASHBOARD_PRESET_LABELS,
    DASHBOARD_PRESETS,
    DASHBOARD_RANGE_LINE_LABELS,
    DASHBOARD_READING_KEYS,
    DASHBOARD_READING_LABELS,
    DASHBOARD_THEME_LABELS,
    DASHBOARD_THEMES,
    DASHBOARD_TILE_SIZE_LABELS,
    DASHBOARD_CARD_LOOKS,
    DASHBOARD_CARD_LOOK_LABELS,
    DASHBOARD_TILE_SIZES,
    GRAPH_RANGE_CHOICES,
    GRAPH_RANGE_LABELS,
    GRAPH_RANGES_UNCONFIRMED,
    CONF_EMAIL,
    CONF_NH4_DECIMALS,
    CONF_NH4_UNIT,
    CONF_PASSWORD,
    CONF_TEMPERATURE_UNIT,
    DOMAIN,
    NH4_DECIMAL_CHOICES,
    NH4_DECIMAL_LABELS,
    NH4_UNITS,
    TEMPERATURE_UNITS,
    MAX_POLL_INTERVAL_MINUTES,
    MIN_POLL_INTERVAL_MINUTES,
    REQUEST_TIMEOUT,
    dashboard_accent_rgb,
    effective_dashboard_card_set,
    effective_dashboard_form,
    graph_ranges_confirmed,
    validate_concentration_unit,
    validate_dashboard_accent,
    validate_dashboard_accent_mode,
    validate_dashboard_buttons,
    validate_dashboard_card_set,
    validate_dashboard_card_order,
    validate_dashboard_cards,
    validate_dashboard_feed_entity,
    validate_dashboard_form,
    validate_dashboard_graph_hours,
    validate_dashboard_header,
    validate_dashboard_language,
    validate_dashboard_layout,
    validate_dashboard_photo,
    validate_dashboard_preset,
    validate_dashboard_range_lines,
    validate_dashboard_readings,
    validate_dashboard_theme,
    validate_dashboard_card_look,
    validate_dashboard_tile_size,
    validate_dashboard_toggle,
    validate_graph_ranges,
    validate_nh4_decimals,
    validate_nh4_unit,
    validate_poll_interval,
    validate_spectrum,
    validate_temperature_unit,
)

_LOGGER = logging.getLogger(__name__)

# Bridges validation plus the gap between a flow returning
# create/update and HA making the entry visible to another
# simultaneous flow. Values are (monotonic expiry, owner
# token, kind) keyed by normalized email; only the owner can
# release, refresh or commit its reservation. Kind is
# "create" (an active create/restore flow still validating),
# "existing" (reauth/reconfigure of an entry that exists) or
# "committed" (the flow already created/updated the entry;
# the reservation only bridges entry visibility). Validation
# extends its reservation while it runs, and ownership plus
# duplicates are rechecked at commit, so a slow validation
# can neither lose its reservation silently nor commit a
# duplicate after losing it.
_ACCOUNT_RESERVATIONS: dict[str, tuple[float, str, str]] = {}
_RESERVATION_SECONDS = 120.0
_RESERVATION_REFRESH_SECONDS = 30.0


def _prune_reservations(now: float | None = None) -> None:
    current = time.monotonic() if now is None else now
    for email, reservation in list(_ACCOUNT_RESERVATIONS.items()):
        if reservation[0] <= current:
            _ACCOUNT_RESERVATIONS.pop(email, None)


def _reserve_account(
    email: str,
    *,
    takeover: bool = False,
    kind: str = "create",
) -> str | None:
    """Reserve an account for validation; return owner token or None.

    ``takeover`` is for reauth/reconfigure of an entry that
    already exists for this email: a committed reservation
    (bridging entry visibility) or another existing-entry
    flow must not block it forever. Takeover must never
    steal an *active* create flow unchecked: that flow may
    be about to create the very entry this flow would
    duplicate, so it returns None and the caller aborts
    instead of racing it.
    """
    _prune_reservations()
    normalized = normalize_email(email)
    current = _ACCOUNT_RESERVATIONS.get(normalized)
    if current is not None:
        if not takeover or current[2] == "create":
            return None
    token = uuid.uuid4().hex
    _ACCOUNT_RESERVATIONS[normalized] = (
        time.monotonic() + _RESERVATION_SECONDS,
        token,
        kind,
    )
    return token


def _owns_reservation(email: str, token: str | None) -> bool:
    """True only while this owner still holds the reservation."""
    _prune_reservations()
    current = _ACCOUNT_RESERVATIONS.get(normalize_email(email))
    return bool(
        token is not None
        and current is not None
        and current[1] == token
    )


def _refresh_account(email: str, token: str | None) -> None:
    normalized = normalize_email(email)
    current = _ACCOUNT_RESERVATIONS.get(normalized)
    if token is not None and current is not None and current[1] == token:
        _ACCOUNT_RESERVATIONS[normalized] = (
            time.monotonic() + _RESERVATION_SECONDS,
            token,
            current[2],
        )


def _mark_reservation_committed(
    email: str, token: str | None
) -> None:
    """Mark a reservation as bridging only, after commit.

    From here an existing-entry takeover may replace it; an
    active create flow may never be taken over.
    """
    normalized = normalize_email(email)
    current = _ACCOUNT_RESERVATIONS.get(normalized)
    if token is not None and current is not None and current[1] == token:
        _ACCOUNT_RESERVATIONS[normalized] = (
            time.monotonic() + _RESERVATION_SECONDS,
            token,
            "committed",
        )


def _release_account(email: str, token: str | None) -> None:
    normalized = normalize_email(email)
    current = _ACCOUNT_RESERVATIONS.get(normalized)
    if token is not None and current is not None and current[1] == token:
        _ACCOUNT_RESERVATIONS.pop(normalized, None)


async def _async_validate(
    hass, email: str, password: str
) -> tuple[int, str | None]:
    """Fetch the device list once. Returns (device_count, error_key)."""
    client = SeneyeClient(
        async_get_clientsession(hass), email, password, timeout=REQUEST_TIMEOUT
    )
    try:
        devices = await client.async_fetch_devices()
    except SeneyeAuthError:
        return 0, "invalid_auth"
    except SeneyeNoDevicesError:
        # Zero-tank account, login proven (an auth rejection
        # anywhere beats empty in api.py). Safest honest
        # path (flagged decision): accept the entry; setup
        # retries until a tank appears, and a last tank
        # removed never deletes the entry/entities on a
        # possible glitch. Never fake a device.
        _LOGGER.warning(
            "Seneye account has no devices yet; the entry "
            "will keep retrying until a monitor is added"
        )
        return 0, None
    except SeneyeInvalidResponseError:
        return 0, "invalid_response"
    except SeneyeConnectionError:
        return 0, "cannot_connect"
    _LOGGER.debug(
        "Seneye validation ok: %d device(s) via %s",
        len(devices),
        client.connection_method,
    )
    return len(devices), None


async def _async_validate_reserved(
    hass, email: str, password: str, token: str | None
) -> tuple[int, str | None]:
    """Validate while extending the account reservation.

    Validation can outlast one reservation window (several
    routes, each with its own timeout); without extension a
    second flow could reserve the same account mid-check
    and both could commit duplicates. Refresh well inside
    the window until validation finishes either way.
    """
    task = asyncio.ensure_future(
        _async_validate(hass, email, password)
    )
    while True:
        try:
            return await asyncio.wait_for(
                asyncio.shield(task),
                timeout=_RESERVATION_REFRESH_SECONDS,
            )
        except TimeoutError:
            _refresh_account(email, token)


def _credential_errors(
    email: str, password: str, *, password_required: bool = True
) -> dict[str, str]:
    """Field errors for empty/malformed credentials.

    An empty email/password is a form mistake, never
    "invalid auth" from a pointless cloud request.
    """
    errors: dict[str, str] = {}
    if not email or "@" not in email or " " in email or (
        email.startswith("@") or email.endswith("@")
    ):
        errors[CONF_EMAIL] = "invalid_email"
    if password_required and not password:
        errors[CONF_PASSWORD] = "empty_password"
    return errors


def _account_schema(
    *, email: str | None = None, password_required: bool = True
) -> vol.Schema:
    email_key = (
        vol.Required(CONF_EMAIL, default=email)
        if email
        else vol.Required(CONF_EMAIL)
    )
    password_key = (
        vol.Required(CONF_PASSWORD)
        if password_required
        else vol.Optional(CONF_PASSWORD, default="")
    )
    return vol.Schema(
        {
            email_key: TextSelector(
                TextSelectorConfig(type=TextSelectorType.EMAIL)
            ),
            password_key: TextSelector(
                TextSelectorConfig(type=TextSelectorType.PASSWORD)
            ),
        }
    )


class SeneyeConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Seneye."""

    VERSION = 1

    def _duplicate_entry(
        self, email: str, *, exclude_entry_id: str | None = None
    ) -> ConfigEntry | None:
        normalized = normalize_email(email)
        legacy_id = account_unique_id(email)
        for entry in self.hass.config_entries.async_entries(DOMAIN):
            if entry.entry_id == exclude_entry_id:
                continue
            stored_email = entry.data.get(CONF_EMAIL)
            if isinstance(stored_email, str) and "@" in stored_email:
                # Trust the stored email. A legacy entry reconfigured
                # to a new email keeps its old hashed unique ID by
                # design; matching that hash forever would block
                # re-adding the old account.
                if normalize_email(stored_email) == normalized:
                    return entry
            elif entry.unique_id == legacy_id:
                # No usable stored email: the legacy hash is the
                # only duplicate signal available.
                return entry
        return None

    def _commit_reservation_ok(
        self,
        email: str,
        token: str | None,
        *,
        exclude_entry_id: str | None = None,
    ) -> bool:
        """Ownership + duplicate recheck at the commit point.

        The checks at flow start are not enough: validation
        takes time, a reservation can expire or be taken
        over, and another flow can create the entry meanwhile.
        Only commit while this flow still owns the
        reservation and no duplicate entry has appeared;
        refresh so the commit itself stays bridged.
        """
        if not _owns_reservation(email, token):
            return False
        if (
            self._duplicate_entry(
                email, exclude_entry_id=exclude_entry_id
            )
            is not None
        ):
            _release_account(email, token)
            return False
        _refresh_account(email, token)
        return True

    async def _async_update_entry_once(
        self,
        entry: ConfigEntry,
        *,
        data: dict[str, Any],
        title: str | None = None,
    ) -> None:
        """Update an entry and reload it exactly once.

        An entry that got through first refresh has the update
        listener registered in setup, so a changed update reloads
        via that listener. An entry that failed setup (for example
        bad password) has no listener, and HA does not fire listeners
        for an unchanged update, so reload explicitly in those cases.
        """
        # runtime_data is set immediately before the update listener
        # is registered (no await between), so it is the reliable
        # "listener exists" signal even during SETUP_IN_PROGRESS.
        has_listener = getattr(entry, "runtime_data", None) is not None
        kwargs: dict[str, Any] = {"data": data}
        if title is not None:
            kwargs["title"] = title
        changed = self.hass.config_entries.async_update_entry(entry, **kwargs)
        # HA only fires update listeners when something changed. If
        # nothing changed (same password re-entered) or there is no
        # listener (setup failed), reload explicitly — exactly once.
        if not has_listener or not changed:
            await self.hass.config_entries.async_reload(entry.entry_id)

    async def _async_restorable_snapshots(self) -> dict[str, Any]:
        """Saved snapshots whose account is not already configured.

        A snapshot is only offered when its account is not set up
        and its saved entry identity is not in use by a configured
        entry (for example the entry was reconfigured to a
        different email after the snapshot was taken).
        """
        snapshots = await async_load_snapshots(self.hass)
        configured_unique_ids = {
            entry.unique_id
            for entry in self.hass.config_entries.async_entries(DOMAIN)
            if entry.unique_id
        }
        restorable = {}
        for key, snapshot in snapshots.items():
            data = snapshot.get("data") or {}
            # Identity check: the snapshot must belong to the
            # account its key claims.
            if key != snapshot_key(data):
                continue
            if snapshot.get("unique_id") in configured_unique_ids:
                continue
            if self._duplicate_entry(str(data.get(CONF_EMAIL, ""))) is not None:
                continue
            restorable[key] = snapshot
        return restorable

    async def async_step_restore_menu(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="restore_menu",
            menu_options=["restore", "user_new", "clear_backup"],
        )

    async def async_step_user_new(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return self.async_show_form(
            step_id="user", data_schema=_account_schema(), errors={}
        )

    async def async_step_clear_backup(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Delete saved settings for ALL accounts, then plain setup.

        This lives in the flow as well as the
        seneye.clear_settings_backup service because the service
        is gone after a restart with no entry left, while the
        backup in .storage is still there.
        """
        await async_clear_snapshots(self.hass)
        self._restore_snapshots = {}
        self._pending_restore = None
        return await self.async_step_user_new()

    async def async_step_restore(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        snapshots = getattr(self, "_restore_snapshots", None)
        if snapshots is None:
            snapshots = await self._async_restorable_snapshots()
            self._restore_snapshots = snapshots
        if not snapshots:
            return await self.async_step_user_new()
        errors: dict[str, str] = {}
        if user_input is not None:
            key = str(user_input.get("restore_choice", ""))
            snapshot = snapshots.get(key)
            if snapshot is not None:
                return await self._async_restore_snapshot(key, snapshot)
            errors["base"] = "unknown"
        options = [
            {
                "value": key,
                # Title is the masked account label; never show
                # the full saved email in the picker.
                "label": snapshot.get("title")
                or account_label(
                    str((snapshot.get("data") or {}).get(CONF_EMAIL, ""))
                ),
            }
            for key, snapshot in snapshots.items()
        ]
        return self.async_show_form(
            step_id="restore",
            data_schema=vol.Schema(
                {
                    vol.Required("restore_choice"): SelectSelector(
                        SelectSelectorConfig(
                            options=options,
                            mode=SelectSelectorMode.DROPDOWN,
                        )
                    )
                }
            ),
            errors=errors,
        )

    async def _async_restore_snapshot(
        self, key: str, snapshot: dict[str, Any]
    ) -> ConfigFlowResult:
        # Snapshots are type-validated on load (backup.py);
        # re-validate here so a hand-built or stale pending
        # snapshot can never restore guessed types.
        snapshot = validate_snapshot(snapshot)
        if snapshot is None:
            return self.async_show_form(
                step_id="user",
                data_schema=_account_schema(),
                errors={"base": "restore_mismatch"},
            )
        data = copy.deepcopy(snapshot["data"])
        email = data[CONF_EMAIL]
        password = data[CONF_PASSWORD]
        # Identity check: refuse a snapshot whose saved account
        # does not match the account it was filed under, and fall
        # through to the manual form instead of dead-ending.
        if key != snapshot_key(data):
            return self.async_show_form(
                step_id="user",
                data_schema=_account_schema(email=email or None),
                errors={"base": "restore_mismatch"},
            )
        if self._duplicate_entry(email) is not None:
            return self.async_abort(reason="already_configured")
        reservation = _reserve_account(email)
        if reservation is None:
            return self.async_abort(reason="already_configured")
        try:
            _count, error = await _async_validate_reserved(
                self.hass, email, password, reservation
            )
        except Exception:
            _release_account(email, reservation)
            raise
        if error is not None:
            _release_account(email, reservation)
            # Saved login no longer works (password changed, cloud
            # down): land on the manual form with the email filled
            # in. The snapshot stays pending, so fixing the
            # password for the same account still restores the
            # saved title, options and entry identity.
            self._pending_restore = snapshot
            return self.async_show_form(
                step_id="user",
                data_schema=_account_schema(email=email),
                errors={"base": error},
            )
        if not self._commit_reservation_ok(email, reservation):
            return self.async_abort(reason="already_configured")
        try:
            # Reuse the saved entry identity so devices,
            # entities and customizations line up.
            await self.async_set_unique_id(
                snapshot.get("unique_id") or uuid.uuid4().hex
            )
            self._abort_if_unique_id_configured()
        except Exception:
            _release_account(email, reservation)
            raise
        if not self._commit_reservation_ok(email, reservation):
            return self.async_abort(reason="already_configured")
        _mark_reservation_committed(email, reservation)
        return self.async_create_entry(
            title=snapshot.get("title") or account_label(email),
            data=data,
            options=copy.deepcopy(snapshot["options"]),
        )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is None:
            self._restore_snapshots = (
                await self._async_restorable_snapshots()
            )
            if self._restore_snapshots:
                return await self.async_step_restore_menu()
        if user_input is not None:
            email = str(user_input.get(CONF_EMAIL, "")).strip()
            password = str(user_input.get(CONF_PASSWORD, ""))
            errors = _credential_errors(email, password)
            if errors:
                return self.async_show_form(
                    step_id="user",
                    data_schema=_account_schema(email=email or None),
                    errors=errors,
                )
            if self._duplicate_entry(email) is not None:
                return self.async_abort(reason="already_configured")
            reservation = _reserve_account(email)
            if reservation is None:
                return self.async_abort(reason="already_configured")
            try:
                _count, error = await _async_validate_reserved(
                    self.hass, email, password, reservation
                )
            except Exception:
                _release_account(email, reservation)
                raise
            if error is None:
                if not self._commit_reservation_ok(
                    email, reservation
                ):
                    return self.async_abort(
                        reason="already_configured"
                    )
                pending = validate_snapshot(
                    getattr(self, "_pending_restore", None)
                )
                if pending is not None and normalize_email(
                    pending["data"][CONF_EMAIL]
                ) == normalize_email(email):
                    # Same account as the failed restore: keep the
                    # saved settings, with the password just fixed.
                    data = copy.deepcopy(pending["data"])
                    data[CONF_EMAIL] = email
                    data[CONF_PASSWORD] = password
                    try:
                        await self.async_set_unique_id(
                            pending.get("unique_id")
                            or uuid.uuid4().hex
                        )
                        self._abort_if_unique_id_configured()
                    except Exception:
                        _release_account(email, reservation)
                        raise
                    if not self._commit_reservation_ok(
                        email, reservation
                    ):
                        return self.async_abort(
                            reason="already_configured"
                        )
                    _mark_reservation_committed(
                        email, reservation
                    )
                    return self.async_create_entry(
                        title=pending.get("title") or account_label(email),
                        data=data,
                        options=copy.deepcopy(pending["options"]),
                    )
                # Random identity: email can later change in
                # reconfigure without orphaning devices/entities.
                try:
                    await self.async_set_unique_id(uuid.uuid4().hex)
                    self._abort_if_unique_id_configured()
                except Exception:
                    _release_account(email, reservation)
                    raise
                if not self._commit_reservation_ok(
                    email, reservation
                ):
                    return self.async_abort(
                        reason="already_configured"
                    )
                _mark_reservation_committed(email, reservation)
                return self.async_create_entry(
                    title=account_label(email),
                    data={CONF_EMAIL: email, CONF_PASSWORD: password},
                )
            _release_account(email, reservation)
            errors["base"] = error

        return self.async_show_form(
            step_id="user",
            data_schema=_account_schema(),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change account email/password without changing identity."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        current_email = str(entry.data.get(CONF_EMAIL, ""))
        if user_input is not None:
            email = str(user_input.get(CONF_EMAIL, "")).strip()
            password = str(user_input.get(CONF_PASSWORD, ""))
            if not password:
                password = str(entry.data.get(CONF_PASSWORD, ""))
            errors = _credential_errors(email, password)
            if errors:
                return self.async_show_form(
                    step_id="reconfigure",
                    data_schema=_account_schema(
                        email=email or current_email,
                        password_required=False,
                    ),
                    errors=errors,
                )
            if (
                self._duplicate_entry(
                    email, exclude_entry_id=entry.entry_id
                )
                is not None
            ):
                return self.async_abort(reason="already_configured")
            same_account = normalize_email(email) == normalize_email(
                current_email
            )
            # Reserve even for the same account, so another
            # entry cannot reconfigure onto this email at the
            # same moment; takeover only for our own email.
            reservation = _reserve_account(
                email, takeover=same_account, kind="existing"
            )
            if reservation is None:
                return self.async_abort(reason="already_configured")
            try:
                _count, error = await _async_validate_reserved(
                    self.hass, email, password, reservation
                )
            except Exception:
                _release_account(email, reservation)
                raise
            if error is None:
                if not self._commit_reservation_ok(
                    email,
                    reservation,
                    exclude_entry_id=entry.entry_id,
                ):
                    return self.async_abort(
                        reason="already_configured"
                    )
                if not same_account:
                    # The old account's snapshot holds its login
                    # and must not outlive the email change:
                    # delete it; setup after the reload saves a
                    # fresh snapshot under the new email. A
                    # failure here warns but does not block the
                    # reconfigure the user just validated.
                    try:
                        await async_delete_snapshot_for_email(
                            self.hass, current_email
                        )
                    except Exception:  # noqa: BLE001
                        _LOGGER.warning(
                            "Could not delete the old Seneye "
                            "settings backup after the email change"
                        )
                # Deliberately do not touch entry.unique_id:
                # device/entity unique IDs derive from it.
                # A different account's tanks replace the old
                # ones; tanks absent from two successful polls
                # are cleaned from the registries (coordinator),
                # warned about in the form description.
                if not self._commit_reservation_ok(
                    email,
                    reservation,
                    exclude_entry_id=entry.entry_id,
                ):
                    return self.async_abort(
                        reason="already_configured"
                    )
                try:
                    await self._async_update_entry_once(
                        entry,
                        data={
                            **entry.data,
                            CONF_EMAIL: email,
                            CONF_PASSWORD: password,
                        },
                        title=account_label(email),
                    )
                except Exception:
                    _release_account(email, reservation)
                    raise
                _mark_reservation_committed(email, reservation)
                return self.async_abort(
                    reason="reconfigure_successful"
                )
            _release_account(email, reservation)
            errors["base"] = error

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_account_schema(
                email=current_email, password_required=False
            ),
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: dict[str, Any]
    ) -> ConfigFlowResult:
        """Password rejected during polling: ask for it again."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            email = str(entry.data.get(CONF_EMAIL, ""))
            password = str(user_input.get(CONF_PASSWORD, ""))
            if not password:
                errors[CONF_PASSWORD] = "empty_password"
            else:
                # Reserve our own account (takeover) so a
                # concurrent flow cannot race the update.
                reservation = _reserve_account(
                    email, takeover=True, kind="existing"
                )
                if reservation is None:
                    # An active create flow holds this account;
                    # never steal it unchecked.
                    return self.async_abort(
                        reason="already_configured"
                    )
                try:
                    _count, error = await _async_validate_reserved(
                        self.hass, email, password, reservation
                    )
                except Exception:
                    _release_account(email, reservation)
                    raise
                if error is None:
                    if not self._commit_reservation_ok(
                        email,
                        reservation,
                        exclude_entry_id=entry.entry_id,
                    ):
                        return self.async_abort(
                            reason="already_configured"
                        )
                    try:
                        await self._async_update_entry_once(
                            entry,
                            data={
                                **entry.data,
                                CONF_PASSWORD: password,
                            },
                        )
                    except Exception:
                        _release_account(email, reservation)
                        raise
                    _mark_reservation_committed(
                        email, reservation
                    )
                    return self.async_abort(
                        reason="reauth_successful"
                    )
                _release_account(email, reservation)
                errors["base"] = error

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_PASSWORD): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.PASSWORD)
                    )
                }
            ),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return SeneyeOptionsFlow(config_entry)


def _select(options, labels=None, *, multiple=False, mode=None):
    """Dropdown (or tick list) selector with human labels."""
    if labels is not None:
        opts = [
            {"value": value, "label": labels[value]} for value in options
        ]
    else:
        opts = list(options)
    return SelectSelector(
        SelectSelectorConfig(
            options=opts,
            multiple=multiple,
            mode=mode or (
                SelectSelectorMode.LIST
                if multiple
                else SelectSelectorMode.DROPDOWN
            ),
        )
    )


def _invalid_option_picks(
    user_input: dict[str, Any],
    spec: dict[str, Any],
    *,
    optional: tuple[str, ...] = (),
) -> dict[str, str]:
    """Field errors for picks outside the offered choices.

    Stored corrupt data still recovers to defaults on
    display, but a submitted invalid pick must surface as
    an error, never silently save a different default.
    A missing required field is an error too: a partial
    submit must not silently reset that pick to its
    default. Only fields named in ``optional`` (the form's
    genuinely optional photo/feed picks) may be absent.
    Spec value: allowed iterable, "bool", "list:<allowed>"
    via tuple ("list", allowed), or a validator callable
    returning True when acceptable.
    """
    errors: dict[str, str] = {}
    for key, rule in spec.items():
        if key not in user_input:
            if key not in optional:
                errors[key] = "invalid_option"
            continue
        value = user_input.get(key)
        ok = True
        if rule == "bool":
            ok = isinstance(value, bool)
        elif isinstance(rule, tuple) and rule and rule[0] == "list":
            ok = isinstance(value, (list, tuple)) and all(
                item in rule[1] for item in value
            )
        elif callable(rule):
            ok = bool(rule(value))
        else:
            ok = value in rule or (
                isinstance(value, str)
                and value.strip().lower() in rule
            )
        if not ok:
            errors[key] = "invalid_option"
    return errors


class SeneyeOptionsFlow(OptionsFlow):
    """Sectioned options, set up like Home Assistant itself.

    A menu of sections (Dashboard / Card look / Readings /
    Graphs / Safety ranges), each a short form with proper HA
    selectors: colour picker, dropdowns, boolean toggles,
    entity picker, text. Saving a section merges into the
    stored options; other sections are untouched. The entry
    is stored privately rather than read from
    ``self.config_entry`` so this works on HA 2024.11, before
    the framework provided that property.
    """

    def __init__(self, config_entry: ConfigEntry) -> None:
        self._seneye_entry = config_entry

    def _take_pending_option_errors(self):
        """Show invalid-pick errors once, then forget them."""
        errors = getattr(self, "_pending_option_errors", {})
        self._pending_option_errors = {}
        return errors

    @property
    def _options(self) -> dict[str, Any]:
        return dict(self._seneye_entry.options or {})

    def _save(self, updates: dict[str, Any]) -> ConfigFlowResult:
        return self.async_create_entry(
            data={**self._options, **updates}
        )

    def _with_stored_picks(
        self,
        user_input: dict[str, Any],
        stored: dict[str, Any],
    ) -> dict[str, Any]:
        """Fill missing required fields from the stored picks.

        A partial submit must never silently reset a pick the
        user already made back to its default: absent means
        "keep what is stored" (validated, in form shape).
        Safety ranges is the exception and does not use this:
        a missing preset there must error, never confirm a
        stored suggestion by accident.
        """
        return {
            **stored,
            **{
                key: value
                for key, value in user_input.items()
                if value is not None or key not in stored
            },
        }

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Section menu."""
        return self.async_show_menu(
            step_id="init",
            menu_options=[
                "dashboard",
                "card_look",
                "readings",
                "graphs",
                "safety",
            ],
        )

    async def async_step_dashboard(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Dashboard form, cards shown, order and extra cards."""
        toggles = (
            CONF_DASHBOARD_ALERT_BANNER,
            CONF_DASHBOARD_GAUGES,
            CONF_DASHBOARD_SLIDE_COUNTDOWN,
            CONF_DASHBOARD_LONG_TERM_STATS,
            CONF_DASHBOARD_TANK_COMPARE,
            CONF_DASHBOARD_BIG_SPECTRUM,
        )
        if user_input is not None:
            options = self._options
            user_input = self._with_stored_picks(user_input, {
                CONF_DASHBOARD_FORM: effective_dashboard_form(
                    options
                ),
                CONF_DASHBOARD_CARDS: list(
                    validate_dashboard_cards(
                        options.get(CONF_DASHBOARD_CARDS)
                    )
                ),
                CONF_DASHBOARD_CARD_ORDER: (
                    validate_dashboard_card_order(
                        options.get(CONF_DASHBOARD_CARD_ORDER)
                    )
                ),
                CONF_DASHBOARD_HEADER: validate_dashboard_header(
                    options.get(CONF_DASHBOARD_HEADER)
                ) == "on",
                **{
                    key: validate_dashboard_toggle(
                        key, options.get(key)
                    ) == "on"
                    for key in toggles
                },
            })
            errors = _invalid_option_picks(user_input, {
                CONF_DASHBOARD_FORM: DASHBOARD_FORMS,
                CONF_DASHBOARD_CARDS: ("list", DASHBOARD_CARD_KEYS),
                CONF_DASHBOARD_CARD_ORDER: DASHBOARD_CARD_ORDERS,
                CONF_DASHBOARD_HEADER: "bool",
                **{key: "bool" for key in toggles},
            })
            if errors:
                self._pending_option_errors = errors
                return await self.async_step_dashboard(None)
            form = validate_dashboard_form(
                user_input.get(CONF_DASHBOARD_FORM)
            )
            # Full card / Card set here and Card set in Card
            # look are the same pick: changing the form syncs
            # the card-set pick so neither overrides the
            # other. An unchanged form leaves a Compact strip
            # pick alone; built-in/None leave it stored.
            sync = {}
            if form != effective_dashboard_form(self._options):
                if form == "card":
                    sync[CONF_DASHBOARD_CARD_SET] = "full"
                elif form == "card_set":
                    sync[CONF_DASHBOARD_CARD_SET] = "set"
            elif form in ("card", "card_set"):
                # Heal a legacy disagreement to the effective
                # pick the dashboard is actually built from.
                sync[CONF_DASHBOARD_CARD_SET] = (
                    effective_dashboard_card_set(self._options)
                )
                form = effective_dashboard_form(self._options)
            return self._save({
                **sync,
                CONF_DASHBOARD_FORM: form,
                CONF_DASHBOARD_CARDS: list(
                    validate_dashboard_cards(
                        user_input.get(CONF_DASHBOARD_CARDS)
                    )
                ),
                CONF_DASHBOARD_CARD_ORDER: (
                    validate_dashboard_card_order(
                        user_input.get(CONF_DASHBOARD_CARD_ORDER)
                    )
                ),
                CONF_DASHBOARD_HEADER: validate_dashboard_header(
                    user_input.get(CONF_DASHBOARD_HEADER)
                ),
                **{
                    key: validate_dashboard_toggle(
                        key, user_input.get(key)
                    )
                    for key in toggles
                },
            })
        options = self._options
        return self.async_show_form(
            step_id="dashboard",
            errors=self._take_pending_option_errors(),
            data_schema=vol.Schema({
                vol.Required(
                    CONF_DASHBOARD_FORM,
                    default=effective_dashboard_form(options),
                ): _select(DASHBOARD_FORMS, DASHBOARD_FORM_LABELS),
                vol.Required(
                    CONF_DASHBOARD_CARDS,
                    default=list(validate_dashboard_cards(
                        options.get(CONF_DASHBOARD_CARDS)
                    )),
                ): _select(
                    DASHBOARD_CARD_KEYS,
                    DASHBOARD_CARD_LABELS,
                    multiple=True,
                ),
                vol.Required(
                    CONF_DASHBOARD_CARD_ORDER,
                    default=validate_dashboard_card_order(
                        options.get(CONF_DASHBOARD_CARD_ORDER)
                    ),
                ): _select(
                    DASHBOARD_CARD_ORDERS, DASHBOARD_CARD_ORDER_LABELS
                ),
                vol.Required(
                    CONF_DASHBOARD_HEADER,
                    default=validate_dashboard_header(
                        options.get(CONF_DASHBOARD_HEADER)
                    ) == "on",
                ): BooleanSelector(),
                **{
                    vol.Required(
                        key,
                        default=validate_dashboard_toggle(
                            key, options.get(key)
                        ) == "on",
                    ): BooleanSelector()
                    for key in toggles
                },
            }),
        )

    async def async_step_card_look(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Seneye card appearance: colour, theme, preset, words."""
        if user_input is not None:
            options = self._options
            accent_missing = (
                user_input.get(CONF_DASHBOARD_ACCENT) is None
            )
            user_input = self._with_stored_picks(user_input, {
                CONF_DASHBOARD_CARD_SET: (
                    effective_dashboard_card_set(options)
                ),
                CONF_DASHBOARD_ACCENT_MODE: (
                    validate_dashboard_accent_mode(
                        options.get(CONF_DASHBOARD_ACCENT_MODE),
                        options.get(CONF_DASHBOARD_ACCENT),
                    )
                ),
                CONF_DASHBOARD_ACCENT: dashboard_accent_rgb(
                    options.get(CONF_DASHBOARD_ACCENT)
                ),
                CONF_DASHBOARD_THEME: validate_dashboard_theme(
                    options.get(CONF_DASHBOARD_THEME)
                ),
                CONF_DASHBOARD_PRESET: validate_dashboard_preset(
                    options.get(CONF_DASHBOARD_PRESET)
                ),
                CONF_DASHBOARD_LANGUAGE: (
                    validate_dashboard_language(
                        options.get(CONF_DASHBOARD_LANGUAGE)
                    )
                ),
                CONF_DASHBOARD_TILE_SIZE: (
                    validate_dashboard_tile_size(
                        options.get(CONF_DASHBOARD_TILE_SIZE)
                    )
                ),
                CONF_DASHBOARD_CARD_LOOK: (
                    validate_dashboard_card_look(
                        options.get(CONF_DASHBOARD_CARD_LOOK)
                    )
                ),
                CONF_DASHBOARD_LAYOUT: validate_dashboard_layout(
                    options.get(CONF_DASHBOARD_LAYOUT)
                ),
                CONF_DASHBOARD_BUTTONS: (
                    validate_dashboard_buttons(
                        options.get(CONF_DASHBOARD_BUTTONS)
                    ) == "on"
                ),
            })
            errors = _invalid_option_picks(user_input, {
                CONF_DASHBOARD_CARD_SET: DASHBOARD_CARD_SETS,
                CONF_DASHBOARD_ACCENT_MODE: DASHBOARD_ACCENT_MODES,
                CONF_DASHBOARD_THEME: DASHBOARD_THEMES,
                CONF_DASHBOARD_PRESET: DASHBOARD_PRESETS,
                CONF_DASHBOARD_LANGUAGE: lambda v: (
                    validate_dashboard_language(v)
                    == str(v).strip().lower().split("-")[0]
                    or str(v).strip().lower()
                    in ("english", "spanish", "español",
                        "french", "français", "german",
                        "deutsch", "italian", "italiano",
                        "portuguese", "português", "dutch",
                        "nederlands", "polish", "polski",
                        "japanese", "chinese")
                ),
                CONF_DASHBOARD_TILE_SIZE: DASHBOARD_TILE_SIZES,
                CONF_DASHBOARD_CARD_LOOK: DASHBOARD_CARD_LOOKS,
                CONF_DASHBOARD_LAYOUT: DASHBOARD_LAYOUTS,
                CONF_DASHBOARD_PHOTO: lambda v: (
                    not v or validate_dashboard_photo(v) == v.strip()
                ),
                CONF_DASHBOARD_BUTTONS: "bool",
                CONF_DASHBOARD_FEED_ENTITY: lambda v: (
                    not v
                    or validate_dashboard_feed_entity(v)
                    == str(v).strip().lower()
                ),
                CONF_DASHBOARD_ACCENT: lambda v: (
                    validate_dashboard_accent(v) != ""
                ),
            }, optional=(
                CONF_DASHBOARD_PHOTO,
                CONF_DASHBOARD_FEED_ENTITY,
            ))
            if errors:
                self._pending_option_errors = errors
                return await self.async_step_card_look(None)
            if accent_missing:
                # Keep the stored accent exactly (empty means
                # no custom colour); the filled picker value
                # was only so validation had a colour to check.
                user_input[CONF_DASHBOARD_ACCENT] = (
                    validate_dashboard_accent(
                        options.get(CONF_DASHBOARD_ACCENT)
                    )
                )
            card_set = validate_dashboard_card_set(
                user_input.get(CONF_DASHBOARD_CARD_SET)
            )
            # Changing the card-set pick switches the
            # dashboard form to match (same pick, two
            # places). Saving look settings without changing
            # it never yanks a built-in-form user onto the
            # shipped cards.
            sync = {}
            if card_set != effective_dashboard_card_set(
                self._options
            ):
                sync[CONF_DASHBOARD_FORM] = (
                    "card_set" if card_set == "set" else "card"
                )
            elif effective_dashboard_form(self._options) in (
                "card", "card_set"
            ):
                sync[CONF_DASHBOARD_FORM] = (
                    effective_dashboard_form(self._options)
                )
            return self._save({
                **sync,
                CONF_DASHBOARD_CARD_SET: card_set,
                CONF_DASHBOARD_ACCENT_MODE: (
                    validate_dashboard_accent_mode(
                        user_input.get(CONF_DASHBOARD_ACCENT_MODE),
                        user_input.get(CONF_DASHBOARD_ACCENT),
                    )
                ),
                CONF_DASHBOARD_ACCENT: validate_dashboard_accent(
                    user_input.get(CONF_DASHBOARD_ACCENT)
                ),
                CONF_DASHBOARD_THEME: validate_dashboard_theme(
                    user_input.get(CONF_DASHBOARD_THEME)
                ),
                CONF_DASHBOARD_PRESET: validate_dashboard_preset(
                    user_input.get(CONF_DASHBOARD_PRESET)
                ),
                CONF_DASHBOARD_LANGUAGE: validate_dashboard_language(
                    user_input.get(CONF_DASHBOARD_LANGUAGE)
                ),
                CONF_DASHBOARD_TILE_SIZE: (
                    validate_dashboard_tile_size(
                        user_input.get(CONF_DASHBOARD_TILE_SIZE)
                    )
                ),
                CONF_DASHBOARD_CARD_LOOK: (
                    validate_dashboard_card_look(
                        user_input.get(CONF_DASHBOARD_CARD_LOOK)
                    )
                ),
                CONF_DASHBOARD_LAYOUT: validate_dashboard_layout(
                    user_input.get(CONF_DASHBOARD_LAYOUT)
                ),
                CONF_DASHBOARD_PHOTO: validate_dashboard_photo(
                    user_input.get(CONF_DASHBOARD_PHOTO)
                ),
                CONF_DASHBOARD_BUTTONS: validate_dashboard_buttons(
                    user_input.get(CONF_DASHBOARD_BUTTONS)
                ),
                CONF_DASHBOARD_FEED_ENTITY: (
                    validate_dashboard_feed_entity(
                        user_input.get(CONF_DASHBOARD_FEED_ENTITY)
                    )
                ),
            })
        options = self._options
        photo = validate_dashboard_photo(
            options.get(CONF_DASHBOARD_PHOTO)
        )
        feed = validate_dashboard_feed_entity(
            options.get(CONF_DASHBOARD_FEED_ENTITY)
        )
        return self.async_show_form(
            step_id="card_look",
            errors=self._take_pending_option_errors(),
            data_schema=vol.Schema({
                vol.Required(
                    CONF_DASHBOARD_CARD_SET,
                    default=effective_dashboard_card_set(options),
                ): _select(
                    DASHBOARD_CARD_SETS, DASHBOARD_CARD_SET_LABELS
                ),
                vol.Required(
                    CONF_DASHBOARD_ACCENT_MODE,
                    default=validate_dashboard_accent_mode(
                        options.get(CONF_DASHBOARD_ACCENT_MODE),
                        options.get(CONF_DASHBOARD_ACCENT),
                    ),
                ): _select(
                    DASHBOARD_ACCENT_MODES,
                    DASHBOARD_ACCENT_MODE_LABELS,
                ),
                vol.Required(
                    CONF_DASHBOARD_ACCENT,
                    default=dashboard_accent_rgb(
                        options.get(CONF_DASHBOARD_ACCENT)
                    ),
                ): ColorRGBSelector(),
                vol.Required(
                    CONF_DASHBOARD_THEME,
                    default=validate_dashboard_theme(
                        options.get(CONF_DASHBOARD_THEME)
                    ),
                ): _select(DASHBOARD_THEMES, DASHBOARD_THEME_LABELS),
                vol.Required(
                    CONF_DASHBOARD_PRESET,
                    default=validate_dashboard_preset(
                        options.get(CONF_DASHBOARD_PRESET)
                    ),
                ): _select(DASHBOARD_PRESETS, DASHBOARD_PRESET_LABELS),
                vol.Required(
                    CONF_DASHBOARD_LANGUAGE,
                    default=validate_dashboard_language(
                        options.get(CONF_DASHBOARD_LANGUAGE)
                    ),
                ): _select(
                    DASHBOARD_LANGUAGES, DASHBOARD_LANGUAGE_LABELS
                ),
                vol.Required(
                    CONF_DASHBOARD_TILE_SIZE,
                    default=validate_dashboard_tile_size(
                        options.get(CONF_DASHBOARD_TILE_SIZE)
                    ),
                ): _select(
                    DASHBOARD_TILE_SIZES, DASHBOARD_TILE_SIZE_LABELS
                ),
                vol.Required(
                    CONF_DASHBOARD_CARD_LOOK,
                    default=validate_dashboard_card_look(
                        options.get(CONF_DASHBOARD_CARD_LOOK)
                    ),
                ): _select(
                    DASHBOARD_CARD_LOOKS, DASHBOARD_CARD_LOOK_LABELS
                ),
                vol.Required(
                    CONF_DASHBOARD_LAYOUT,
                    default=validate_dashboard_layout(
                        options.get(CONF_DASHBOARD_LAYOUT)
                    ),
                ): _select(DASHBOARD_LAYOUTS, DASHBOARD_LAYOUT_LABELS),
                vol.Optional(
                    CONF_DASHBOARD_PHOTO,
                    description={"suggested_value": photo},
                ): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.URL)
                ),
                vol.Required(
                    CONF_DASHBOARD_BUTTONS,
                    default=validate_dashboard_buttons(
                        options.get(CONF_DASHBOARD_BUTTONS)
                    ) == "on",
                ): BooleanSelector(),
                vol.Optional(
                    CONF_DASHBOARD_FEED_ENTITY,
                    description={"suggested_value": feed or None},
                ): EntitySelector(
                    EntitySelectorConfig(
                        domain=[
                            "button",
                            "switch",
                            "timer",
                            "input_boolean",
                            "script",
                        ]
                    )
                ),
            }),
        )

    async def async_step_readings(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Units, rounding, spectrum fetch and card tiles."""
        if user_input is not None:
            options = self._options
            user_input = self._with_stored_picks(user_input, {
                "poll_interval_minutes": validate_poll_interval(
                    options.get("poll_interval_minutes")
                ),
                CONF_CONCENTRATION_UNIT: (
                    validate_concentration_unit(
                        options.get(CONF_CONCENTRATION_UNIT)
                    )
                ),
                CONF_TEMPERATURE_UNIT: validate_temperature_unit(
                    options.get(CONF_TEMPERATURE_UNIT)
                ),
                CONF_NH4_UNIT: validate_nh4_unit(
                    options.get(CONF_NH4_UNIT)
                ),
                CONF_NH4_DECIMALS: str(validate_nh4_decimals(
                    options.get(CONF_NH4_DECIMALS)
                )),
                CONF_SPECTRUM: validate_spectrum(
                    options.get(CONF_SPECTRUM)
                ) == "on",
                CONF_DASHBOARD_READINGS: list(
                    validate_dashboard_readings(
                        options.get(CONF_DASHBOARD_READINGS)
                    )
                ),
            })
            errors = _invalid_option_picks(user_input, {
                "poll_interval_minutes": lambda v: (
                    isinstance(v, (int, float))
                    and not isinstance(v, bool)
                    and MIN_POLL_INTERVAL_MINUTES <= v
                    <= MAX_POLL_INTERVAL_MINUTES
                ),
                CONF_CONCENTRATION_UNIT: CONCENTRATION_UNITS,
                CONF_TEMPERATURE_UNIT: TEMPERATURE_UNITS,
                CONF_NH4_UNIT: NH4_UNITS,
                CONF_NH4_DECIMALS: lambda v: (
                    str(v) in [str(c) for c in NH4_DECIMAL_CHOICES]
                ),
                CONF_SPECTRUM: "bool",
                CONF_DASHBOARD_READINGS: (
                    "list", DASHBOARD_READING_KEYS
                ),
            })
            if errors:
                self._pending_option_errors = errors
                return await self.async_step_readings(None)
            return self._save({
                "poll_interval_minutes": validate_poll_interval(
                    user_input.get("poll_interval_minutes")
                ),
                CONF_CONCENTRATION_UNIT: validate_concentration_unit(
                    user_input.get(CONF_CONCENTRATION_UNIT)
                ),
                CONF_TEMPERATURE_UNIT: validate_temperature_unit(
                    user_input.get(CONF_TEMPERATURE_UNIT)
                ),
                CONF_NH4_UNIT: validate_nh4_unit(
                    user_input.get(CONF_NH4_UNIT)
                ),
                CONF_NH4_DECIMALS: validate_nh4_decimals(
                    user_input.get(CONF_NH4_DECIMALS)
                ),
                CONF_SPECTRUM: validate_spectrum(
                    user_input.get(CONF_SPECTRUM)
                ),
                CONF_DASHBOARD_READINGS: list(
                    validate_dashboard_readings(
                        user_input.get(CONF_DASHBOARD_READINGS)
                    )
                ),
            })
        options = self._options
        return self.async_show_form(
            step_id="readings",
            errors=self._take_pending_option_errors(),
            data_schema=vol.Schema({
                vol.Required(
                    "poll_interval_minutes",
                    default=validate_poll_interval(
                        options.get("poll_interval_minutes")
                    ),
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=MIN_POLL_INTERVAL_MINUTES,
                        max=MAX_POLL_INTERVAL_MINUTES,
                        step=1,
                        unit_of_measurement="min",
                        mode=NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(
                    CONF_CONCENTRATION_UNIT,
                    default=validate_concentration_unit(
                        options.get(CONF_CONCENTRATION_UNIT)
                    ),
                ): _select(CONCENTRATION_UNITS),
                vol.Required(
                    CONF_TEMPERATURE_UNIT,
                    default=validate_temperature_unit(
                        options.get(CONF_TEMPERATURE_UNIT)
                    ),
                ): _select(TEMPERATURE_UNITS),
                vol.Required(
                    CONF_NH4_UNIT,
                    default=validate_nh4_unit(
                        options.get(CONF_NH4_UNIT)
                    ),
                ): _select(NH4_UNITS),
                vol.Required(
                    CONF_NH4_DECIMALS,
                    default=str(validate_nh4_decimals(
                        options.get(CONF_NH4_DECIMALS)
                    )),
                ): _select(
                    [str(p) for p in NH4_DECIMAL_CHOICES],
                    {str(p): NH4_DECIMAL_LABELS[p]
                     for p in NH4_DECIMAL_CHOICES},
                ),
                vol.Required(
                    CONF_SPECTRUM,
                    default=validate_spectrum(
                        options.get(CONF_SPECTRUM)
                    ) == "on",
                ): BooleanSelector(),
                vol.Required(
                    CONF_DASHBOARD_READINGS,
                    default=list(validate_dashboard_readings(
                        options.get(CONF_DASHBOARD_READINGS)
                    )),
                ): _select(
                    DASHBOARD_READING_KEYS,
                    DASHBOARD_READING_LABELS,
                    multiple=True,
                ),
            }),
        )

    async def async_step_graphs(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """History graph window and safe-line overlay."""
        if user_input is not None:
            options = self._options
            user_input = self._with_stored_picks(user_input, {
                CONF_DASHBOARD_GRAPH_HOURS: str(
                    validate_dashboard_graph_hours(
                        options.get(CONF_DASHBOARD_GRAPH_HOURS)
                    )
                ),
                CONF_DASHBOARD_RANGE_LINES: (
                    validate_dashboard_range_lines(
                        options.get(CONF_DASHBOARD_RANGE_LINES)
                    )
                ),
            })
            errors = _invalid_option_picks(user_input, {
                CONF_DASHBOARD_GRAPH_HOURS: lambda v: (
                    str(v) in [
                        str(c)
                        for c in DASHBOARD_GRAPH_HOUR_CHOICES
                    ]
                ),
                CONF_DASHBOARD_RANGE_LINES:
                    DASHBOARD_RANGE_LINE_CHOICES,
            })
            if errors:
                self._pending_option_errors = errors
                return await self.async_step_graphs(None)
            return self._save({
                CONF_DASHBOARD_GRAPH_HOURS: (
                    validate_dashboard_graph_hours(
                        user_input.get(CONF_DASHBOARD_GRAPH_HOURS)
                    )
                ),
                CONF_DASHBOARD_RANGE_LINES: (
                    validate_dashboard_range_lines(
                        user_input.get(CONF_DASHBOARD_RANGE_LINES)
                    )
                ),
            })
        options = self._options
        return self.async_show_form(
            step_id="graphs",
            errors=self._take_pending_option_errors(),
            data_schema=vol.Schema({
                vol.Required(
                    CONF_DASHBOARD_GRAPH_HOURS,
                    default=str(validate_dashboard_graph_hours(
                        options.get(CONF_DASHBOARD_GRAPH_HOURS)
                    )),
                ): _select(
                    [str(h) for h in DASHBOARD_GRAPH_HOUR_CHOICES],
                    {str(h): DASHBOARD_GRAPH_HOUR_LABELS[h]
                     for h in DASHBOARD_GRAPH_HOUR_CHOICES},
                ),
                vol.Required(
                    CONF_DASHBOARD_RANGE_LINES,
                    default=validate_dashboard_range_lines(
                        options.get(CONF_DASHBOARD_RANGE_LINES)
                    ),
                ): _select(
                    DASHBOARD_RANGE_LINE_CHOICES,
                    DASHBOARD_RANGE_LINE_LABELS,
                ),
            }),
        )

    async def async_step_safety(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """User-limit preset confirmation.

        Saving Reef/Freshwater/Off here is the confirmation:
        only then may anything judge readings against the
        limits. Until then the preset is an unconfirmed
        suggestion (existing entries included) and the form
        shows that state instead of preselecting Reef.
        Numbers are tweaked on the device page; picking a
        different preset resets the tweaks.
        """
        if user_input is not None:
            errors = _invalid_option_picks(user_input, {
                CONF_GRAPH_RANGES: GRAPH_RANGE_CHOICES,
            })
            if errors:
                self._pending_option_errors = errors
                return await self.async_step_safety(None)
            picked = validate_graph_ranges(
                user_input.get(CONF_GRAPH_RANGES)
            )
            if picked == GRAPH_RANGES_UNCONFIRMED:
                # Stay unconfirmed, keeping any stored preset
                # values the lines already show.
                return self._save({
                    CONF_GRAPH_RANGES: validate_graph_ranges(
                        self._options.get(CONF_GRAPH_RANGES)
                    ),
                    CONF_GRAPH_RANGES_CONFIRMED: False,
                })
            return self._save({
                CONF_GRAPH_RANGES: picked,
                CONF_GRAPH_RANGES_CONFIRMED: True,
            })
        options = self._options
        current = (
            validate_graph_ranges(options.get(CONF_GRAPH_RANGES))
            if graph_ranges_confirmed(options)
            or validate_graph_ranges(
                options.get(CONF_GRAPH_RANGES)
            )
            == "off"
            else GRAPH_RANGES_UNCONFIRMED
        )
        return self.async_show_form(
            step_id="safety",
            errors=self._take_pending_option_errors(),
            data_schema=vol.Schema({
                vol.Required(
                    CONF_GRAPH_RANGES,
                    default=current,
                ): _select(GRAPH_RANGE_CHOICES, GRAPH_RANGE_LABELS),
            }),
        )
