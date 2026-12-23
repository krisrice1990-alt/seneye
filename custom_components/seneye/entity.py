"""Shared entity base for Seneye platforms."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

import logging

from .api import SLIDE_READINGS, SeneyeDevice
from .const import (
    DOMAIN,
    device_identifier,
    entity_unique_id,
    entry_identity,
)

_LOGGER = logging.getLogger(__name__)
from .coordinator import SeneyeCoordinator


def current_model_allows(
    type_code: str | None,
    key: str | None = None,
    *,
    distinct_lux: bool = False,
) -> bool:
    """Whether the tank's *current* model has metric ``key``.

    Entities are created from the model known at creation,
    which may be unknown (the full standard set) or may
    change on a later poll. Creation-time filtering alone
    leaks then: a Light sensor created while the type was
    unknown stayed available on a tank now known to be a
    Reef, and PAR / distinct-Lux entities leaked onto a
    Home/Pond. Availability therefore re-checks the current
    type every poll: Reef has no Light; Home/Pond have no
    PAR, no PUR, and no distinct Lux spectrum (their Lux
    spectrum is the primary one) — even if a foreign
    payload or a stale spectrum point carries the data.
    Lux/Kelvin on Home/Pond are not gated here: they count
    when actually reported, which the reading-presence
    check in the sensor already enforces. Unknown type =
    no filter, as at creation.
    """
    if type_code == "3":  # Reef
        return key != "light"
    if type_code in ("1", "2"):  # Home / Pond
        if distinct_lux:
            return False
        return key not in ("par", "pur") and not (
            key or ""
        ).startswith("lux_light_")
    return True


def reading_is_available(
    device: SeneyeDevice | None, key: str | None
) -> bool:
    """Whether a reading is currently available on this tank.

    One rule for the reading sensor and everything tied to
    it (user-limit line sensors and number settings follow
    their reading, per the README): reported with a current
    value, a metric this model actually has, monitor not
    known disconnected/out of water, and for slide readings
    (pH/NH3) no known slide problem or stale experiment.
    Poll success and tank presence are the caller's
    super().available check. A missing key (no reading
    tied) follows the tank alone.
    """
    if device is None:
        return False
    if key is None:
        return True
    reading = device.readings.get(key)
    if reading is None or reading.curr is None:
        return False
    if not current_model_allows(device.type_code, key):
        return False
    # A known disconnected / out-of-water monitor's payload
    # is its last values, not live data. Only a known
    # problem blocks: an unreported flag is unknown on its
    # own entity, and the reported reading is still real.
    if device.disconnected is True or device.out_of_water is True:
        return False
    # Issue #1: last_experiment is the slide experiment
    # time. When the slide expires it stops advancing, but
    # a successful poll still carries current non-slide
    # values, so only slide readings gate on a known slide
    # problem / stale experiment.
    if key in SLIDE_READINGS and (
        device.slide_problem() is True
        or device.is_stale() is True
    ):
        return False
    return True


class SeneyeEntity(CoordinatorEntity[SeneyeCoordinator]):
    """Base entity tied to one Seneye device (one tank)."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: SeneyeCoordinator,
        entry: ConfigEntry,
        device_id: str,
        key: str,
    ) -> None:
        super().__init__(coordinator)
        self._device_id = device_id
        identity = entry_identity(entry)
        self._attr_unique_id = entity_unique_id(
            identity, device_id, key
        )
        device = (coordinator.data or {}).get(device_id)
        self._attr_device_info = DeviceInfo(
            identifiers={
                (DOMAIN, device_identifier(identity, device_id))
            },
            name=device.description if device else "Seneye",
            manufacturer="Seneye",
            model=device.model if device else "Seneye",
        )

    @property
    def device(self) -> SeneyeDevice | None:
        if not self.coordinator.data:
            return None
        return self.coordinator.data.get(self._device_id)

    @property
    def available(self) -> bool:
        return super().available and self.device is not None


def async_add_discovered_entities(
    entry: ConfigEntry,
    coordinator: SeneyeCoordinator,
    async_add_entities: AddEntitiesCallback,
    build_entities,
) -> None:
    """Add entities now and whenever a new tank/reading appears.

    ``build_entities(device)`` returns entities for one device; each
    entity's unique_id decides whether it is new. A tank added to the
    Seneye account shows up on the next poll without a reload.
    """
    known: set[str] = set()

    @callback
    def _add_new() -> None:
        new_entities = []
        for device in (coordinator.data or {}).values():
            try:
                built = build_entities(device)
            except Exception:  # one tank must not block the rest
                _LOGGER.warning(
                    "Seneye entity build failed for one tank; "
                    "other tanks unaffected",
                    exc_info=True,
                )
                continue
            for entity in built:
                # Dedupe within the batch too: known is only
                # updated after a successful add.
                if entity.unique_id not in known and all(
                    entity.unique_id != other.unique_id
                    for other in new_entities
                ):
                    new_entities.append(entity)
        if not new_entities:
            return
        try:
            async_add_entities(new_entities)
        except Exception:
            # Not marked known: the next coordinator update
            # retries instead of the entities being lost
            # until a reload.
            _LOGGER.warning(
                "Seneye entity add failed; will retry on the "
                "next poll",
                exc_info=True,
            )
            return
        # Mark known only after a successful add.
        known.update(entity.unique_id for entity in new_entities)

    _add_new()
    entry.async_on_unload(coordinator.async_add_listener(_add_new))
