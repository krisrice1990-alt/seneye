"""Config flow for Seneye.

New entries get a random stable identity, independent of the account
email, so reconfiguring to a new email preserves devices/entities.
Older entries keep their existing unique ID untouched. Duplicate
accounts are detected from stored email (and the legacy hashed ID)
before any validation request is sent. The password is stored in
the config entry only; it is never logged.
"""

from __future__ import annotations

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
    CONF_DASHBOARD_ALERT_BANNER,
    CONF_DASHBOARD_BIG_SPECTRUM,
    CONF_DASHBOARD_GAUGES,
    CONF_DASHBOARD_LONG_TERM_STATS,
    CONF_DASHBOARD_SLIDE_COUNTDOWN,
    CONF_DASHBOARD_TANK_COMPARE,
    CONF_DASHBOARD_CARD_ORDER,
    CONF_DASHBOARD_CARDS,
    CONF_DASHBOARD_FORM,
    CONF_DASHBOARD_GRAPH_HOURS,
    CONF_DASHBOARD_HEADER,
    CONF_DASHBOARD_RANGE_LINES,
    CONF_GRAPH_RANGES,
    CONF_SPECTRUM,
    DASHBOARD_CARD_KEYS,
    DASHBOARD_CARD_LABELS,
    DASHBOARD_CARD_ORDER_LABELS,
    DASHBOARD_CARD_ORDERS,
    DASHBOARD_FORM_LABELS,
    DASHBOARD_FORMS,
    DASHBOARD_GRAPH_HOUR_CHOICES,
    DASHBOARD_GRAPH_HOUR_LABELS,
    DASHBOARD_HEADER_CHOICES,
    DASHBOARD_HEADER_LABELS,
    DASHBOARD_RANGE_LINE_CHOICES,
    DASHBOARD_RANGE_LINE_LABELS,
    DASHBOARD_TOGGLE_CHOICES,
    DASHBOARD_TOGGLE_LABELS,
    GRAPH_RANGE_LABELS,
    GRAPH_RANGE_PRESETS,
    SPECTRUM_CHOICES,
    SPECTRUM_LABELS,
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
    validate_concentration_unit,
    validate_dashboard_card_order,
    validate_dashboard_cards,
    validate_dashboard_form,
    validate_dashboard_graph_hours,
    validate_dashboard_header,
    validate_dashboard_range_lines,
    validate_dashboard_toggle,
    validate_graph_ranges,
    validate_nh4_decimals,
    validate_nh4_unit,
    validate_poll_interval,
    validate_spectrum,
    validate_temperature_unit,
)

_LOGGER = logging.getLogger(__name__)

# Bridges validation (up to 3 attempts x 15s timeout) plus the gap
# between a flow returning create/update and HA making the entry
# visible to another simultaneous flow. Values are
# (monotonic expiry, owner token) keyed by normalized email; only
# the owner can release or refresh its reservation.
_ACCOUNT_RESERVATIONS: dict[str, tuple[float, str]] = {}
_RESERVATION_SECONDS = 120.0


def _prune_reservations(now: float | None = None) -> None:
    current = time.monotonic() if now is None else now
    for email, (expiry, _token) in list(_ACCOUNT_RESERVATIONS.items()):
        if expiry <= current:
            _ACCOUNT_RESERVATIONS.pop(email, None)


def _reserve_account(email: str) -> str | None:
    """Reserve an account for validation; return owner token or None."""
    _prune_reservations()
    normalized = normalize_email(email)
    if normalized in _ACCOUNT_RESERVATIONS:
        return None
    token = uuid.uuid4().hex
    _ACCOUNT_RESERVATIONS[normalized] = (
        time.monotonic() + _RESERVATION_SECONDS,
        token,
    )
    return token


