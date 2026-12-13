"""Read-only opening diagnostics; no window heating policy."""

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.helpers.device_registry import DeviceInfo

from .const import DOMAIN


async def async_setup_entry(hass, entry, async_add_entities):
    room = entry.runtime_data
    async_add_entities(
        [
            WindowOpenSensor(room),
            RoomDecisionSensor(room, "boiler_request"),
            RoomDecisionSensor(room, "opportunistic_heating"),
        ]
    )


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


class RoomDecisionSensor(BinarySensorEntity):
    """A room's part in the latest completed coordinator decision."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, room, key):
        self.room = room
        self._key = key
        self._attr_translation_key = key
        self._attr_unique_id = f"{DOMAIN}_{room.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, room.entry_id)})
        self._attr_icon = "mdi:fire" if key == "boiler_request" else "mdi:radiator"

    async def async_added_to_hass(self):
        self.async_on_remove(
            self.room.coordinator.async_add_listener(self.async_write_ha_state)
        )

    @property
    def available(self):
        return not self.room._stopped

    @property
    def is_on(self):
        if self.room.hvac_mode == "off" or not self.room.config.heating_control_enabled:
            return False
        coordinator = self.room.coordinator
        if (
            not coordinator.hass.is_running
            or coordinator.reloading_entries
            or coordinator._startup_reconciliation
            or not coordinator.manager_entry_id
            or not coordinator.boiler_entity
            or coordinator.room_decisions is None
        ):
            return None
        decision = coordinator.room_decisions.get(self.room.entry_id)
        if decision is None:
            return None
        return decision[0 if self._key == "boiler_request" else 1]
