"""Data update coordinator for Seneye.

One primary device-list GET per poll, shared by every entity and
every tank on the account; supplemental routes only fill fields
the primary list did not report (see api.py). Readings only
change every 30 minutes on the device and the API is
rate-limited, so the default poll is 5 minutes.

Debugging: Configure -> Readings -> Debug logger captures
recent polls (redacted) into the diagnostics download; HA's
own debug logging also works and every poll logs one summary
line. The account email and password never appear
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
    SeneyeConnectionError,
    SeneyeDevice,
    SeneyeError,
    SeneyeWriteError,
    SlideActivation,
    scrub_secrets,
)
from .debug_logger import DebugLogger
from .ranges import seed_range_tweaks
from .const import (
    CONF_EMAIL,
    CONF_PASSWORD,
    DOMAIN,
    entry_identity,
    device_owner_entry_ids,
    device_registry_entries,
    parse_device_identifier,
    call_in_loop_threadsafe,
    loop_defer_needed,
    schedule_background_task,
)
from .web import (
    SeneyeWebAuthError,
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



def _spectrum_snapshot(reading: Any) -> dict[str, Any]:
    """Current raw B/G/R for diagnostics, logger on or off.

    Values exactly as Seneye reported them (percent), with
    the widget they rode in on and when they were measured:
    the lights-off 100% red/green question is answered from
    diagnostics alone, no debug capture needed.
    """
    lux = getattr(reading, "lux_reading", None)
    return {
        "source": getattr(reading, "source", None),
        "red_percent": getattr(reading, "red", None),
        "green_percent": getattr(reading, "green", None),
        "blue_percent": getattr(reading, "blue", None),
        "source_value": getattr(reading, "source_value", None),
        "measured_at": (
            reading.measured_at.isoformat()
            if getattr(reading, "measured_at", None) is not None
            else None
        ),
        "fetched_at": (
            reading.fetched_at.isoformat()
            if getattr(reading, "fetched_at", None) is not None
            else None
        ),
        "values_unchanged_since": (
            reading.values_unchanged_since.isoformat()
            if getattr(reading, "values_unchanged_since", None)
            is not None
            else None
        ),
        "kelvin_colour": getattr(reading, "kelvin_colour", None),
        "kelvin_measured_at": (
            reading.kelvin_measured_at.isoformat()
            if getattr(reading, "kelvin_measured_at", None)
            is not None
            else None
        ),
        "lux_reading": (
            _spectrum_snapshot(lux) if lux is not None else None
        ),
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
        debug_logger_enabled: bool = False,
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
        # Last maintenance state established by a landed
        # toggle, per device: (active, ends, source) where
        # source is "reported" (toggle answer carried it),
        # "flipped" (accepted toggle flipped the known
        # state) or "assumed" (accepted toggle from an
        # unreported state, shown as requested). Polls
        # whose payload carries no maintenance fields
        # (reporter's v1 account, 2027-01-02) keep this
        # instead of wiping the switch back to unknown;
        # a poll that does report maintenance is truth
        # and replaces it.
        self._maintenance_local: dict[
            str, tuple[bool, Any, str]] = {}
        self.last_maintenance_source: str | None = None
        # Tweaked graph range line values, (device_id, line_key)
        # -> canonical value. See ranges.py; empty = preset
        # values. The number entities' restore-state fills
        # this in on setup, so tweaks survive restarts.
        self.range_values: dict[tuple[str, str], float] = {}
        # Stored range_tweaks from an older entry are
        # honoured as the seed; number restore-state (newer
        # tweaks) overwrites them during platform setup.
        seed_range_tweaks(self, entry.options)
        # Light spectrum from the seneye.me website (web.py).
        # device_id -> latest reading; empty when off/unavailable.
        self.spectrum_enabled = spectrum_enabled
        self.web_client = web_client
        self.spectrum: dict[str, SpectrumReading] = {}
        self.spectrum_last_success: datetime | None = None
        self.spectrum_last_error: str | None = None
        # Eligible tanks the last website fetch could not
        # match to a board by identity (partial assignment):
        # their spectrum is unavailable with this reason,
        # never guessed from another tank's board.
        self.spectrum_unassigned: int = 0
        self.spectrum_boards: int = 0
        self._spectrum_failures = 0
        self._spectrum_next_attempt: datetime | None = None
        self._spectrum_task: asyncio.Task | None = None
        self._spectrum_scheduled = False
        self._closed = False
        self._reauth_started = False
        # Missing-tank tracking: device_id -> consecutive
        # successful polls it was absent from. Logged after
        # two in a row; registry entities are never removed
        # here (see _cleanup_removed_devices).
        self._missing_device_polls: dict[str, int] = {}
        # Options snapshot for reload-only-when-needed.
        self.options_snapshot: dict[str, Any] = dict(entry.options)
        # Data snapshot (account email/password) for the same
        # listener: a reauth/reconfigure password change on a
        # loaded entry must reload, or the running clients
        # keep polling with the old password forever. Held
        # in memory only, like the clients' own copies.
        self.data_snapshot: dict[str, Any] = dict(entry.data)
        # Built-in debug logger (Configure -> Readings).
        self.debug_logger = DebugLogger(
            entry.data.get(CONF_EMAIL),
            entry.data.get(CONF_PASSWORD),
            enabled=debug_logger_enabled,
        )
        self.apply_debug_logger(debug_logger_enabled)

    @property
    def consecutive_failures(self) -> int:
        return self._consecutive_failures

    def _scrub(self, text: str) -> str:
        return scrub_secrets(
            text,
            self.entry.data.get(CONF_EMAIL),
            self.entry.data.get(CONF_PASSWORD),
        )

    def apply_debug_logger(self, enabled: bool) -> None:
        """Apply the Configure toggle live, no reload.

        Capture flags on both clients plus the integration
        logger at debug while on. Turning off keeps the
        captured entries for the diagnostics download.
        """
        self.debug_logger.set_enabled(enabled)
        self.client.debug_capture_enabled = bool(enabled)
        if self.web_client is not None:
            self.web_client.debug_capture_enabled = bool(enabled)
        logging.getLogger("custom_components.seneye").setLevel(
            logging.DEBUG if enabled else logging.NOTSET
        )
        if enabled:
            # Spectrum normally fetches every 30 minutes;
            # make the next poll fetch it so a two-poll
            # capture includes the raw board/widget answers.
            self._spectrum_next_attempt = None
            if self.data:
                self._maybe_schedule_spectrum(self.data)

    def _record_debug(self, entry: dict[str, Any]) -> None:
        try:
            self.debug_logger.record(entry)
        except Exception:  # capture must never break polling
            _LOGGER.debug(
                "Seneye debug capture skipped", exc_info=True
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
                "last_write_auth": getattr(
                    self.client, "last_write_auth", None),
                "last_write_method": getattr(
                    self.client, "last_write_method", None),
                "last_write_status": getattr(
                    self.client, "last_write_status", None),
                "last_write_attempts": list(getattr(
                    self.client, "last_write_attempts", []) or []),
                "last_write_payload_keys": list(getattr(
                    self.client, "last_write_payload_keys", [])
                    or []),
                "last_maintenance_source": getattr(
                    self, "last_maintenance_source", None),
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
                "boards_found": self.spectrum_boards,
                "unassigned_tanks": self.spectrum_unassigned,
                # Which widget each tank's spectrum came from:
                # PAR curve only ever from the PAR widget,
                # Lux curve only from the LUX widget.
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
                # Current raw B/G/R per tank (no ids/names),
                # always present, debug logger on or off.
                "current": [
                    _spectrum_snapshot(reading)
                    for reading in self.spectrum.values()
                ],
            },
            "debug_logger": self.debug_logger.snapshot(),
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
            # Back the poll interval off too (the client also
            # refuses to re-present the same credentials for a
            # growing window): re-presenting a rejected login
            # every poll risks locking the account.
            self._consecutive_failures += 1
            backoff = min(
                max(self._base_interval_minutes, 5)
                * (2 ** min(self._consecutive_failures - 1, 4)),
                max(self._base_interval_minutes, _MAX_BACKOFF_MINUTES),
            )
            self.update_interval = timedelta(minutes=backoff)
            self.last_error_type = type(err).__name__
            self.last_error = self._scrub(str(err))
            self._record_debug({
                "type": "poll_error",
                "attempted_at": self.last_attempt_time.isoformat(),
                "endpoint": self.client.endpoint,
                "auth_method": self.client.auth_method,
                "error_type": self.last_error_type,
                "error": self.last_error,
                "raw_payloads": list(
                    getattr(self.client, "debug_payloads", [])
                ),
            })
            self._start_reauth("API")
            raise ConfigEntryAuthFailed(self.last_error) from None
        except SeneyeError as err:
            self._consecutive_failures += 1
            backoff = min(
                self._base_interval_minutes
                * (2 ** min(max(self._consecutive_failures - 1, 0), 4)),
                max(self._base_interval_minutes, _MAX_BACKOFF_MINUTES),
            )
            self.update_interval = timedelta(minutes=backoff)
            self.last_error_type = type(err).__name__
            self.last_error = self._scrub(str(err))
            self._record_debug({
                "type": "poll_error",
                "attempted_at": self.last_attempt_time.isoformat(),
                "endpoint": self.client.endpoint,
                "auth_method": self.client.auth_method,
                "error_type": self.last_error_type,
                "error": self.last_error,
                "raw_payloads": list(
                    getattr(self.client, "debug_payloads", [])
                ),
            })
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
        # Maintenance: a poll reporting it is truth; a
        # poll carrying no maintenance fields keeps the
        # state a landed toggle established (see
        # _maintenance_local) instead of unknown.
        for device in devices:
            local = getattr(
                self, "_maintenance_local", {}).get(
                    device.device_id)
            if device.maintenance_active is not None:
                self._maintenance_local.pop(
                    device.device_id, None)
            elif local is not None:
                active, ends, _source = local
                if ends is not None and ends <= datetime.now(
                        timezone.utc):
                    # Reported window has ended.
                    self._maintenance_local.pop(
                        device.device_id, None)
                else:
                    device.maintenance_active = active
                    device.maintenance_ends = ends
        result = {device.device_id: device for device in devices}
        self._record_debug({
            "type": "poll",
            "attempted_at": self.last_attempt_time.isoformat(),
            "endpoint": self.client.endpoint,
            "auth_method": self.client.auth_method,
            "connection_method": self.client.connection_method,
            "raw_payloads": list(
                getattr(self.client, "debug_payloads", [])
            ),
            "devices": [
                _device_snapshot(device) for device in devices
            ],
            "spectrum_current": [
                _spectrum_snapshot(reading)
                for reading in self.spectrum.values()
            ],
        })
        self._reauth_started = False
        self._cleanup_removed_devices(result)
        self._maybe_schedule_spectrum(result)
        return result

    def _start_reauth(self, reason: str) -> None:
        """Ask HA for a reauth flow once until a poll succeeds."""
        if loop_defer_needed(self.hass):
            call_in_loop_threadsafe(
                self.hass, self._start_reauth, reason
            )
            return
        if self._reauth_started:
            return
        self._reauth_started = True
        _LOGGER.warning(
            "Seneye %s rejected the account login; "
            "re-authentication needed", reason,
        )
        start = getattr(self.entry, "async_start_reauth", None)
        if callable(start):
            try:
                start(self.hass)
            except Exception:
                _LOGGER.debug(
                    "Could not start Seneye reauth", exc_info=True
                )

    def _cleanup_removed_devices(
        self, current: dict[str, SeneyeDevice]
    ) -> None:
        """Track tanks missing from the account; never delete.

        Registry devices/entities are never removed here: a
        partial/glitch account list (or a tank briefly
        missing from Seneye's answer) must not delete a live
        tank's entities, entity_ids and customizations and
        leave dashboards unavailable. A tank that really
        left the account stays visible/unavailable until the
        user deletes its device in Home Assistant
        (async_remove_config_entry_device allows that once
        the tank is no longer reported). After two
        consecutive successful polls without the tank this
        logs once so the reason is findable.
        """
        try:
            from homeassistant.helpers import device_registry as dr

            registry = dr.async_get(self.hass)
            identity = entry_identity(self.entry)
            for device_entry in device_registry_entries(
                dr, registry, self.entry.entry_id
            ):
                identifiers = getattr(
                    device_entry, "identifiers", set()
                ) or set()
                # Exact device component only (const.py
                # encoding): a loose identity prefix would
                # claim another entry's tank, and a device
                # "1" prefix would claim device "1_x".
                seneye_ids = [
                    parsed[1]
                    for ident in identifiers
                    if len(ident) == 2
                    and ident[0] == DOMAIN
                    for parsed in [
                        parse_device_identifier(
                            ident[1], identity
                        )
                    ]
                    if parsed is not None
                ]
                if not seneye_ids:
                    continue
                owners = device_owner_entry_ids(device_entry)
                if owners and (
                    self.entry.entry_id not in owners
                ):
                    continue
                for seneye_id in seneye_ids:
                    if seneye_id in current:
                        self._missing_device_polls.pop(
                            seneye_id, None
                        )
                        continue
                    count = (
                        self._missing_device_polls.get(seneye_id, 0)
                        + 1
                    )
                    self._missing_device_polls[seneye_id] = count
                    self.spectrum.pop(seneye_id, None)
                    if count == 2:
                        _LOGGER.warning(
                            "Seneye tank %s has been missing "
                            "from the account for two polls; "
                            "its entities stay unavailable and "
                            "are not deleted. Delete its "
                            "device in Home Assistant if the "
                            "tank was removed from Seneye",
                            seneye_id,
                        )
        except Exception:
            _LOGGER.debug(
                "Seneye missing-tank check skipped",
                exc_info=True,
            )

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
            if self._spectrum_scheduled or (
                self._spectrum_task is not None
                and not self._spectrum_task.done()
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
            # Task creation is loop-only in HA; this can be
            # reached off-loop (options/debug toggle), so hop.
            self._spectrum_scheduled = True

            def _created(task) -> None:
                self._spectrum_scheduled = False
                self._spectrum_task = task
                if self._closed and not task.done():
                    task.cancel()

            try:
                schedule_background_task(
                    self.hass,
                    lambda: self._async_update_spectrum(eligible),
                    on_created=_created,
                    entry=self.entry,
                    name="seneye spectrum",
                )
            except Exception:
                self._spectrum_scheduled = False
                raise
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
            if isinstance(err, SeneyeWebAuthError):
                # Website login rejected even after one
                # re-login. Do NOT start reauth from the
                # website alone (v0.5.50 reporter): it can
                # reject transiently while the API poll with
                # the same login keeps succeeding, and the
                # reauth then succeeds with the same password
                # for no reason. Spectrum backs off below;
                # a genuinely wrong password fails the API
                # poll too, and that path starts reauth.
                pass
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
            self.spectrum_unassigned = len(eligible)
            assignment = getattr(
                self.web_client, "last_assignment", None
            ) or {}
            self.spectrum_boards = int(
                assignment.get("boards") or 0
            )
            self.spectrum_last_error = self._scrub(
                f"{type(err).__name__}: {err}"
            )
            _LOGGER.warning(
                "Seneye spectrum unavailable (%s); core readings "
                "are unaffected, next try in %.0f min",
                self.spectrum_last_error,
                backoff.total_seconds() / 60,
            )
            self._record_debug({
                "type": "spectrum_error",
                "error": self.spectrum_last_error,
                "boards_found": self.spectrum_boards,
                "raw_payloads": list(
                    getattr(
                        self.web_client, "debug_payloads", []
                    )
                ) if self.web_client is not None else [],
                "devices": [
                    _device_snapshot(device)
                    for device in (self.data or {}).values()
                ],
            })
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
        # Unchanged-values tracking: same fingerprint as
        # last fetch keeps the original first-seen time.
        def _fp(r):
            return (r.red, r.green, r.blue, r.source,
                    r.source_value)
        for dev_id, reading in spectrum.items():
            prev = self.spectrum.get(dev_id)
            pairs = [(reading, prev)]
            if reading.lux_reading is not None:
                pairs.append((reading.lux_reading,
                              prev.lux_reading if prev else None))
            for cur, old in pairs:
                if old is not None and _fp(old) == _fp(cur) \
                        and old.values_unchanged_since:
                    cur.values_unchanged_since = (
                        old.values_unchanged_since)
                elif cur.values_unchanged_since is None:
                    cur.values_unchanged_since = (
                        cur.fetched_at
                        or self.spectrum_last_success)
        self.spectrum = spectrum
        self.spectrum_last_error = None
        eligible_ids = {
            str(item.get("device_id") or "") for item in eligible
        }
        self.spectrum_unassigned = len(
            eligible_ids - set(spectrum)
        )
        assignment = getattr(
            self.web_client, "last_assignment", None
        ) or {}
        self.spectrum_boards = int(assignment.get("boards") or 0)
        if self.spectrum_unassigned:
            _LOGGER.warning(
                "Seneye spectrum matched %d of %d tank(s) by "
                "board identity; the rest stay unavailable "
                "rather than guessed",
                len(spectrum),
                len(eligible_ids),
            )
        self._spectrum_next_attempt = (
            self.spectrum_last_success + _SPECTRUM_INTERVAL
        )
        _LOGGER.debug(
            "Seneye spectrum ok: %d tank(s)", len(spectrum)
        )
        self._record_debug({
            "type": "spectrum",
            "fetched_at": self.spectrum_last_success.isoformat(),
            "boards_found": self.spectrum_boards,
            "unassigned_tanks": self.spectrum_unassigned,
            "raw_payloads": list(
                getattr(self.web_client, "debug_payloads", [])
            ) if self.web_client is not None else [],
            "spectrum_current": [
                _spectrum_snapshot(reading)
                for reading in spectrum.values()
            ],
            "devices": [
                _device_snapshot(device)
                for device in (self.data or {}).values()
            ],
        })
        self._notify_listeners()

    def spectrum_status(self, device_id: str) -> str:
        """Plain reason for this tank's spectrum state.

        Shown on the spectrum sensors and the dashboard so a
        missing curve says why instead of silently vanishing.
        """
        if not self.spectrum_enabled:
            return (
                "RAW Spectrum is off in Configure -> "
                "Readings"
            )
        reading = self.spectrum.get(device_id)
        if reading is not None and spectrum_is_fresh(reading):
            return "ok"
        if reading is not None:
            return (
                "last spectrum point is stale or undated; "
                "waiting for a fresh seneye.me point"
            )
        if self.spectrum_last_error:
            return self.spectrum_last_error
        if self.spectrum_unassigned:
            # Unassigned is account-wide: do not claim this
            # specific tank was the unmatched one.
            return (
                "could not match every tank to a seneye.me "
                "dashboard board by tank name or device id; "
                "this tank has no spectrum point attributed "
                "to it, and spectrum is left unattributed "
                "rather than guessed onto the wrong tank"
            )
        if self.spectrum_last_success is None:
            return "waiting for the first seneye.me fetch"
        return "no spectrum point for this tank yet"

    async def async_close(self) -> None:
        """Single close path: cancel+await spectrum, close web.

        Idempotent: unload, setup-failure cleanup and entry
        removal may all reach here; only the first does work.
        The spectrum task is awaited after cancelling so no
        website request outlives the entry.
        """
        if self._closed:
            return
        self._closed = True
        self._spectrum_scheduled = False
        task, self._spectrum_task = self._spectrum_task, None
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            except Exception:
                _LOGGER.debug(
                    "Seneye spectrum task ended with an error "
                    "during close", exc_info=True,
                )
        if self.web_client is not None:
            web_client, self.web_client = self.web_client, None
            await web_client.async_close()




    def _notify_listeners(self) -> None:
        """Tell entities local device state changed after a write."""
        notify = getattr(self, "async_update_listeners", None)
        if callable(notify):
            notify()

    async def _async_refresh_after_write(self) -> bool:
        """Poll once after a write; True if fresh data landed.

        A failed refresh never turns a server-accepted write
        into a fake success or a fake failure: callers keep
        the server's answer and say it is unverified.
        """
        # async_refresh polls now. The debounced request
        # variant (10s cooldown) must not be used here: the pre-toggle poll would
        # make the verification poll after the toggle a no-op
        # that still reads last_update_success True.
        refresh = getattr(self, "async_refresh", None)
        if not callable(refresh):
            return False
        try:
            await refresh()
        except Exception:
            _LOGGER.debug(
                "Seneye refresh after write failed", exc_info=True
            )
            return False
        return bool(getattr(self, "last_update_success", True))

    def _apply_maintenance(
        self, device_id: str, result: MaintenanceState
    ) -> SeneyeDevice | None:
        """Apply a toggle answer to the *current* device object.

        A poll during the POST may have replaced the device
        object; writing to the stale one would lose the
        update and show the old state.
        """
        if result.active is not None:
            source = (
                "reported" if getattr(result, "reported", True)
                else getattr(
                    self, "last_maintenance_source", None)
                or "assumed")
            self.last_maintenance_source = source
            if not hasattr(self, "_maintenance_local"):
                self._maintenance_local = {}
            self._maintenance_local[device_id] = (
                result.active, result.ends, source)
        device = (self.data or {}).get(device_id)
        if device is not None:
            device.maintenance_active = result.active
            device.maintenance_ends = result.ends
            self._notify_listeners()
        return device

    async def _async_recover_maintenance(
        self, device_id: str, desired: bool, err: SeneyeError
    ) -> MaintenanceState:
        """Recover after a toggle that may have landed.

        The POST was accepted without reporting the new
        state, or the connection dropped after it was sent:
        either way the server may already have flipped, so
        the previously known state is stale and must never
        be kept as if current. Refresh once: a poll that
        reports a known state is the truth (success only
        when it is the desired state). If the refresh
        fails, or its payload reports no maintenance state,
        mark the state unknown and say it is unverified.
        """
        if await self._async_refresh_after_write():
            current = (self.data or {}).get(device_id)
            if (
                current is not None
                and current.maintenance_active is not None
            ):
                self._notify_listeners()
                if current.maintenance_active == desired:
                    return MaintenanceState(
                        active=desired,
                        ends=current.maintenance_ends,
                    )
                raise SeneyeWriteError(
                    "Seneye maintenance is now "
                    + (
                        "on"
                        if current.maintenance_active
                        else "off"
                    )
                    + "; the change could not be confirmed: "
                    + str(err)
                ) from None
        getattr(self, "_maintenance_local", {}).pop(
            device_id, None)
        current = (self.data or {}).get(device_id)
        if current is not None:
            current.maintenance_active = None
            current.maintenance_ends = None
            self._notify_listeners()
        raise SeneyeWriteError(
            "Seneye maintenance change is unverified: it may "
            "have landed, but the recovery refresh could not "
            "confirm the state, so it is now unknown; check "
            "the next poll: " + str(err)
        ) from None

    async def _async_toggle_maintenance_once(
        self,
        device_id: str,
        desired: bool,
        *,
        previous_active: bool | None = None,
    ) -> MaintenanceState:
        """One toggle, with may-have-landed recovery.

        An HTTP rejection means Seneye answered and did not
        accept the change (the previous known state, when
        given, is still reported). An accepted (2xx) answer
        with no state DID land -- reporter diagnostics
        2027-01-02, v1 basic HTTP 200, poll payload with
        no maintenance fields -- so the shown state is
        derived, not failed: flipped from the known state
        when there is one, else the requested state, and
        labelled flipped/assumed in diagnostics. A
        connection error after the toggle was sent may or
        may not have landed: recover by refresh instead
        of keeping the old known state.
        """
        def accepted_no_state(ends=None):
            if previous_active is not None:
                self.last_maintenance_source = "flipped"
                active = not previous_active
            else:
                self.last_maintenance_source = "assumed"
                active = desired
            if active and ends is None:
                # App default: 180 minutes (reporter
                # 2027-01-02 screenshot), so the shown state
                # expires instead of staying on forever.
                ends = datetime.now(timezone.utc) + timedelta(
                    minutes=180)
            return MaintenanceState(
                active=active, ends=ends, reported=False)

        try:
            result = await self.client.async_toggle_maintenance(
                device_id
            )
            if result.active is None:
                return accepted_no_state(result.ends)
            self.last_maintenance_source = "reported"
            return result
        except SeneyeConnectionError as err:
            # The locally kept state is stale now; a
            # recovery poll must not reapply it as truth.
            getattr(self, "_maintenance_local", {}).pop(
                device_id, None)
            return await self._async_recover_maintenance(
                device_id, desired, err
            )
        except SeneyeWriteError as err:
            if err.status in (401, 403):
                # No reauth from a write rejection alone
                # (reporter, 2027-01-01): the refresh right
                # before this toggle just polled fine with
                # the same login, and the client already
                # tried every login form, so asking for the
                # password again only loops -- reauth
                # succeeds with the same password and the
                # next maintenance press fails the same way.
                # A genuinely wrong password fails the API
                # poll, and that path starts reauth.
                raise
            if err.status in (200, 201, 204):
                # Accepted, but no state in the answer:
                # landed, derive as above.
                return accepted_no_state()
            if previous_active is not None:
                raise SeneyeWriteError(
                    "Seneye maintenance is now "
                    + ("on" if previous_active else "off")
                    + "; the correcting toggle failed: "
                    + str(err)
                ) from None
            raise

    async def async_set_maintenance(
        self, device_id: str, desired: bool
    ) -> MaintenanceState:
        """Turn maintenance on/off, verified, never fake.

        Seneye has no set-to-value call: the app posts to a
        toggle endpoint and the server flips the state. The
        current state is refreshed first: if that refresh
        fails, nothing is toggled and nothing is claimed —
        the cached state may be stale and the server may
        already be at the desired state, so a blind toggle
        could flip it the wrong way. The toggle answer is
        applied to current data, then a follow-up poll
        verifies it when the payload reports maintenance.
        A toggle that may have landed without reporting its
        state is recovered by refresh, or marked unknown.
        """
        async with self._write_lock:
            if (self.data or {}).get(device_id) is None:
                raise SeneyeWriteError("Seneye device not found")
            refreshed = await self._async_refresh_after_write()
            device = (self.data or {}).get(device_id)
            if device is None:
                raise SeneyeWriteError("Seneye device not found")
            unknown = device.maintenance_active is None
            if not refreshed:
                # The refresh that would prove the cached
                # state is current failed. Whether the cache
                # matches desired, differs, or is unknown,
                # the server may already be at the desired
                # state: success would be a verified-looking
                # no-op built on stale data, and toggling
                # blind could flip it the wrong way. Say it
                # is unverified and change nothing.
                raise SeneyeWriteError(
                    "Seneye maintenance may already be "
                    + ("on" if desired else "off")
                    + ", but the refresh before the change "
                    "failed, so the current state is "
                    "unverified; nothing was changed"
                )
            if device.maintenance_active == desired:
                return MaintenanceState(
                    active=desired, ends=device.maintenance_ends
                )
            result = await self._async_toggle_maintenance_once(
                device_id, desired,
                previous_active=device.maintenance_active,
            )
            if unknown and result.active != desired:
                # State was unknown and the toggle flipped it
                # the wrong way. The answer told us the truth,
                # so toggle once more. If that second toggle
                # fails, the first answer is still the truth:
                # apply it and report it, never leave stale
                # unknown state behind a bare error.
                self._apply_maintenance(device_id, result)
                # A rejected correcting toggle keeps the
                # first answer as the truth; one that may
                # have landed is recovered by refresh (or
                # marked unknown) inside the helper, never
                # reported as the now-stale first state.
                result = await self._async_toggle_maintenance_once(
                    device_id,
                    desired,
                    previous_active=result.active,
                )
            self._apply_maintenance(device_id, result)
            if result.active != desired:
                raise SeneyeWriteError(
                    "Seneye maintenance is now "
                    + ("on" if result.active else "off")
                    + "; it changed outside Home Assistant"
                )
            # Verify by poll when the payload reports it. A
            # poll that reports a different known state is
            # the truth and is reported, not hidden.
            if await self._async_refresh_after_write():
                current = (self.data or {}).get(device_id)
                if (
                    current is not None
                    and current.maintenance_active is not None
                    and current.maintenance_active != desired
                ):
                    self._notify_listeners()
                    raise SeneyeWriteError(
                        "Seneye maintenance is now "
                        + (
                            "on"
                            if current.maintenance_active
                            else "off"
                        )
                        + "; the follow-up poll did not confirm "
                        "the change"
                    )
                if current is not None and (
                    current.maintenance_active is None
                ):
                    # Payload carries no maintenance state:
                    # keep the server toggle answer applied
                    # to current data, labelled unverified
                    # in the log, not faked as poll-proven.
                    self._apply_maintenance(device_id, result)
                    _LOGGER.debug(
                        "Seneye maintenance toggle accepted; "
                        "poll payload does not report "
                        "maintenance, so it is unverified"
                    )
            return result

    async def async_activate_slide(
        self, device_id: str, code: str
    ) -> SlideActivation:
        """Activate a slide, confirmed by a follow-up poll.

        Accepted-but-unconfirmed is said plainly (result.
        confirmed is None + log), never presented as proven.
        A 406 (already registered) or a timeout/connection
        error after the POST may mean an earlier attempt
        actually landed: refresh and check the real slide
        before failing the user.
        """
        async with self._write_lock:
            if (self.data or {}).get(device_id) is None:
                raise SeneyeWriteError("Seneye device not found")
            try:
                result = await self.client.async_activate_slide(
                    device_id, code
                )
            except SeneyeError as err:
                if (
                    isinstance(err, SeneyeWriteError)
                    and err.status in (401, 403)
                ):
                    # Same rule as maintenance: no reauth
                    # from a write rejection alone while
                    # polling works with the same login.
                    raise
                recoverable = (
                    isinstance(err, SeneyeWriteError)
                    and err.status == 406
                ) or not isinstance(err, SeneyeWriteError)
                if recoverable and await (
                    self._async_refresh_after_write()
                ):
                    current = (self.data or {}).get(device_id)
                    # Confirmation is the serial only: a good
                    # unexpired slide already fitted (wrong_
                    # slide False) is not proof this code's
                    # slide activated — it may be the old one.
                    if current is not None and (
                        current.slide_serial == code.strip()
                    ):
                        _LOGGER.info(
                            "Seneye slide already active on "
                            "the follow-up poll; treating the "
                            "activation as done"
                        )
                        return SlideActivation(
                            slide_serial=current.slide_serial,
                            slide_expires=current.slide_expires,
                            confirmed=True,
                        )
                raise
            # Apply to current data (a poll may have replaced
            # the device object during the POST).
            device = (self.data or {}).get(device_id)
            if device is not None:
                if result.slide_serial:
                    device.slide_serial = result.slide_serial
                if result.slide_expires is not None:
                    device.slide_expires = result.slide_expires
                    device.slide_days_left_reported = None
                # Do not fake wrong_slide=False: only a poll
                # (or the server answer) proves the slide.
                self._notify_listeners()
            if await self._async_refresh_after_write():
                current = (self.data or {}).get(device_id)
                # Serial match only (the submitted code, or
                # the serial Seneye's answer returned). An
                # accepted answer with no serial plus a good
                # slide on the poll confirms nothing: that
                # good slide may be the old one.
                if current is not None and (
                    current.slide_serial == code.strip()
                    or (
                        result.slide_serial
                        and current.slide_serial
                        == result.slide_serial
                    )
                ):
                    result.confirmed = True
                    result.slide_serial = (
                        current.slide_serial or result.slide_serial
                    )
                    result.slide_expires = (
                        current.slide_expires
                        or result.slide_expires
                    )
                    return result
                _LOGGER.warning(
                    "Seneye accepted the slide activation but "
                    "the follow-up poll does not show the new "
                    "slide yet; not confirmed"
                )
            else:
                _LOGGER.warning(
                    "Seneye accepted the slide activation; "
                    "confirmation poll failed, so it is "
                    "unverified"
                )
            result.confirmed = None
            return result
