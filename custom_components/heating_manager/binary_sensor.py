"""Binary sensor entities of the Heating Manager integration."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_state_change_event

from .const import DOMAIN
from .manager import HeatingManager


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the binary sensor entities of every configured room."""
    manager: HeatingManager = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(WindowOpenSensor(manager, room_id) for room_id in manager.rooms)


class WindowOpenSensor(BinarySensorEntity):
    """Reports whether any opening sensor bound to the room is open."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_name = "Окно открыто"
    _attr_device_class = BinarySensorDeviceClass.WINDOW

    def __init__(self, manager: HeatingManager, room_id: str) -> None:
        """Initialize the window sensor of a room."""
        self._manager = manager
        self._room_id = room_id
        self._attr_unique_id = f"{DOMAIN}_{room_id}_window_open"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, room_id)})

    async def async_added_to_hass(self) -> None:
        """Follow the opening sensors as well as the room itself."""
        self.async_on_remove(
            self._manager.async_add_room_listener(self._room_id, self._handle_update)
        )
        openings = self._manager.rooms[self._room_id].opening_sensors
        if openings:
            self.async_on_remove(
                async_track_state_change_event(
                    self.hass, list(openings), self._handle_opening_change
                )
            )

    @callback
    def _handle_opening_change(self, _event) -> None:
        """Write the state after an opening sensor changed."""
        self.async_write_ha_state()

    @callback
    def _handle_update(self) -> None:
        """Write the state after a manager change."""
        self.async_write_ha_state()

    @property
    def is_on(self) -> bool | None:
        """Return True when at least one bound opening sensor is open."""
        openings = self._manager.rooms[self._room_id].opening_sensors
        if not openings:
            return None
        for entity_id in openings:
            state = self.hass.states.get(entity_id)
            if state is not None and state.state == "on":
                return True
        return False

    @property
    def extra_state_attributes(self) -> dict[str, list[str]]:
        """Expose the bound opening sensors."""
        return {"opening_sensors": list(self._manager.rooms[self._room_id].opening_sensors)}
