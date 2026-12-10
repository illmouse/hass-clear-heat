"""Sensor entities of the Heating Manager integration.

Each room device carries the temperature of the room sensor, the current
target temperature and two diagnostic sensors: the bound TRVs and the value
the integration last wrote into the remote temperature input.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfTemperature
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
    """Set up the sensor entities of every configured room."""
    manager: HeatingManager = hass.data[DOMAIN][entry.entry_id]
    entities: list[SensorEntity] = []
    for room_id in manager.rooms:
        entities.append(RoomTemperatureSensor(manager, room_id))
        entities.append(TargetTemperatureSensor(manager, room_id))
        entities.append(ThermostatCountSensor(manager, room_id))
        entities.append(ForwardedTemperatureSensor(manager, room_id))
    async_add_entities(entities)


class RoomSensor(SensorEntity):
    """Common behaviour of a sensor attached to a room device."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, manager: HeatingManager, room_id: str, key: str) -> None:
        """Initialize the sensor for a room."""
        self._manager = manager
        self._room_id = room_id
        self._attr_unique_id = f"{DOMAIN}_{room_id}_{key}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, room_id)})

    async def async_added_to_hass(self) -> None:
        """Refresh the sensor when the room changes."""
        self.async_on_remove(
            self._manager.async_add_room_listener(self._room_id, self._handle_room_update)
        )
        tracked = self._tracked_entities()
        if tracked:
            self.async_on_remove(
                async_track_state_change_event(
                    self.hass, tracked, self._handle_tracked_change
                )
            )

    def _tracked_entities(self) -> list[str]:
        """Return the entities the sensor state is derived from."""
        return []

    @callback
    def _handle_tracked_change(self, _event) -> None:
        """Write the state after a tracked entity changed."""
        self.async_write_ha_state()

    @callback
    def _handle_room_update(self) -> None:
        """Write the state after a manager change."""
        self.async_write_ha_state()


class RoomTemperatureSensor(RoomSensor):
    """The temperature measured by the sensor bound to the room."""

    _attr_name = "Температура комнаты"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, manager: HeatingManager, room_id: str) -> None:
        """Initialize the temperature sensor of a room."""
        super().__init__(manager, room_id, "room_temperature")

    async def async_added_to_hass(self) -> None:
        """Follow the room sensor as well as the room itself."""
        await super().async_added_to_hass()
        sensor = self._manager.rooms[self._room_id].temperature_sensor
        if sensor:
            self.async_on_remove(
                async_track_state_change_event(
                    self.hass, [sensor], self._handle_sensor_change
                )
            )

    @callback
    def _handle_sensor_change(self, _event) -> None:
        """Write the state after the room sensor changed."""
        self.async_write_ha_state()

    @property
    def native_value(self) -> float | None:
        """Return the value of the bound room sensor."""
        sensor = self._manager.rooms[self._room_id].temperature_sensor
        if not sensor:
            return None
        state = self.hass.states.get(sensor)
        if state is None or state.state in ("unknown", "unavailable"):
            return None
        try:
            return float(state.state)
        except (TypeError, ValueError):
            return None


class TargetTemperatureSensor(RoomSensor):
    """The target temperature the room currently follows."""

    _attr_name = "Заданная температура"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, manager: HeatingManager, room_id: str) -> None:
        """Initialize the target temperature sensor of a room."""
        super().__init__(manager, room_id, "target_temperature")

    @property
    def native_value(self) -> float | None:
        """Return the current target temperature."""
        runtime = self._manager.runtime.get(self._room_id)
        return None if runtime is None else runtime.target_temperature


class ThermostatCountSensor(RoomSensor):
    """Diagnostic sensor listing the real thermostats of the room."""

    _attr_name = "Привязанные термостаты"
    _attr_icon = "mdi:radiator"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, manager: HeatingManager, room_id: str) -> None:
        """Initialize the diagnostic sensor of a room."""
        super().__init__(manager, room_id, "thermostats")

    @property
    def native_value(self) -> int:
        """Return the number of bound thermostats."""
        return len(self._manager.rooms[self._room_id].thermostats)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose the bindings of the room."""
        room = self._manager.rooms[self._room_id]
        return {
            "thermostats": list(room.thermostats),
            "temperature_sensor": room.temperature_sensor,
            "temperature_input": room.temperature_input,
        }


class ForwardedTemperatureSensor(RoomSensor):
    """Diagnostic sensor showing the last forwarded remote temperature."""

    _attr_name = "Переданная температура"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, manager: HeatingManager, room_id: str) -> None:
        """Initialize the forwarding diagnostic sensor of a room."""
        super().__init__(manager, room_id, "forwarded_temperature")

    def _tracked_entities(self) -> list[str]:
        """Follow the temperature input the value is read from."""
        input_entity = self._manager.rooms[self._room_id].temperature_input
        return [input_entity] if input_entity else []

    @property
    def native_value(self) -> float | None:
        """Return the value currently held by the temperature input."""
        input_entity = self._manager.rooms[self._room_id].temperature_input
        if not input_entity:
            return None
        state = self.hass.states.get(input_entity)
        if state is None or state.state in ("unknown", "unavailable"):
            return None
        try:
            return float(state.state)
        except (TypeError, ValueError):
            return None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose the configured target of the forwarding."""
        return {"configured_target": self._manager.rooms[self._room_id].temperature_input}
