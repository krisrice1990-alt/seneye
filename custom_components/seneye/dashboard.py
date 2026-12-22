"""Automatic Seneye dashboard, built by the integration itself.

The user picks a dashboard form in the integration options and the
integration creates/updates a storage-mode Lovelace dashboard with
their real entity IDs filled in. No YAML for the user to figure out.

How it talks to Lovelace (internal API, feature-detected, guarded):
``hass.data["lovelace"]`` holds Lovelace's data object, whose
``dashboards`` dict maps url_path to the dashboard object
(``async_load``/``async_save`` for its config). Creating/deleting a
dashboard goes through Lovelace's own DashboardsCollection, which
HA does not expose directly; it is recovered from the registered
``lovelace/dashboards/create`` websocket handler. Every step is
guarded: any failure is logged and sensor setup carries on.

Take-control safe: the generated config carries a marker with a
hash of what we generated. If the user edits the dashboard, the
hash no longer matches and we never overwrite or delete it again.
Picking "none" deletes the dashboard only while it is still
exactly the one we generated.
"""

from __future__ import annotations

import asyncio
import hashlib
import inspect
import json
import logging
from typing import Any

from .const import (
    CONF_DASHBOARD_FORM,
    CONF_GRAPH_RANGES,
    CONF_SPECTRUM,
    DOMAIN,
    RANGE_LINES,
    validate_dashboard_form,
    validate_graph_ranges,
    validate_spectrum,
)

_LOGGER = logging.getLogger(__name__)

DASHBOARD_TITLE = "Seneye"
DASHBOARD_ICON = "mdi:fishbowl-outline"
_MARKER = "seneye_managed"

# Reading key -> card title, in seneye.me order.
READING_TITLES = {
    "temperature": "Temperature",
    "ph": "pH",
    "nh3": "Ammonia (NH3)",
    "nh4": "Ammonium (NH4)",
    "o2": "Oxygen (O2)",
    "light": "Light",
    "lux": "Lux",
    "par": "PAR",
    "kelvin": "Kelvin",
}
WATER_KEYS = ("temperature", "ph", "nh3", "nh4", "o2")
LIGHT_KEYS = ("light", "lux", "par", "kelvin")
PROBLEM_KEYS = (
    "disconnected",
    "out_of_water",
    "wrong_slide",
    "slide_expired",
    "stale_readings",
)
STATUS_KEYS = ("status", "slide_days_left", "slide_expires", "last_reading")
# Light spectrum from seneye.me: curve image + R/G/B sensors.
SPECTRUM_KEYS = ("light_red", "light_green", "light_blue")
_SPECTRUM_COLORS = {
    "light_red": "#ef5350",
    "light_green": "#66bb6a",
    "light_blue": "#42a5f5",
}
_SPECTRUM_NAMES = {
    "light_red": "Red",
    "light_green": "Green",
    "light_blue": "Blue",
}


def dashboard_url_path(entry_id: str) -> str:
    """One dashboard per config entry; url_paths need a hyphen."""
    return f"seneye-{str(entry_id)[:8].lower()}"


# Safe-zone line colour on the graphs.
_RANGE_LINE_COLOR = "#43a047"


def _history_card(
    title: str,
    entity_id: str,
    hours: int = 24,
    range_entities: tuple[tuple[str, str], ...] = (),
) -> dict:
    """24h graph, with safe-zone lines overlaid when present.

    The history-graph card has no threshold/shaded-band option,
    so each range line is a constant sensor entity in the same
    unit, drawn flat across the graph. ``range_entities`` is
    (line_key, entity_id) pairs already resolved from the
    registry; empty when graph ranges are off.
    """
    entities = [{"entity": entity_id, "name": title}]
    entities.extend(
        {
            "entity": line_entity_id,
            "name": f"Safe {line_key.rsplit('_', 1)[1]}",
            "color": _RANGE_LINE_COLOR,
        }
        for line_key, line_entity_id in range_entities
    )
    return {
        "type": "history-graph",
        "title": title,
        "hours_to_show": hours,
        "refresh_interval": 300,
        "entities": entities,
    }


