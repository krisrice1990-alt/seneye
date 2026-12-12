"""Data update coordinator for Seneye.

One device-list GET per poll, shared by every entity and every tank
on the account. Readings only change every 30 minutes on the device
and the API is rate-limited, so the default poll is 5 minutes.

Debugging: enable debug logging (Settings -> Devices & services ->
Seneye -> three-dot menu -> Enable debug logging) and every poll
logs one summary line. The account email and password never appear
in any log line or in the stored error text; errors are scrubbed in
api.py before they get here, and scrubbed again here as a second
line of defence.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    SeneyeAuthError,
    SeneyeClient,
    SeneyeDevice,
    SeneyeError,
    scrub_secrets,
)
from .const import CONF_EMAIL, CONF_PASSWORD, DOMAIN

_LOGGER = logging.getLogger(__name__)

# Back off after consecutive failures so an outage (or a rate limit)
# is not hammered; the interval returns to normal on first success.
_MAX_BACKOFF_MINUTES = 60


def _device_snapshot(device: SeneyeDevice) -> dict[str, Any]:
    """Plain-data device snapshot for diagnostics. No credentials."""
    return {
        "description": device.description,
        "model": device.model,
        "status": device.status_text,
        "source": device.source,
        "out_of_water": device.out_of_water,
        "wrong_slide": device.wrong_slide,
        "slide_expired": device.slide_expired(),
        "slide_expires": (
            device.slide_expires.isoformat()
            if device.slide_expires is not None
            else None
        ),
        "slide_days_left": device.slide_days_left(),
        "maintenance_active": device.maintenance_active,
        "maintenance_ends": (
            device.maintenance_ends.isoformat()
            if device.maintenance_ends is not None
            else None
        ),
        "last_experiment": (
            device.last_experiment.isoformat()
            if device.last_experiment is not None
            else None
        ),
        "readings": {
            key: reading.curr for key, reading in device.readings.items()
        },
    }


class SeneyeCoordinator(DataUpdateCoordinator[dict[str, SeneyeDevice]]):
    """Poll all Seneye devices on one cloud account."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: SeneyeClient,
        poll_interval_minutes: int,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            # Entry title only: coordinator name lands in HA's own
            # error log lines, and the account email must not.
            name=f"{DOMAIN} {entry.title}",
            update_interval=timedelta(minutes=poll_interval_minutes),
        )
        self.entry = entry
        self.client = client
        self._base_interval_minutes = poll_interval_minutes
        self._consecutive_failures = 0
        self.last_attempt_time: datetime | None = None
        self.last_success_time: datetime | None = None
        self.last_error: str | None = None
        self.last_error_type: str | None = None

    @property
    def consecutive_failures(self) -> int:
        return self._consecutive_failures

    def _scrub(self, text: str) -> str:
        return scrub_secrets(
            text,
            self.entry.data.get(CONF_EMAIL),
            self.entry.data.get(CONF_PASSWORD),
        )

    def debug_snapshot(self) -> dict[str, Any]:
        """Plain-data snapshot for diagnostics. No credentials, ever."""
        return {
            "connection": {
                "poll_interval_minutes": self._base_interval_minutes,
                "current_interval_minutes": (
                    self.update_interval.total_seconds() / 60
                    if self.update_interval is not None
                    else None
                ),
                "connection_method": self.client.connection_method,
                "auth_method": self.client.auth_method,
                "endpoint": self.client.endpoint,
                "last_update_success": self.last_update_success,
                "last_attempt_time": (
                    self.last_attempt_time.isoformat()
                    if self.last_attempt_time is not None
                    else None
                ),
                "last_success_time": (
                    self.last_success_time.isoformat()
                    if self.last_success_time is not None
                    else None
                ),
                "consecutive_failures": self._consecutive_failures,
                "last_error_type": self.last_error_type,
                "last_error": self.last_error,
                "device_count": len(self.data) if self.data else 0,
            },
            "devices": [
                _device_snapshot(device)
                for device in (self.data or {}).values()
            ],
        }

    async def _async_update_data(self) -> dict[str, SeneyeDevice]:
        self.last_attempt_time = datetime.now(timezone.utc)
        try:
            devices = await self.client.async_fetch_devices()
        except SeneyeAuthError as err:
            # Password changed or account locked: ask the user to
            # re-enter it instead of failing silently forever.
            self.last_error_type = type(err).__name__
            self.last_error = self._scrub(str(err))
            raise ConfigEntryAuthFailed(self.last_error) from err
        except SeneyeError as err:
            self._consecutive_failures += 1
            backoff = min(
                self._base_interval_minutes
                * (2 ** min(self._consecutive_failures, 4)),
                max(self._base_interval_minutes, _MAX_BACKOFF_MINUTES),
            )
            self.update_interval = timedelta(minutes=backoff)
            self.last_error_type = type(err).__name__
            self.last_error = self._scrub(str(err))
            _LOGGER.debug(
                "Seneye poll failed (%s: %s); %d failure(s) in a row, "
                "next try in %.0f min",
                self.last_error_type,
                self.last_error,
                self._consecutive_failures,
                backoff,
            )
            # Entities go unavailable; never report a fake value.
            raise UpdateFailed(
                f"Seneye cloud unreachable: {self.last_error}"
            ) from err

        if self._consecutive_failures:
            _LOGGER.info(
                "Seneye is answering again after %d failed poll(s)",
                self._consecutive_failures,
            )
        self._consecutive_failures = 0
        self.last_error = None
        self.last_error_type = None
        self.last_success_time = datetime.now(timezone.utc)
        self.update_interval = timedelta(minutes=self._base_interval_minutes)
        _LOGGER.debug(
            "Seneye poll ok: %d device(s), next poll in %d min",
            len(devices),
            self._base_interval_minutes,
        )
        return {device.device_id: device for device in devices}


