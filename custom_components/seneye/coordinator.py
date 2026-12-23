"""Data update coordinator for Seneye.

One primary device-list GET per poll, shared by every entity and
every tank on the account; supplemental routes only fill fields
the primary list did not report (see api.py). Readings only
change every 30 minutes on the device and the API is
rate-limited, so the default poll is 5 minutes.

Debugging: enable debug logging (Settings -> Devices & services ->
Seneye -> three-dot menu -> Enable debug logging) and every poll
logs one summary line. The account email and password never appear
in any log line or in the stored error text; errors are scrubbed in
api.py before they get here, and scrubbed again here as a second
line of defence.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    MaintenanceState,
    SeneyeAuthError,
    SeneyeClient,
    SeneyeDevice,
    SeneyeError,
    SeneyeWriteError,
    SlideActivation,
    scrub_secrets,
)
from .const import (
    CONF_EMAIL,
    CONF_GRAPH_RANGES,
    CONF_PASSWORD,
    CONF_RANGE_TWEAKS,
    DOMAIN,
    range_tweaks_for_preset,
    validate_graph_ranges,
)
from .web import (
    SeneyeWebClient,
    SeneyeWebError,
    SpectrumReading,
    spectrum_is_fresh,
)

_LOGGER = logging.getLogger(__name__)

# Back off after consecutive failures so an outage (or a rate limit)
# is not hammered; the interval returns to normal on first success.
_MAX_BACKOFF_MINUTES = 60

# Spectrum readings change with the 30-minute device readings, and
# the website route is heavier than the API (login + widgets), so
# it is fetched at most every 30 minutes in the background. Core
# polling never waits for it and never fails because of it.
_SPECTRUM_INTERVAL = timedelta(minutes=30)
_SPECTRUM_MAX_BACKOFF = timedelta(hours=6)
_SPECTRUM_TIMEOUT = 45  # seconds, whole website fetch


def _device_snapshot(device: SeneyeDevice) -> dict[str, Any]:
    """Plain-data device snapshot for diagnostics. No credentials."""
    # Diagnostics are meant to be shared: no tank name, source, or
    # slide serial here.
    return {
        "model": device.model,
        # Tri-state flags as reported; None = not reported,
        # never rendered as off/Connected/fresh/slide-fine.
        "status": device.status_text,
        "disconnected": device.disconnected,
        "stale": device.is_stale(),
        "out_of_water": device.out_of_water,
        "wrong_slide": device.wrong_slide,
        "slide_expired": device.slide_expired(),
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
        *,
        spectrum_enabled: bool = False,
        web_client: SeneyeWebClient | None = None,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            # Entry title only: coordinator name lands in HA's own
            # error log lines, and the account email must not.
            name=DOMAIN,
            config_entry=entry,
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
        # One write at a time: maintenance is a server-side toggle,
        # so two overlapping posts would flip it twice.
        self._write_lock = asyncio.Lock()
        # Tweaked graph range line values, (device_id, line_key)
        # -> canonical value. See ranges.py; empty = preset values.
        # Seeded from the settings-backup snapshot's copy of the
        # options when an entry was restored, so tweaks survive
        # remove/re-add; the number entities' restore-state then
        # overwrites with anything newer. A preset switch seeds
        # nothing (tweaks reset, same as restore-state).
        self.range_values: dict[tuple[str, str], float] = (
            range_tweaks_for_preset(
                entry.options.get(CONF_RANGE_TWEAKS),
                validate_graph_ranges(
                    entry.options.get(CONF_GRAPH_RANGES)
                ),
            )
        )
        # Light spectrum from the seneye.me website (web.py).
        # device_id -> latest reading; empty when off/unavailable.
        self.spectrum_enabled = spectrum_enabled
        self.web_client = web_client
        self.spectrum: dict[str, SpectrumReading] = {}
        self.spectrum_last_success: datetime | None = None
        self.spectrum_last_error: str | None = None
        self._spectrum_failures = 0
        self._spectrum_next_attempt: datetime | None = None
        self._spectrum_task: asyncio.Task | None = None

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
            "spectrum": {
                "enabled": self.spectrum_enabled,
                "device_count": len(self.spectrum),
                "lux_device_count": sum(
                    1
                    for reading in self.spectrum.values()
                    if getattr(reading, "lux_reading", None)
                    is not None
                ),
                # Which widget each tank's spectrum came from:
                # PAR bars only ever come from the PAR widget,
                # Lux bars only from the LUX widget.
                "sources": sorted(
                    str(getattr(reading, "source", "unknown"))
                    for reading in self.spectrum.values()
                ),
                "measured_at": sorted(
                    reading.measured_at.isoformat()
                    for reading in self.spectrum.values()
                    if getattr(reading, "measured_at", None)
                    is not None
                ),
                "last_success_time": (
                    self.spectrum_last_success.isoformat()
                    if self.spectrum_last_success is not None
                    else None
                ),
                "last_error": self.spectrum_last_error,
            },
            "devices": [
                _device_snapshot(device)
                for device in (self.data or {}).values()
            ],
            # TEMPORARY (2026-12-21): field names Seneye sent,
            # no values. Remove once readings are owner-proven.
            "debug_temporary": getattr(
                self.client, "debug_shape", {}
            ),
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
            raise ConfigEntryAuthFailed(self.last_error) from None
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
            ) from None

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
        result = {device.device_id: device for device in devices}
        self._maybe_schedule_spectrum(result)
        return result

    # -- Light spectrum (website, fully isolated from core) ------

    @staticmethod
    def _spectrum_eligible(device: SeneyeDevice) -> bool:
        """Whether this tank may currently show spectrum at all.

        Model sets: Reef reports PAR/Lux, Home/Pond spectrum
        is Lux only (a PAR reading key on a Home/Pond never
        makes it eligible). A known disconnected / out-of-
        water / stale monitor's spectrum is not current data.
        """
        if (
            device.disconnected is True
            or device.out_of_water is True
            or device.is_stale() is True
        ):
            return False
        if device.type_code in ("1", "2"):  # Home / Pond
            return "lux" in device.readings
        return "par" in device.readings or "lux" in device.readings

    def _prune_spectrum(
        self, devices: dict[str, SeneyeDevice]
    ) -> None:
        """Drop spectrum for tanks no longer eligible.

        Old RGB must not linger when a tank disconnects, goes
        stale, loses its light readings, or leaves the
        account: the sensors/image go unavailable instead of
        showing the last point as current. A point that has
        aged out of the fresh window is dropped the same way.
        """
        if not self.spectrum:
            return
        self.spectrum = {
            device_id: reading
            for device_id, reading in self.spectrum.items()
            if device_id in devices
            and self._spectrum_eligible(devices[device_id])
            and spectrum_is_fresh(reading)
        }

    def _maybe_schedule_spectrum(
        self, devices: dict[str, SeneyeDevice]
    ) -> None:
        """Kick off a background spectrum fetch when one is due.

        Never blocks or fails the core poll: any problem here is
        logged and the spectrum sensors go unavailable.
        """
        try:
            # Clear first, even when no fetch will run: an
            # ineligible tank's old spectrum is not current.
            self._prune_spectrum(devices)
            if not self.spectrum_enabled or self.web_client is None:
                self.spectrum = {}
                return
            if self._spectrum_task is not None and not (
                self._spectrum_task.done()
            ):
                return
            now = datetime.now(timezone.utc)
            if (
                self._spectrum_next_attempt is not None
                and now < self._spectrum_next_attempt
            ):
                return
            # Identity + model only: boards are matched to
            # tanks by name/id, never by value similarity.
            eligible = [
                {
                    "device_id": device.device_id,
                    "name": device.description,
                    "model": device.model,
                    "type_code": device.type_code,
                }
                for device in devices.values()
                if self._spectrum_eligible(device)
            ]
            if not eligible:
                return
            create_task = getattr(self.hass, "async_create_task", None)
            if create_task is None:
                create_task = asyncio.ensure_future
            self._spectrum_task = create_task(
                self._async_update_spectrum(eligible)
            )
        except Exception:  # spectrum must never break core polling
            _LOGGER.warning(
                "Seneye spectrum scheduling failed; readings "
                "are unaffected",
                exc_info=True,
            )

    async def _async_update_spectrum(
        self, eligible: list[dict[str, Any]]
    ) -> None:
        """Fetch spectrum; on any failure, unavailable + backoff."""
        try:
            async with asyncio.timeout(_SPECTRUM_TIMEOUT):
                spectrum = await self.web_client.async_fetch_spectrum(
                    eligible
                )
        except Exception as err:  # SeneyeWebError, timeout, anything
            self._spectrum_failures += 1
            backoff = min(
                _SPECTRUM_INTERVAL
                * (2 ** min(self._spectrum_failures - 1, 4)),
                _SPECTRUM_MAX_BACKOFF,
            )
            self._spectrum_next_attempt = (
                datetime.now(timezone.utc) + backoff
            )
            self.spectrum = {}
            self.spectrum_last_error = self._scrub(
                f"{type(err).__name__}: {err}"
            )
            _LOGGER.warning(
                "Seneye spectrum unavailable (%s); core readings "
                "are unaffected, next try in %.0f min",
                self.spectrum_last_error,
                backoff.total_seconds() / 60,
            )
            self._notify_listeners()
            return
        self._spectrum_failures = 0
        self.spectrum_last_success = datetime.now(timezone.utc)
        for reading in spectrum.values():
            if getattr(reading, "fetched_at", None) is None:
                reading.fetched_at = self.spectrum_last_success
            lux = getattr(reading, "lux_reading", None)
            if lux is not None and lux.fetched_at is None:
                lux.fetched_at = self.spectrum_last_success
        self.spectrum = spectrum
        self.spectrum_last_error = None
        self._spectrum_next_attempt = (
            self.spectrum_last_success + _SPECTRUM_INTERVAL
        )
        _LOGGER.debug(
            "Seneye spectrum ok: %d tank(s)", len(spectrum)
        )
        self._notify_listeners()

    async def async_close(self) -> None:
        """Cancel spectrum work and close the website session."""
        if self._spectrum_task is not None and not (
            self._spectrum_task.done()
        ):
            self._spectrum_task.cancel()
        if self.web_client is not None:
            web_client, self.web_client = self.web_client, None
            await web_client.async_close()




    def _notify_listeners(self) -> None:
        """Tell entities local device state changed after a write."""
        notify = getattr(self, "async_update_listeners", None)
        if callable(notify):
            notify()

    async def async_set_maintenance(
        self, device_id: str, desired: bool
    ) -> MaintenanceState:
        """Turn maintenance on/off, posting only on a real change.

        Seneye has no set-to-value call: the app posts to a toggle
        endpoint and the server flips the state (alerts off until
        turned off or Seneye's maintenance window ends; the
        app/dashboard wording suggests about 3 hours, which is
        unproven here — the reported end time is what counts).
        If the known state already
        matches, nothing is sent.
        """
        async with self._write_lock:
            device = (self.data or {}).get(device_id)
            if device is None:
                raise SeneyeWriteError("Seneye device not found")
            unknown = device.maintenance_active is None
            if device.maintenance_active == desired:
                return MaintenanceState(
                    active=desired, ends=device.maintenance_ends
                )
            result = await self.client.async_toggle_maintenance(device_id)
            if unknown and result.active != desired:
                # State was unknown and the toggle flipped it
                # the wrong way (it was already as desired).
                # The answer told us the truth, so toggle once
                # more to land on the desired state. Only ever
                # from unknown — a known-state mismatch means
                # it changed outside HA and is reported below.
                result = await self.client.async_toggle_maintenance(
                    device_id
                )
            device.maintenance_active = result.active
            device.maintenance_ends = result.ends
            self._notify_listeners()
            if result.active != desired:
                # State moved under us (app/dashboard). Report the
                # truth instead of posting again and flipping back.
                raise SeneyeWriteError(
                    "Seneye maintenance is now "
                    + ("on" if result.active else "off")
                    + "; it changed outside Home Assistant"
                )
            return result

    async def async_activate_slide(
        self, device_id: str, code: str
    ) -> SlideActivation:
        """Activate a slide, then mirror the app's local update."""
        async with self._write_lock:
            device = (self.data or {}).get(device_id)
            if device is None:
                raise SeneyeWriteError("Seneye device not found")
            result = await self.client.async_activate_slide(
                device_id, code
            )
            if result.slide_serial:
                device.slide_serial = result.slide_serial
            if result.slide_expires is not None:
                device.slide_expires = result.slide_expires
                device.slide_days_left_reported = None
            device.wrong_slide = False
            self._notify_listeners()
            return result
