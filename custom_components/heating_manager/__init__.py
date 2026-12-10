"""The Heating Manager integration."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.storage import Store

from .const import CONF_ROOMS, DOMAIN, NAME, PRESET_MANUAL, PRESET_NIGHT
from .manager import HeatingManager, RoomConfig
from .models import Preset

PLATFORMS = ["climate", "sensor", "binary_sensor"]
STORAGE_VERSION = 1
STORAGE_KEY = f"{DOMAIN}.storage"


@dataclass(slots=True)
class HeatingStore:
    """Persistent data of the integration: global presets and room runtime state."""

    hass: HomeAssistant
    presets: dict[str, Preset]
    runtime: dict[str, dict]
    _store: Store

    @classmethod
    async def async_load(cls, hass: HomeAssistant) -> HeatingStore:
        """Load the stored presets and room runtime state."""
        store: Store = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        data = await store.async_load() or {}
        presets = {
            preset.preset_id: preset
            for preset in (
                Preset.from_dict(raw) for raw in data.get("presets", []) if raw.get("preset_id")
            )
        }
        if PRESET_MANUAL not in presets:
            presets[PRESET_MANUAL] = Preset(PRESET_MANUAL, PRESET_MANUAL, hidden=True)
        if PRESET_NIGHT not in presets:
            presets[PRESET_NIGHT] = Preset(PRESET_NIGHT, PRESET_NIGHT)
        return cls(hass, presets, dict(data.get("runtime", {})), store)

    def async_schedule_save(self) -> None:
        """Save the data soon."""
        self._store.async_delay_save(self._as_dict, 5)

    async def async_flush(self) -> None:
        """Save the data now, e.g. before the entry is reloaded."""
        await self._store.async_save(self._as_dict())

    def _as_dict(self) -> dict:
        return {
            "presets": [preset.as_dict() for preset in self.presets.values()],
            "runtime": self.runtime,
        }


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Heating Manager from a config entry."""
    store = await HeatingStore.async_load(hass)
    rooms = [
        RoomConfig.from_dict(raw)
        for raw in entry.data.get(CONF_ROOMS, [])
        if raw.get("room_id")
    ]
    manager = HeatingManager(hass, rooms, list(store.presets.values()), store=store)
    store.presets = manager.presets
    await manager.async_load_state()

    _async_sync_devices(hass, entry, rooms)

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = manager
    manager.async_start()
    entry.async_on_unload(manager.async_stop)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


def _async_sync_devices(
    hass: HomeAssistant, entry: ConfigEntry, rooms: list[RoomConfig]
) -> None:
    """Create a device per room, drop devices of rooms that no longer exist."""
    devices = dr.async_get(hass)
    entities = er.async_get(hass)
    room_ids = {room.room_id for room in rooms}

    for room in rooms:
        current_entity = entities.async_get(f"climate.{room.room_id}")
        area_id = current_entity.area_id if current_entity is not None else None
        devices.async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={(DOMAIN, room.room_id)},
            name=room.name,
            manufacturer=NAME,
            model="Room thermostat",
            entry_type=dr.DeviceEntryType.SERVICE,
            suggested_area=room.name if area_id is None else None,
            area_id=area_id,
        )

    for device in dr.async_entries_for_config_entry(devices, entry.entry_id):
        known = any(
            identifier[0] == DOMAIN and identifier[1] in room_ids
            for identifier in device.identifiers
        )
        if not known:
            devices.async_remove_device(device.id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        manager: HeatingManager = hass.data[DOMAIN].pop(entry.entry_id)
        await manager.async_flush()
    return unloaded
