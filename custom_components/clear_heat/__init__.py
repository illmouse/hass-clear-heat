"""Independent room entries and a singleton preset manager."""

from __future__ import annotations

from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.exceptions import ConfigEntryError
from homeassistant.helpers import config_validation as cv

from .catalog import HeatingCoordinator
from .const import DOMAIN
from .frontend import async_setup_frontend
from .manager import RoomController

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

PLATFORMS = ["climate", "sensor", "binary_sensor", "number"]


async def async_setup(hass, config):
    await async_setup_frontend(hass)
    coordinator = HeatingCoordinator(hass)
    await coordinator.async_load()
    hass.data[DOMAIN] = coordinator

    async def started(_event):
        await coordinator.scheduler.async_evaluate()
        await coordinator.async_evaluate_control()
        for room in tuple(coordinator.rooms.values()):
            await room.async_reconcile()

    if not hass.is_running:
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, started)
    from .websocket import async_setup_websocket

    async_setup_websocket(hass)
    return True


async def async_setup_entry(hass, entry):
    coordinator = hass.data[DOMAIN]
    kind = entry.data.get("kind")
    if kind == "manager":
        if coordinator.manager_entry_id not in (None, entry.entry_id):
            raise ConfigEntryError("Only one manager entry is allowed")
        coordinator.manager_entry_id = entry.entry_id
        entry.runtime_data = coordinator
        try:
            for room in tuple(coordinator.rooms.values()):
                await room.async_update_catalog(
                    coordinator.presets, coordinator.revision
                )
            await coordinator.async_configure_boiler(
                {**entry.data, **entry.options}.get("boiler_entity")
            )

        except Exception:
            await coordinator.async_release_boiler()
            coordinator.manager_entry_id = None
            raise
        coordinator.scheduler.async_start()
        entry.async_on_unload(entry.add_update_listener(_async_update_options))
        coordinator.notify()
        return True
    if kind != "room":
        raise ConfigEntryError(
            "Legacy entry: recreate individual room and manager entries"
        )
    room = RoomController(hass, entry, coordinator)
    await room.async_load()
    entry.runtime_data = room
    coordinator.invalidate_room_decisions()
    coordinator.rooms[entry.entry_id] = room
    try:
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except Exception:
        coordinator.rooms.pop(entry.entry_id, None)
        raise
    room.async_start()
    coordinator.scheduler.request_evaluation()
    entry.async_on_unload(entry.add_update_listener(_async_update_options))
    coordinator.notify()
    return True


async def _async_update_options(hass, entry):
    if entry.data.get("kind") == "manager":
        coordinator = hass.data[DOMAIN]
        entity = {**entry.data, **entry.options}.get("boiler_entity")
        if entity != coordinator.boiler_entity:
            await coordinator.async_configure_boiler(entity)
    coordinator = hass.data[DOMAIN]
    # A reload is one logical replacement, not a disappearance of heat demand.
    async with coordinator._control_lock:
        coordinator.reloading_entries += 1
        coordinator.invalidate_room_decisions()
    try:
        await hass.config_entries.async_reload(entry.entry_id)
    finally:
        async with coordinator._control_lock:
            coordinator.reloading_entries -= 1
        await coordinator.async_evaluate_control()
        if not coordinator.reloading_entries:
            for room in tuple(coordinator.rooms.values()):
                await room.async_reconcile()


async def async_unload_entry(hass, entry):
    coordinator = hass.data[DOMAIN]
    if entry.data.get("kind") == "manager":
        coordinator.scheduler.async_stop()
        await coordinator.async_release_boiler()
        await coordinator.history.async_flush()
        coordinator.manager_entry_id = None
        coordinator.notify()
        return True
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    room = entry.runtime_data
    coordinator.invalidate_room_decisions()
    room.async_stop()
    async with room._lock:
        await room.async_flush()
    coordinator.rooms.pop(entry.entry_id, None)
    await coordinator.async_evaluate_control()
    coordinator.notify()
    return True


async def async_remove_entry(hass, entry):
    if entry.data.get("kind") == "room":
        from homeassistant.helpers.storage import Store

        await Store(hass, 1, f"{DOMAIN}.room.{entry.entry_id}").async_remove()
