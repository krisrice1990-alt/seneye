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
    RANGE_LINES,
    device_identifier,
    device_owner_entry_ids,
    device_registry_entries,
    entity_registry_entries,
    entity_unique_id,
    entry_identity,
    parse_device_identifier_any,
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
        return key not in (
            "par", "pur", "lux_spectrum_curve",
        ) and not (key or "").startswith("lux_light_")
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
    if (reading is None or reading.curr is None) and not (
        key == "kelvin" and device.kelvin_is_dark()
    ):
        # Kelvin in darkness is 0, not missing (v0.5.31);
        # poll failure / missing tank is the caller's
        # super().available check, unchanged.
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
        self._entry_id = getattr(entry, "entry_id", None)
        identity = entry_identity(entry)
        self._identity = identity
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
        self._device_registry_synced = (
            device.description if device else "Seneye",
            device.model if device else "Seneye",
        )

    @property
    def device(self) -> SeneyeDevice | None:
        if not self.coordinator.data:
            return None
        return self.coordinator.data.get(self._device_id)

    @property
    def available(self) -> bool:
        return super().available and self.device is not None

    def _handle_coordinator_update(self) -> None:
        self._sync_device_registry()
        handler = getattr(
            super(), "_handle_coordinator_update", None
        )
        if callable(handler):
            handler()

    def _sync_device_registry(self) -> None:
        """Follow tank rename / model change in the registry.

        DeviceInfo is only applied when an entity is added,
        so a tank renamed in Seneye (or whose model/type
        lands after an unknown-model start) kept its old
        device name/model forever. On change, update this
        entry's own device only (exact identifier, own
        config entry); a user-set name_by_user is a
        separate field and is preserved.
        """
        device = self.device
        if device is None:
            return
        wanted = (device.description or "Seneye", device.model)
        if wanted == getattr(
            self, "_device_registry_synced", None
        ):
            return
        try:
            from homeassistant.helpers import (
                device_registry as dr,
            )

            hass = getattr(self, "hass", None) or getattr(
                self.coordinator, "hass", None
            )
            if hass is None:
                return
            registry = dr.async_get(hass)
            identifier = (
                DOMAIN,
                device_identifier(self._identity, self._device_id),
            )
            # async_get_device (unscoped) is deprecated in
            # HA 2026.12: identifiers are only unique per
            # config entry. Look up scoped to this entry,
            # falling back to scanning this entry's devices
            # (older HA / fakes without the scoped helper).
            get_device = getattr(
                registry,
                "async_get_device_by_identifier",
                None,
            )
            device_entry = (
                get_device(identifier, self._entry_id)
                if callable(get_device)
                else None
            )
            if device_entry is None:
                for candidate in device_registry_entries(
                    dr, registry, self._entry_id
                ):
                    if identifier in (
                        getattr(candidate, "identifiers", set())
                        or set()
                    ):
                        device_entry = candidate
                        break
            if device_entry is None:
                return
            owners = device_owner_entry_ids(device_entry)
            if owners and self._entry_id not in owners:
                return
            if (
                getattr(device_entry, "name", None) == wanted[0]
                and getattr(device_entry, "model", None)
                == wanted[1]
            ):
                self._device_registry_synced = wanted
                return
            registry.async_update_device(
                device_entry.id,
                name=wanted[0],
                manufacturer="Seneye",
                model=wanted[1],
            )
            self._device_registry_synced = wanted
            self._attr_device_info = DeviceInfo(
                identifiers={identifier},
                name=wanted[0],
                manufacturer="Seneye",
                model=wanted[1],
            )
        except Exception:
            _LOGGER.debug(
                "Seneye device registry sync skipped",
                exc_info=True,
            )


def _registry_flag(value: object) -> str | None:
    """hidden_by/disabled_by as a plain string, enum or not."""
    if value is None:
        return None
    return str(getattr(value, "value", value)).lower()


def async_apply_temperature_unit(
    hass, entry, device_ids, temperature_unit
) -> int:
    """Write the picked temperature unit to the registry.

    Called only when the user changes the temperature unit
    in Seneye options -- never at setup, where it would
    reset a unit picked in the entity settings. Own
    entities for tanks on the account only. Returns how
    many entities were updated.
    """
    if temperature_unit not in ("°C", "°F"):
        return 0
    from homeassistant.helpers import entity_registry as er

    try:
        registry = er.async_get(hass)
    except Exception:
        _LOGGER.debug(
            "Seneye temperature unit apply skipped",
            exc_info=True,
        )
        return 0
    identity = entry_identity(entry)
    entry_id = entry.entry_id
    current_devices = {str(d) for d in device_ids or ()}
    update_options = getattr(
        registry, "async_update_entity_options", None
    )
    if not callable(update_options):
        return 0
    temp_keys = {
        "temperature",
        "temperature_safe_min",
        "temperature_safe_max",
        "temperature_safe_min_setting",
        "temperature_safe_max_setting",
    }
    updated = 0
    for item in entity_registry_entries(er, registry, entry_id):
        if getattr(item, "platform", None) != DOMAIN:
            continue
        if getattr(item, "config_entry_id", None) != entry_id:
            continue
        parsed = parse_entity_unique_id_any(
            getattr(item, "unique_id", "")
        )
        if parsed is None:
            continue
        item_identity, device_id, key = parsed
        if item_identity != identity:
            continue
        if current_devices and device_id not in current_devices:
            continue
        if key not in temp_keys:
            continue
        domain = getattr(item, "domain", None)
        if domain not in ("sensor", "number"):
            continue
        options = getattr(item, "options", None) or {}
        domain_options = (
            options.get(domain)
            if isinstance(options, dict)
            else None
        )
        if (
            isinstance(domain_options, dict)
            and domain_options.get("unit_of_measurement")
            == temperature_unit
        ):
            continue
        merged = {
            **(
                domain_options
                if isinstance(domain_options, dict)
                else {}
            ),
            "unit_of_measurement": temperature_unit,
        }
        try:
            update_options(item.entity_id, domain, merged)
        except Exception:
            _LOGGER.debug(
                "Seneye temperature unit apply failed",
                exc_info=True,
            )
            continue
        updated += 1
    return updated


