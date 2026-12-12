"""Config flow for Seneye.

The account email identifies the entry (stored hashed as the unique
ID, so the address itself is not the identifier). The password is
stored in the config entry only; it is never logged.
"""

from __future__ import annotations

import logging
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
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    SeneyeAuthError,
    account_unique_id,
    SeneyeClient,
    SeneyeConnectionError,
    SeneyeInvalidResponseError,
)
from .const import (
    CONF_EMAIL,
    CONF_PASSWORD,
    DEFAULT_POLL_INTERVAL_MINUTES,
    DOMAIN,
    MAX_POLL_INTERVAL_MINUTES,
    MIN_POLL_INTERVAL_MINUTES,
    REQUEST_TIMEOUT,
)

_LOGGER = logging.getLogger(__name__)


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
    except SeneyeInvalidResponseError:
        return 0, "invalid_response"
    except SeneyeConnectionError:
        return 0, "cannot_connect"
    if not devices:
        return 0, "no_devices"
    _LOGGER.debug(
        "Seneye validation ok: %d device(s), auth method %s",
        len(devices),
        client.auth_method,
    )
    return len(devices), None


class SeneyeConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Seneye."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            email = user_input[CONF_EMAIL].strip()
            password = user_input[CONF_PASSWORD]
            _count, error = await _async_validate(self.hass, email, password)
            if error is None:
                await self.async_set_unique_id(account_unique_id(email))
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title="Seneye",
                    data={CONF_EMAIL: email, CONF_PASSWORD: password},
                )
            errors["base"] = error

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_EMAIL): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.EMAIL)
                    ),
                    vol.Required(CONF_PASSWORD): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.PASSWORD)
                    ),
                }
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
            email = entry.data[CONF_EMAIL]
            password = user_input[CONF_PASSWORD]
            _count, error = await _async_validate(self.hass, email, password)
            if error is None:
                self.hass.config_entries.async_update_entry(
                    entry, data={**entry.data, CONF_PASSWORD: password}
                )
                await self.hass.config_entries.async_reload(entry.entry_id)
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
        return SeneyeOptionsFlow()


class SeneyeOptionsFlow(OptionsFlow):
    """Poll interval option."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(
                data={
                    "poll_interval_minutes": int(
                        user_input["poll_interval_minutes"]
                    )
                }
            )
        current = self.config_entry.options.get(
            "poll_interval_minutes", DEFAULT_POLL_INTERVAL_MINUTES
        )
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
                    )
                }
            ),
        )