def _range_entities(device: dict, reading_key: str):
    entities = device["entities"]
    return tuple(
        (line_key, entities[line_key])
        for line_key in RANGE_LINES.get(reading_key, ())
        if line_key in entities
    )


def _status_card(device: dict) -> dict | None:
    entities = device["entities"]
    rows = [
        entities[key]
        for key in STATUS_KEYS + PROBLEM_KEYS
        if key in entities
    ]
    if not rows:
        return None
    return {
        "type": "entities",
        "title": f"{device['name']} status",
        "entities": rows,
    }


def _reading_card(device: dict, key: str, hours: int = 24) -> dict:
    """Current reading in the header, graph under it.

    A history-graph title is static text, it cannot show the
    live value (tester ask, 2026-12-22). A tile card on top of
    the graph in a vertical stack is the built-in way: tile
    shows name + current state, graph keeps its own title off
    so the header is not doubled.
    """
    entities = device["entities"]
    graph = _history_card(
        READING_TITLES[key],
        entities[key],
        hours,
        _range_entities(device, key),
    )
    del graph["title"]
    return {
        "type": "vertical-stack",
        "cards": [
            {
                "type": "tile",
                "entity": entities[key],
                "name": READING_TITLES[key],
            },
            graph,
        ],
    }


def _reading_cards(device: dict, keys, hours: int = 24) -> list[dict]:
    entities = device["entities"]
    return [
        _reading_card(device, key, hours)
        for key in keys
        if key in entities
    ]


def _spectrum_cards(device: dict) -> list[dict]:
    """Spectrum curve picture + R/G/B history, when present.

    The curve is an image entity (HA's markdown card strips
    inline SVG and history-graph cannot draw a wavelength
    curve), shown with the built-in picture-entity card.
    """
    entities = device["entities"]
    cards: list[dict] = []
    if "spectrum_curve" in entities:
        cards.append(
            {
                "type": "picture-entity",
                "entity": entities["spectrum_curve"],
                "name": "Light spectrum",
                "show_state": False,
                "show_name": True,
            }
        )
    rgb = [key for key in SPECTRUM_KEYS if key in entities]
    if rgb:
        cards.append(
            {
                "type": "history-graph",
                "title": "Light spectrum RGB",
                "hours_to_show": 24,
                "refresh_interval": 300,
                "entities": [
                    {
                        "entity": entities[key],
                        "name": _SPECTRUM_NAMES[key],
                        "color": _SPECTRUM_COLORS[key],
                    }
                    for key in rgb
                ],
            }
        )
    return cards


def _seneye_style_views(devices: list[dict]) -> list[dict]:
    views = []
    for index, device in enumerate(devices):
        cards = []
        status = _status_card(device)
        if status:
            cards.append(status)
        cards.extend(_spectrum_cards(device))
        cards.extend(_reading_cards(device, READING_TITLES))
        views.append(
            {
                "title": device["name"],
                "path": f"tank-{index}",
                "icon": DASHBOARD_ICON,
                "cards": cards,
            }
        )
    return views


def _compact_views(devices: list[dict]) -> list[dict]:
    views = []
    for index, device in enumerate(devices):
        entities = device["entities"]
        tiles = [
            {
                "type": "tile",
                "entity": entities[key],
                "name": READING_TITLES[key],
            }
            for key in READING_TITLES
            if key in entities
        ]
        cards: list[dict] = []
        if tiles:
            cards.append(
                {
                    "type": "grid",
                    "title": device["name"],
                    "columns": 2,
                    "square": False,
                    "cards": tiles,
                }
            )
        status = _status_card(device)
        if status:
            cards.append(status)
        # One small graph: temperature is the reading people glance at.
        if "temperature" in entities:
            cards.append(_reading_card(device, "temperature"))
        views.append(
            {
                "title": device["name"],
                "path": f"tank-{index}",
                "icon": DASHBOARD_ICON,
                "cards": cards,
            }
        )
    return views


