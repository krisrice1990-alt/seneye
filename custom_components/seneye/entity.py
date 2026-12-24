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
    RANGE_LINE_KEYS,
    device_identifier,
    entity_unique_id,
    entry_identity,
    parse_entity_unique_id_any,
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
    type every poll: Reef has no Light and no distinct Lux
    spectrum (its primary spectrum is PAR and both widgets
    report the same B/G/R percentages, so the duplicate Lux
    set is not created and stale registry entries for it are
    removed at setup); Home/Pond have no
    PAR, no PUR, and no distinct Lux spectrum (their Lux
    spectrum is the primary one) — even if a foreign
    payload or a stale spectrum point carries the data.
    Lux/Kelvin on Home/Pond are not gated here: they count
    when actually reported, which the reading-presence
    check in the sensor already enforces. Unknown type =
    no filter, as at creation.
    """
    if type_code == "3":  # Reef
        if distinct_lux:
            return False
        return key != "light" and not (key or "").startswith(
            "lux_light_"
        ) and key != "lux_spectrum_curve"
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
    """Base entity tied to one Seneye device (one tank).

    Standard entities are visible and enabled by default,
    always. Earlier versions created an entity hidden when
    its reading had not been reported yet at creation time
    (spectrum entities were always created before the first
    website fetch landed), and Home Assistant only applies
    the visible default when the registry entry is first
    created — so those entities stayed hidden behind an
    untoggled switch on the device page forever, even after
    the data arrived. Unreported data is shown as
    unavailable/unknown on a visible entity, never hidden.
    The one deliberate exception is the user-limit line
    sensor (a graph helper), which overrides this.
    """

    _attr_has_entity_name = True
    _attr_entity_registry_visible_default = True
    _attr_entity_registry_enabled_default = True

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


def _registry_flag(value: object) -> str | None:
    """hidden_by/disabled_by as a plain string, enum or not."""
    if value is None:
        return None
    return str(getattr(value, "value", value)).lower()


def async_repair_registry_entities(
    hass, entry, device_ids, par_device_ids=()
) -> dict:
    """Unhide/adopt this entry's registry entities. Returns counts.

    Two repairs, both conservative:

    * Entities earlier versions created hidden (or disabled)
      by the integration itself are made visible/enabled
      again. A hide/disable by the user is never touched.
      The user-limit line sensors stay hidden: they are
      graph helpers, hidden on purpose.
    * Orphaned entities for a tank on this account whose
      unique id carries an older identity (entry identity
      assigned/changed, or the entry was removed and
      re-added) — or the current identity but no live owner
      (config_entry_id empty or pointing at a removed
      entry) — are adopted onto this entry,
      keeping their entity_id, name and history, instead of
      leaving dashboards pointing at unavailable entities
      while duplicates are created beside them. Adoption
      only when the candidate belongs to this entry, to no
      entry, or to an entry that no longer exists; the tank
      is on this account now; exactly one candidate exists
      for that entity; and no entity already carries the
      current unique id. Another live entry's entities are
      never taken.
    """
    counts = {
        "unhidden": 0, "enabled": 0, "adopted": 0, "removed": 0
    }
    try:
        from homeassistant.helpers import entity_registry as er

        registry = er.async_get(hass)
        entries = list(registry.entities.values())
    except Exception:
        _LOGGER.debug(
            "Seneye registry repair skipped", exc_info=True
        )
        return counts
    identity = entry_identity(entry)
    entry_id = getattr(entry, "entry_id", None)
    current_devices = {str(device_id) for device_id in device_ids}
    par_devices = {str(device_id) for device_id in par_device_ids}
    # Duplicate distinct-Lux spectrum entities on a PAR
    # (Reef) tank: removed from the registry at setup so
    # they do not linger as unavailable orphans. Scoped to
    # this integration's own lux_light_*/lux_spectrum_curve
    # unique ids on tanks known to be PAR; Lux-only tanks
    # (their Lux spectrum is the primary one) never match.
    duplicate_lux_keys = {
        "lux_light_red", "lux_light_green", "lux_light_blue",
        "lux_spectrum_curve",
    }

    def _other_entry_gone(other_id) -> bool:
        if not other_id or other_id == entry_id:
            return True
        config_entries = getattr(hass, "config_entries", None)
        get_entry = getattr(
            config_entries, "async_get_entry", None
        )
        if not callable(get_entry):
            return False
        try:
            return get_entry(other_id) is None
        except Exception:
            return False

    # Existing current-identity entities, by (domain, unique_id).
    existing = {
        (
            getattr(item, "domain", None),
            getattr(item, "unique_id", None),
        )
        for item in entries
        if getattr(item, "platform", None) == DOMAIN
    }
    uid_counts: dict[tuple, int] = {}
    for item in entries:
        if getattr(item, "platform", None) == DOMAIN:
            uid_key = (
                getattr(item, "domain", None),
                getattr(item, "unique_id", None),
            )
            uid_counts[uid_key] = uid_counts.get(uid_key, 0) + 1
    candidates: dict[tuple, list] = {}
    for item in entries:
        if getattr(item, "platform", None) != DOMAIN:
            continue
        parsed = parse_entity_unique_id_any(
            getattr(item, "unique_id", "")
        )
        if parsed is None:
            continue
        item_identity, device_id, key = parsed
        owner = getattr(item, "config_entry_id", None)
        if (
            key in duplicate_lux_keys
            and device_id in par_devices
            and not (owner and owner != entry_id
                     and not _other_entry_gone(owner))
        ):
            try:
                registry.async_remove(item.entity_id)
            except Exception:
                _LOGGER.debug(
                    "Seneye duplicate Lux registry removal "
                    "failed", exc_info=True,
                )
                continue
            counts["removed"] += 1
            continue
        if item_identity == identity:
            adopt = False
            if owner != entry_id:
                # Same-identity orphan: no owner, or owner
                # entry removed. Adopt it onto this entry
                # (keeping entity_id/history) only for a tank
                # on this account now, never from a live
                # other entry, and never when a duplicate
                # already carries this unique id.
                if owner and not _other_entry_gone(owner):
                    continue
                if device_id not in current_devices:
                    continue
                if uid_counts.get(
                    (
                        getattr(item, "domain", None),
                        getattr(item, "unique_id", None),
                    ),
                    0,
                ) > 1:
                    continue
                adopt = True
            updates = {}
            if adopt:
                updates["config_entry_id"] = entry_id
            if (
                key not in RANGE_LINE_KEYS
                and _registry_flag(
                    getattr(item, "hidden_by", None)
                )
                == "integration"
            ):
                updates["hidden_by"] = None
            if (
                _registry_flag(
                    getattr(item, "disabled_by", None)
                )
                == "integration"
            ):
                updates["disabled_by"] = None
            if updates:
                try:
                    registry.async_update_entity(
                        item.entity_id, **updates
                    )
                except Exception:
                    _LOGGER.debug(
                        "Seneye registry unhide failed",
                        exc_info=True,
                    )
                    continue
                if "hidden_by" in updates:
                    counts["unhidden"] += 1
                if "disabled_by" in updates:
                    counts["enabled"] += 1
                if adopt:
                    counts["adopted"] += 1
            continue
        # Older identity: an adoption candidate only for a
        # tank on this account now, owned by nobody live.
        if device_id not in current_devices:
            continue
        if owner and not _other_entry_gone(owner):
            continue
        target = entity_unique_id(identity, device_id, key)
        domain = getattr(item, "domain", None)
        if (domain, target) in existing:
            continue
        candidates.setdefault((domain, device_id, key), []).append(
            (item, target)
        )
    for (_domain, _device_id, key), group in candidates.items():
        if len(group) != 1:
            # Two orphans claim the same entity: picking one
            # could keep the wrong entity_id/history.
            continue
        item, target = group[0]
        updates = {
            "new_unique_id": target,
            "config_entry_id": entry_id,
        }
        if (
            key not in RANGE_LINE_KEYS
            and _registry_flag(getattr(item, "hidden_by", None))
            == "integration"
        ):
            updates["hidden_by"] = None
        if (
            _registry_flag(getattr(item, "disabled_by", None))
            == "integration"
        ):
            updates["disabled_by"] = None
        try:
            registry.async_update_entity(item.entity_id, **updates)
        except Exception:
            _LOGGER.debug(
                "Seneye registry adoption failed", exc_info=True
            )
            continue
        counts["adopted"] += 1
    if any(counts.values()):
        _LOGGER.info(
            "Seneye registry repair: %d adopted, %d unhidden, "
            "%d re-enabled, %d duplicate Lux removed",
            counts["adopted"],
            counts["unhidden"],
            counts["enabled"],
            counts["removed"],
        )
    return counts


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
