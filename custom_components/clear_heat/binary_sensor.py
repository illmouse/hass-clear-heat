"""Read-only opening diagnostics; no window heating policy."""

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.helpers.device_registry import DeviceInfo

from .const import DOMAIN


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([WindowOpenSensor(entry.runtime_data)])


class WindowOpenSensor(BinarySensorEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_translation_key = "window_open"
    _attr_device_class = BinarySensorDeviceClass.WINDOW

    def __init__(self, room):
        self.room = room
        self._attr_unique_id = f"{DOMAIN}_{room.entry_id}_window_open"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, room.entry_id)})

    async def async_added_to_hass(self):
        self.async_on_remove(self.room.async_add_listener(self.async_write_ha_state))

    @property
    def is_on(self):
        states = [
            self.hass.states.get(entity) for entity in self.room.config.opening_sensors
        ]
        if any(state is not None and state.state == "on" for state in states):
            return True
        if states and all(
            state is not None and state.state == "off" for state in states
        ):
            return False
        return None