def _statistics_card(title: str, entity_id: str) -> dict:
    return {
        "type": "statistics-graph",
        "title": f"{title} (7 days)",
        "entities": [{"entity": entity_id, "name": title}],
        "days_to_show": 7,
        "period": "hour",
        "chart_type": "line",
        "stat_types": ["mean"],
    }


def _grouped_views(devices: list[dict]) -> list[dict]:
    views = []
    for index, device in enumerate(devices):
        entities = device["entities"]
        water_cards = []
        status = _status_card(device)
        if status:
            water_cards.append(status)
        water_cards.extend(_reading_cards(device, WATER_KEYS))
        water_cards.extend(
            _statistics_card(READING_TITLES[key], entities[key])
            for key in WATER_KEYS
            if key in entities
        )
        views.append(
            {
                "title": f"{device['name']} water",
                "path": f"tank-{index}-water",
                "icon": "mdi:water",
                "cards": water_cards,
            }
        )
        light_cards = _reading_cards(device, LIGHT_KEYS)
        light_cards.extend(_spectrum_cards(device))
        light_cards.extend(
            _statistics_card(READING_TITLES[key], entities[key])
            for key in LIGHT_KEYS
            if key in entities
        )
        if light_cards:
            views.append(
                {
                    "title": f"{device['name']} light",
                    "path": f"tank-{index}-light",
                    "icon": "mdi:lightbulb-outline",
                    "cards": light_cards,
                }
            )
    return views


_BUILDERS = {
    "seneye": _seneye_style_views,
    "compact": _compact_views,
    "grouped": _grouped_views,
}


def _config_hash(config: dict) -> str:
    body = {key: value for key, value in config.items() if key != _MARKER}
    return hashlib.sha256(
        json.dumps(body, sort_keys=True, default=str).encode()
    ).hexdigest()


def build_dashboard_config(
    form: str, entry_id: str, devices: list[dict]
) -> dict:
    """Generated Lovelace config for one form and the real devices.

    ``devices`` is [{"name": tank name, "entities": {key: entity_id}}]
    with entity IDs already resolved from the entity registry.
    """
    config: dict[str, Any] = {
        "title": DASHBOARD_TITLE,
        "views": _BUILDERS[form](devices),
    }
    config[_MARKER] = {
        "form": form,
        "entry_id": str(entry_id),
        "hash": _config_hash(config),
    }
    return config


def _is_managed(config: Any, entry_id: str) -> bool:
    """True only for our generated config, untouched by the user."""
    if not isinstance(config, dict):
        return False
    marker = config.get(_MARKER)
    if not isinstance(marker, dict):
        return False
    if marker.get("entry_id") != str(entry_id):
        return False
    return marker.get("hash") == _config_hash(config)


def _lovelace_dashboards(hass) -> dict | None:
    data = hass.data.get("lovelace") if hasattr(hass, "data") else None
    if data is None:
        return None
    dashboards = (
        data.get("dashboards") if isinstance(data, dict)
        else getattr(data, "dashboards", None)
    )
    return dashboards if isinstance(dashboards, dict) else None