def _refresh_account(email: str, token: str | None) -> None:
    normalized = normalize_email(email)
    current = _ACCOUNT_RESERVATIONS.get(normalized)
    if token is not None and current is not None and current[1] == token:
        _ACCOUNT_RESERVATIONS[normalized] = (
            time.monotonic() + _RESERVATION_SECONDS,
            token,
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
        return 0, "no_devices"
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

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            email = str(user_input.get(CONF_EMAIL, "")).strip()
            password = str(user_input.get(CONF_PASSWORD, ""))
            if self._duplicate_entry(email) is not None:
                return self.async_abort(reason="already_configured")
            reservation = _reserve_account(email)
            if reservation is None:
                return self.async_abort(reason="already_configured")
            try:
                _count, error = await _async_validate(
                    self.hass, email, password
                )
            except Exception:
                _release_account(email, reservation)
                raise
            if error is None:
                _refresh_account(email, reservation)
                # Random identity: email can later change in
                # reconfigure without orphaning devices/entities.
                await self.async_set_unique_id(uuid.uuid4().hex)
                self._abort_if_unique_id_configured()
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
            reservation: str | None = None
            if not same_account:
                reservation = _reserve_account(email)
                if reservation is None:
                    return self.async_abort(reason="already_configured")
            try:
                _count, error = await _async_validate(
                    self.hass, email, password
                )
            except Exception:
                _release_account(email, reservation)
                raise
            if error is None:
                _refresh_account(email, reservation)
                # Deliberately do not touch entry.unique_id: device
                # and entity unique IDs derive from it.
                await self._async_update_entry_once(
                    entry,
                    data={
                        **entry.data,
                        CONF_EMAIL: email,
                        CONF_PASSWORD: password,
                    },
                    title=account_label(email),
                )
                return self.async_abort(reason="reconfigure_successful")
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
            _count, error = await _async_validate(self.hass, email, password)
            if error is None:
                await self._async_update_entry_once(
                    entry,
                    data={**entry.data, CONF_PASSWORD: password},
                )
                return self.async_abort(reason="reauth_successful")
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


class SeneyeOptionsFlow(OptionsFlow):
    """Poll interval option.

    The entry is stored privately rather than read from
    ``self.config_entry`` so this works on HA 2024.11, before the
    framework provided that property.
    """

    def __init__(self, config_entry: ConfigEntry) -> None:
        self._seneye_entry = config_entry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(
                data={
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
                    CONF_DASHBOARD_FORM: validate_dashboard_form(
                        user_input.get(CONF_DASHBOARD_FORM)
                    ),
                    CONF_GRAPH_RANGES: validate_graph_ranges(
                        user_input.get(CONF_GRAPH_RANGES)
                    ),
                    CONF_SPECTRUM: validate_spectrum(
                        user_input.get(CONF_SPECTRUM)
                    ),
                    CONF_DASHBOARD_GRAPH_HOURS: (
                        validate_dashboard_graph_hours(
                            user_input.get(CONF_DASHBOARD_GRAPH_HOURS)
                        )
                    ),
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
                    CONF_DASHBOARD_RANGE_LINES: (
                        validate_dashboard_range_lines(
                            user_input.get(CONF_DASHBOARD_RANGE_LINES)
                        )
                    ),
                    CONF_DASHBOARD_ALERT_BANNER: (
                        validate_dashboard_toggle(
                            CONF_DASHBOARD_ALERT_BANNER,
                            user_input.get(CONF_DASHBOARD_ALERT_BANNER),
                        )
                    ),
                    CONF_DASHBOARD_GAUGES: validate_dashboard_toggle(
                        CONF_DASHBOARD_GAUGES,
                        user_input.get(CONF_DASHBOARD_GAUGES),
                    ),
                    CONF_DASHBOARD_SLIDE_COUNTDOWN: (
                        validate_dashboard_toggle(
                            CONF_DASHBOARD_SLIDE_COUNTDOWN,
                            user_input.get(
                                CONF_DASHBOARD_SLIDE_COUNTDOWN
                            ),
                        )
                    ),
                    CONF_DASHBOARD_LONG_TERM_STATS: (
                        validate_dashboard_toggle(
                            CONF_DASHBOARD_LONG_TERM_STATS,
                            user_input.get(
                                CONF_DASHBOARD_LONG_TERM_STATS
                            ),
                        )
                    ),
                    CONF_DASHBOARD_TANK_COMPARE: (
                        validate_dashboard_toggle(
                            CONF_DASHBOARD_TANK_COMPARE,
                            user_input.get(CONF_DASHBOARD_TANK_COMPARE),
                        )
                    ),
                    CONF_DASHBOARD_BIG_SPECTRUM: (
                        validate_dashboard_toggle(
                            CONF_DASHBOARD_BIG_SPECTRUM,
                            user_input.get(CONF_DASHBOARD_BIG_SPECTRUM),
                        )
                    ),
                }
            )
        current = validate_poll_interval(
            self._seneye_entry.options.get("poll_interval_minutes")
        )
        current_unit = validate_concentration_unit(
            self._seneye_entry.options.get(CONF_CONCENTRATION_UNIT)
        )
        current_temp_unit = validate_temperature_unit(
            self._seneye_entry.options.get(CONF_TEMPERATURE_UNIT)
        )
        current_nh4_unit = validate_nh4_unit(
            self._seneye_entry.options.get(CONF_NH4_UNIT)
        )
        current_nh4_decimals = validate_nh4_decimals(
            self._seneye_entry.options.get(CONF_NH4_DECIMALS)
        )
        current_dashboard_form = validate_dashboard_form(
            self._seneye_entry.options.get(CONF_DASHBOARD_FORM)
        )
        current_graph_ranges = validate_graph_ranges(
            self._seneye_entry.options.get(CONF_GRAPH_RANGES)
        )
        current_spectrum = validate_spectrum(
            self._seneye_entry.options.get(CONF_SPECTRUM)
        )
        current_graph_hours = validate_dashboard_graph_hours(
            self._seneye_entry.options.get(CONF_DASHBOARD_GRAPH_HOURS)
        )
        current_cards = list(
            validate_dashboard_cards(
                self._seneye_entry.options.get(CONF_DASHBOARD_CARDS)
            )
        )
        current_card_order = validate_dashboard_card_order(
            self._seneye_entry.options.get(CONF_DASHBOARD_CARD_ORDER)
        )
        current_header = validate_dashboard_header(
            self._seneye_entry.options.get(CONF_DASHBOARD_HEADER)
        )
        current_range_lines = validate_dashboard_range_lines(
            self._seneye_entry.options.get(CONF_DASHBOARD_RANGE_LINES)
        )
        current_toggles = {
            key: validate_dashboard_toggle(
                key, self._seneye_entry.options.get(key)
            )
            for key in (
                CONF_DASHBOARD_ALERT_BANNER,
                CONF_DASHBOARD_GAUGES,
                CONF_DASHBOARD_SLIDE_COUNTDOWN,
                CONF_DASHBOARD_LONG_TERM_STATS,
                CONF_DASHBOARD_TANK_COMPARE,
                CONF_DASHBOARD_BIG_SPECTRUM,
            )
        }
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        "poll_interval_minutes", default=current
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
                        CONF_CONCENTRATION_UNIT, default=current_unit
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=list(CONCENTRATION_UNITS),
                            mode=SelectSelectorMode.DROPDOWN,
                        )
                    ),
                    vol.Required(
                        CONF_TEMPERATURE_UNIT, default=current_temp_unit
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=list(TEMPERATURE_UNITS),
                            mode=SelectSelectorMode.DROPDOWN,
                        )
                    ),
                    vol.Required(
                        CONF_NH4_UNIT, default=current_nh4_unit
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=list(NH4_UNITS),
                            mode=SelectSelectorMode.DROPDOWN,
                        )
                    ),
                    vol.Required(
                        CONF_NH4_DECIMALS,
                        default=str(current_nh4_decimals),
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=[
                                {
                                    "value": str(places),
                                    "label": NH4_DECIMAL_LABELS[places],
                                }
                                for places in NH4_DECIMAL_CHOICES
                            ],
                            mode=SelectSelectorMode.DROPDOWN,
                        )
                    ),
                    vol.Required(
                        CONF_DASHBOARD_FORM,
                        default=current_dashboard_form,
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=[
                                {
                                    "value": form,
                                    "label": DASHBOARD_FORM_LABELS[form],
                                }
                                for form in DASHBOARD_FORMS
                            ],
                            mode=SelectSelectorMode.DROPDOWN,
                        )
                    ),
                    vol.Required(
                        CONF_GRAPH_RANGES,
                        default=current_graph_ranges,
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=[
                                {
                                    "value": preset,
                                    "label": GRAPH_RANGE_LABELS[preset],
                                }
                                for preset in GRAPH_RANGE_PRESETS
                            ],
                            mode=SelectSelectorMode.DROPDOWN,
                        )
                    ),
                    vol.Required(
                        CONF_SPECTRUM,
                        default=current_spectrum,
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=[
                                {
                                    "value": choice,
                                    "label": SPECTRUM_LABELS[choice],
                                }
                                for choice in SPECTRUM_CHOICES
                            ],
                            mode=SelectSelectorMode.DROPDOWN,
                        )
                    ),
                    vol.Required(
                        CONF_DASHBOARD_GRAPH_HOURS,
                        default=str(current_graph_hours),
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=[
                                {
                                    "value": str(hours),
                                    "label": DASHBOARD_GRAPH_HOUR_LABELS[
                                        hours
                                    ],
                                }
                                for hours in DASHBOARD_GRAPH_HOUR_CHOICES
                            ],
                            mode=SelectSelectorMode.DROPDOWN,
                        )
                    ),
                    vol.Required(
                        CONF_DASHBOARD_CARDS,
                        default=current_cards,
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=[
                                {
                                    "value": key,
                                    "label": DASHBOARD_CARD_LABELS[key],
                                }
                                for key in DASHBOARD_CARD_KEYS
                            ],
                            multiple=True,
                            mode=SelectSelectorMode.LIST,
                        )
                    ),
                    vol.Required(
                        CONF_DASHBOARD_CARD_ORDER,
                        default=current_card_order,
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=[
                                {
                                    "value": order,
                                    "label": DASHBOARD_CARD_ORDER_LABELS[
                                        order
                                    ],
                                }
                                for order in DASHBOARD_CARD_ORDERS
                            ],
                            mode=SelectSelectorMode.DROPDOWN,
                        )
                    ),
                    vol.Required(
                        CONF_DASHBOARD_HEADER,
                        default=current_header,
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=[
                                {
                                    "value": choice,
                                    "label": DASHBOARD_HEADER_LABELS[choice],
                                }
                                for choice in DASHBOARD_HEADER_CHOICES
                            ],
                            mode=SelectSelectorMode.DROPDOWN,
                        )
                    ),
                    vol.Required(
                        CONF_DASHBOARD_RANGE_LINES,
                        default=current_range_lines,
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=[
                                {
                                    "value": choice,
                                    "label": DASHBOARD_RANGE_LINE_LABELS[
                                        choice
                                    ],
                                }
                                for choice in DASHBOARD_RANGE_LINE_CHOICES
                            ],
                            mode=SelectSelectorMode.DROPDOWN,
                        )
                    ),
                    **{
                        vol.Required(
                            key, default=current_toggles[key]
                        ): SelectSelector(
                            SelectSelectorConfig(
                                options=[
                                    {
                                        "value": choice,
                                        "label": DASHBOARD_TOGGLE_LABELS[
                                            choice
                                        ],
                                    }
                                    for choice in DASHBOARD_TOGGLE_CHOICES
                                ],
                                mode=SelectSelectorMode.DROPDOWN,
                            )
                        )
                        for key in current_toggles
                    },
                }
            ),
        )