def async_repair_registry_entities(
    hass,
    entry,
    device_ids,
    par_device_ids=(),
    device_type_codes=None,
    temperature_unit=None,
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
    * Entities created while a tank's model was unknown
      (full standard set) that the now-known model does not
      have -- Light/distinct-Lux on a Reef, PAR/PUR/distinct
      -Lux and their limit lines/settings on a Home/Pond --
      are removed instead of lingering as unavailable
      orphans. Only this integration's entities for a tank
      on this account now, owned by this entry or by no
      live entry; another live entry's are never touched.
    * The temperature registry unit is NOT touched here:
      it belongs to the user's entity settings and is only
      written when the unit changes in Seneye options
      (async_apply_temperature_unit). ``temperature_unit``
      is accepted and ignored for older callers.
    * An empty device left by a removed-and-re-added entry
      (old identity, same tank, no entities left, owned by
      no live entry) is removed once the current-identity
      device exists.
    """
    counts = {
        "unhidden": 0, "enabled": 0, "adopted": 0, "removed": 0,
        "unit_synced": 0, "devices_removed": 0,
    }
    try:
        from homeassistant.helpers import entity_registry as er

        registry = er.async_get(hass)
        entries = entity_registry_entries(er, registry)
    except Exception:
        _LOGGER.debug(
            "Seneye registry repair skipped", exc_info=True
        )
        return counts
    identity = entry_identity(entry)
    entry_id = getattr(entry, "entry_id", None)
    current_devices = {str(device_id) for device_id in device_ids}
    par_devices = {str(device_id) for device_id in par_device_ids}
    type_codes = {
        str(device_id): str(type_code or "")
        for device_id, type_code in (
            device_type_codes or {}
        ).items()
    }
    # Limit line/setting key -> reading key it belongs to.
    line_reading = {
        line: reading
        for reading, lines in RANGE_LINES.items()
        for line in lines
    }

    def _model_incompatible(device_id, key) -> bool:
        type_code = type_codes.get(str(device_id))
        if type_code not in ("1", "2", "3"):
            return False
        base = key
        if base.endswith("_setting"):
            base = base[: -len("_setting")]
        reading = line_reading.get(base, base)
        return not current_model_allows(type_code, reading)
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
            device_id in current_devices
            and _model_incompatible(device_id, key)
            and not (
                owner and owner != entry_id
                and not _other_entry_gone(owner)
            )
        ):
            try:
                registry.async_remove(item.entity_id)
            except Exception:
                _LOGGER.debug(
                    "Seneye model-orphan registry removal "
                    "failed", exc_info=True,
                )
                continue
            counts["removed"] += 1
            continue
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
    # Temperature unit: the entity-registry option is the
    # user's (entity settings), never rewritten at setup --
    # doing so reset a hand-picked °F back to the integration
    # default on every restart/reload. It is written only
    # when the user changes the unit in Seneye options; see
    # async_apply_temperature_unit, called from the options
    # update listener at that moment.
    # Empty old-identity device cleanup (re-added account).
    try:
        from homeassistant.helpers import device_registry as dr

        device_registry = dr.async_get(hass)
        device_entries = device_registry_entries(
            dr, device_registry
        )
        entity_device_ids = {
            getattr(item, "device_id", None)
            for item in entity_registry_entries(er, registry)
        }
        current_device_tanks = set()
        for device_entry in device_entries:
            for ident in (
                getattr(device_entry, "identifiers", set())
                or set()
            ):
                if len(ident) != 2 or ident[0] != DOMAIN:
                    continue
                parsed = parse_device_identifier_any(ident[1])
                if parsed is not None and parsed[0] == identity:
                    current_device_tanks.add(parsed[1])
        for device_entry in device_entries:
            if device_entry.id in entity_device_ids:
                continue
            seneye_idents = []
            for ident in (
                getattr(device_entry, "identifiers", set())
                or set()
            ):
                if len(ident) != 2 or ident[0] != DOMAIN:
                    continue
                parsed = parse_device_identifier_any(ident[1])
                if parsed is not None:
                    seneye_idents.append(parsed)
            if not seneye_idents:
                continue
            if any(
                item_identity == identity
                for item_identity, _tank in seneye_idents
            ):
                continue
            if not any(
                tank in current_devices
                and tank in current_device_tanks
                for _item_identity, tank in seneye_idents
            ):
                continue
            owners = device_owner_entry_ids(device_entry)
            if any(
                owner != entry_id
                and not _other_entry_gone(owner)
                for owner in owners
            ):
                continue
            try:
                device_registry.async_remove_device(
                    device_entry.id
                )
            except Exception:
                _LOGGER.debug(
                    "Seneye empty device removal failed",
                    exc_info=True,
                )
                continue
            counts["devices_removed"] += 1
    except Exception:
        _LOGGER.debug(
            "Seneye empty device cleanup skipped",
            exc_info=True,
        )
    if any(counts.values()):
        _LOGGER.info(
            "Seneye registry repair: %d adopted, %d unhidden, "
            "%d re-enabled, %d orphans removed, "
            ""
            "%d empty devices removed",
            counts["adopted"],
            counts["unhidden"],
            counts["enabled"],
            counts["removed"],
            counts["devices_removed"],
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