def _dashboards_collection(hass):
    """Recover Lovelace's DashboardsCollection, or None.

    HA keeps the collection in a local variable during lovelace
    setup; the registered websocket create handler is bound to it.
    Feature-detected at every step so an HA change degrades to a
    logged no-op instead of breaking setup.
    """
    data = hass.data.get("lovelace") if hasattr(hass, "data") else None
    for owner in (data,):
        collection = getattr(owner, "dashboards_collection", None)
        if collection is not None and hasattr(
            collection, "async_create_item"
        ):
            return collection
    # Search registered websocket handlers for the create command.
    seen: set[int] = set()

    def _walk(value, depth=0):
        if depth > 3 or id(value) in seen:
            return None
        seen.add(id(value))
        if isinstance(value, dict):
            handler = value.get("lovelace/dashboards/create")
            if handler is not None:
                return handler
            for item in value.values():
                found = _walk(item, depth + 1)
                if found is not None:
                    return found
        return None

    handler = _walk(getattr(hass, "data", {}))
    if isinstance(handler, (tuple, list)) and handler:
        handler = handler[0]
    if handler is None:
        return None
    bound = getattr(inspect.unwrap(handler), "__self__", None)
    collection = getattr(bound, "storage_collection", None)
    if collection is not None and hasattr(collection, "async_create_item"):
        return collection
    return None


def _entity_id(hass, domain: str, unique_id: str) -> str | None:
    from homeassistant.helpers import entity_registry as er

    registry = er.async_get(hass)
    return registry.async_get_entity_id(domain, DOMAIN, unique_id)


def _devices_with_entities(hass, entry, coordinator) -> list[dict] | None:
    """Real devices + entity IDs, or None if entities not ready yet."""
    data = getattr(coordinator, "data", None) or {}
    devices = []
    for device_id, device in data.items():
        entities: dict[str, str] = {}
        # Readings are the point of the dashboard: if any reading
        # entity is not registered yet, wait and retry rather than
        # saving a dashboard with holes in it.
        for key in device.readings:
            if key not in READING_TITLES:
                continue
            entity_id = _entity_id(
                hass, "sensor", f"{entry.unique_id}_{device_id}_{key}"
            )
            if entity_id is None:
                return None
            entities[key] = entity_id
        # Safe-zone line entities, when graph ranges are on.
        # Same retry rule as readings: a line entity not
        # registered yet means wait, not a dashboard with the
        # lines missing. Ranges off: never referenced, even if
        # old line entities still sit in the registry.
        if validate_graph_ranges(
            entry.options.get(CONF_GRAPH_RANGES)
        ) != "off":
            for reading_key, line_keys in RANGE_LINES.items():
                if reading_key not in device.readings:
                    continue
                for line_key in line_keys:
                    entity_id = _entity_id(
                        hass,
                        "sensor",
                        f"{entry.unique_id}_{device_id}_{line_key}",
                    )
                    if entity_id is None:
                        return None
                    entities[line_key] = entity_id
        # Spectrum entities appear once the website fetch lands.
        # Before any spectrum data exists, never block the
        # dashboard waiting for them (website failure must not
        # cost the whole dashboard). But once data HAS landed
        # for this tank, the sensor/image platforms create the
        # entities on that same coordinator update — if they
        # are not registered yet, retry (same rule as readings)
        # instead of saving a dashboard without the spectrum
        # cards and never resyncing.
        if validate_spectrum(
            entry.options.get(CONF_SPECTRUM)
        ) == "on":
            spectrum = getattr(coordinator, "spectrum", None) or {}
            expect_spectrum = (
                device_id in spectrum
                and ("par" in device.readings or "lux" in device.readings)
            )
            for key in SPECTRUM_KEYS:
                entity_id = _entity_id(
                    hass,
                    "sensor",
                    f"{entry.unique_id}_{device_id}_{key}",
                )
                if entity_id is None and expect_spectrum:
                    return None
                if entity_id is not None:
                    entities[key] = entity_id
            entity_id = _entity_id(
                hass,
                "image",
                f"{entry.unique_id}_{device_id}_spectrum_curve",
            )
            if entity_id is None and expect_spectrum:
                return None
            if entity_id is not None:
                entities["spectrum_curve"] = entity_id
        for key in STATUS_KEYS:
            entity_id = _entity_id(
                hass, "sensor", f"{entry.unique_id}_{device_id}_{key}"
            )
            if entity_id is not None:
                entities[key] = entity_id
        for key in PROBLEM_KEYS:
            entity_id = _entity_id(
                hass,
                "binary_sensor",
                f"{entry.unique_id}_{device_id}_{key}",
            )
            if entity_id is not None:
                entities[key] = entity_id
        devices.append(
            {"name": device.description or "Seneye", "entities": entities}
        )
    return devices


_CONFIG_NOT_FOUND = object()


def _is_config_not_found(exc: BaseException) -> bool:
    """True for HA Lovelace's ConfigNotFound, however it is exposed.

    The class lives in Lovelace internals and has moved between HA
    versions, so it is feature-detected (dynamic import of the known
    homes, then class-name match) instead of hard-imported. Only
    ever applied to exceptions from a dashboard config load, where
    the name is unambiguous.
    """
    import importlib

    for module_name in (
        "homeassistant.components.lovelace.dashboard",
        "homeassistant.components.lovelace",
    ):
        try:
            module = importlib.import_module(module_name)
        except Exception:
            continue
        cls = getattr(module, "ConfigNotFound", None)
        if isinstance(cls, type) and isinstance(exc, cls):
            return True
    return type(exc).__name__ == "ConfigNotFound"


async def _async_load_existing(existing):
    """Load a dashboard config, or _CONFIG_NOT_FOUND if none saved.

    HA's Lovelace config objects require the ``force`` argument
    (HA itself calls ``async_load(False)``). A dashboard that
    exists with no saved config yet (create succeeded, save was
    interrupted) raises ConfigNotFound; that empty dashboard is
    ours to repair or delete, not a stuck state.
    """
    try:
        return await existing.async_load(False)
    except Exception as exc:
        if _is_config_not_found(exc):
            return _CONFIG_NOT_FOUND
        raise


async def _async_delete_managed(hass, entry, dashboards, url_path) -> bool:
    existing = dashboards.get(url_path)
    if existing is None:
        return True
    config = await _async_load_existing(existing)
    if config is not _CONFIG_NOT_FOUND and not _is_managed(
        config, entry.entry_id
    ):
        _LOGGER.debug(
            "Seneye dashboard at /%s is not ours or was edited; "
            "leaving it alone",
            url_path,
        )
        return True
    collection = _dashboards_collection(hass)
    if collection is None:
        _LOGGER.warning(
            "Cannot remove Seneye dashboard: Lovelace dashboard "
            "collection not available"
        )
        return False
    if not getattr(collection, "loaded", True):
        await collection.async_load()
    for item in collection.async_items():
        if item.get("url_path") == url_path:
            await collection.async_delete_item(item["id"])
            return True
    return True


async def async_sync_dashboard(hass, entry, coordinator) -> bool:
    """Create/update/remove our dashboard. Never raises.

    Returns True when the dashboard is in the wanted state (or
    safely left alone), False when a retry might succeed (entities
    or Lovelace not ready yet, transient failure).
    """
    try:
        form = validate_dashboard_form(
            entry.options.get(CONF_DASHBOARD_FORM)
        )
        url_path = dashboard_url_path(entry.entry_id)
        dashboards = _lovelace_dashboards(hass)
        if dashboards is None:
            _LOGGER.debug("Lovelace not available; no Seneye dashboard")
            return False
        if form == "none":
            return await _async_delete_managed(
                hass, entry, dashboards, url_path
            )
        devices = _devices_with_entities(hass, entry, coordinator)
        if devices is None:
            _LOGGER.debug("Seneye entities not registered yet; retrying")
            return False
        if not devices:
            return False
        config = build_dashboard_config(form, entry.entry_id, devices)
        existing = dashboards.get(url_path)
        if existing is not None:
            current = await _async_load_existing(existing)
            if current == config:
                return True
            if current is _CONFIG_NOT_FOUND:
                # Dashboard exists but no config was ever saved
                # (interrupted first save): repair it in place.
                await existing.async_save(config)
                _LOGGER.debug(
                    "Repaired empty Seneye dashboard /%s (%s)",
                    url_path,
                    form,
                )
                return True
            if not _is_managed(current, entry.entry_id):
                _LOGGER.warning(
                    "A dashboard already exists at /%s and is not the "
                    "generated Seneye one (or it was edited); leaving "
                    "it alone. Delete it or pick another form after "
                    "removing it to get the generated dashboard.",
                    url_path,
                )
                return True
            await existing.async_save(config)
            _LOGGER.debug("Updated Seneye dashboard /%s (%s)", url_path, form)
            return True
        collection = _dashboards_collection(hass)
        if collection is None:
            _LOGGER.warning(
                "Cannot create Seneye dashboard: Lovelace dashboard "
                "collection not available on this Home Assistant"
            )
            return False
        if not getattr(collection, "loaded", True):
            await collection.async_load()
        await collection.async_create_item(
            {
                "url_path": url_path,
                "title": DASHBOARD_TITLE,
                "icon": DASHBOARD_ICON,
                "show_in_sidebar": True,
                "require_admin": False,
            }
        )
        created = dashboards.get(url_path)
        if created is None:
            _LOGGER.warning(
                "Seneye dashboard created but not visible yet; retrying"
            )
            return False
        await created.async_save(config)
        _LOGGER.debug("Created Seneye dashboard /%s (%s)", url_path, form)
        return True
    except Exception:  # dashboard must never break sensor setup
        _LOGGER.warning(
            "Seneye dashboard sync failed; sensors are unaffected",
            exc_info=True,
        )
        return False


async def async_remove_dashboard(hass, entry) -> None:
    """Entry deleted: remove our dashboard if still untouched."""
    try:
        dashboards = _lovelace_dashboards(hass)
        if dashboards is None:
            return
        await _async_delete_managed(
            hass, entry, dashboards, dashboard_url_path(entry.entry_id)
        )
    except Exception:
        _LOGGER.warning(
            "Removing Seneye dashboard failed", exc_info=True
        )


def _device_signature(coordinator) -> tuple:
    data = getattr(coordinator, "data", None) or {}
    spectrum = getattr(coordinator, "spectrum", None) or {}
    return (
        tuple(
            sorted(
                (str(device_id), tuple(sorted(device.readings)))
                for device_id, device in data.items()
            )
        ),
        tuple(sorted(str(device_id) for device_id in spectrum)),
    )


def async_schedule_dashboard_sync(hass, entry, coordinator) -> None:
    """Sync now, retry while HA/entities settle, resync on new tanks.

    Guarded throughout: on any shape this HA does not have, it logs
    and returns instead of touching sensor setup.
    """
    try:
        if _lovelace_dashboards(hass) is None:
            _LOGGER.debug("Lovelace not loaded; dashboard sync skipped")
            return
        create_task = getattr(hass, "async_create_task", None)
        if create_task is None:
            return
        state = {"signature": _device_signature(coordinator), "task": None}

        async def _run() -> None:
            for delay in (0, 10, 30, 60):
                if delay:
                    await asyncio.sleep(delay)
                if await async_sync_dashboard(hass, entry, coordinator):
                    return

        def _start() -> None:
            task = state["task"]
            if task is None or task.done():
                state["task"] = create_task(_run())

        def _on_coordinator_update() -> None:
            signature = _device_signature(coordinator)
            if signature != state["signature"]:
                state["signature"] = signature
                _start()

        entry.async_on_unload(
            coordinator.async_add_listener(_on_coordinator_update)
        )

        def _cancel() -> None:
            task = state["task"]
            if task is not None and not task.done():
                task.cancel()

        entry.async_on_unload(_cancel)
        _start()
    except Exception:
        _LOGGER.warning(
            "Scheduling Seneye dashboard sync failed; sensors are "
            "unaffected",
            exc_info=True,
        )
