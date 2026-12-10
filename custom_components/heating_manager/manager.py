"""Runtime model: rooms, thermostat bindings and the global presets."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
import logging
from typing import TYPE_CHECKING

from homeassistant.components.climate import DOMAIN as CLIMATE_DOMAIN
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event

from .const import (
    CONF_OPENING_SENSORS,
    CONF_PRESET_TEMPERATURES,
    CONF_ROOM_ID,
    CONF_ROOM_NAME,
    CONF_TEMPERATURE_SENSOR,
    CONF_THERMOSTATS,
    CONF_TEMPERATURE_INPUT,
    DEFAULT_PRESET_TEMPERATURE,
    PRESET_MANUAL,
    PRESET_NONE,
)
from .models import Preset

if TYPE_CHECKING:
    from .store import HeatingStore

_LOGGER = logging.getLogger(__name__)


@dataclass(slots=True)
class RoomConfig:
    """The bindings of one room thermostat."""

    room_id: str
    name: str
    thermostats: list[str]
    temperature_sensor: str | None
    opening_sensors: list[str]
    temperature_input: str | None = None

    def as_dict(self) -> dict:
        """Return the stored representation."""
        return {
            CONF_ROOM_ID: self.room_id,
            CONF_ROOM_NAME: self.name,
            CONF_THERMOSTATS: list(self.thermostats),
            CONF_TEMPERATURE_SENSOR: self.temperature_sensor,
            CONF_OPENING_SENSORS: list(self.opening_sensors),
            CONF_TEMPERATURE_INPUT: self.temperature_input,
        }

    @classmethod
    def from_dict(cls, data: dict) -> RoomConfig:
        """Build a room configuration from stored data."""
        thermostats = data.get(CONF_THERMOSTATS) or []
        if isinstance(thermostats, str):
            thermostats = [thermostats]
        return cls(
            room_id=data[CONF_ROOM_ID],
            name=data.get(CONF_ROOM_NAME) or data[CONF_ROOM_ID],
            thermostats=list(thermostats),
            temperature_sensor=data.get(CONF_TEMPERATURE_SENSOR),
            opening_sensors=list(data.get(CONF_OPENING_SENSORS) or []),
            temperature_input=data.get(CONF_TEMPERATURE_INPUT),
        )


@dataclass(slots=True)
class RoomRuntime:
    """The runtime state of one room."""

    config: RoomConfig
    preset_id: str = PRESET_MANUAL
    target_temperature: float = DEFAULT_PRESET_TEMPERATURE
    manual_temperature: float | None = None


class HeatingManager:
    """Owns the rooms, the global presets and the remote temperature forwarding."""

    def __init__(
        self,
        hass: HomeAssistant,
        rooms: list[RoomConfig],
        presets: list[Preset],
        *,
        store: HeatingStore | None = None,
    ) -> None:
        """Initialize the manager."""
        self.hass = hass
        self._store = store
        self.rooms: dict[str, RoomConfig] = {room.room_id: room for room in rooms}
        self.presets: dict[str, Preset] = {preset.preset_id: preset for preset in presets}
        self.runtime: dict[str, RoomRuntime] = {}
        # Last value written into the remote temperature input of a room.
        self.last_forwarded: dict[str, float] = {}
        self._listeners: list[callback] = []
        # Listeners that only care about one room.
        self._room_listeners: dict[str, list[callback]] = {}
        # Callbacks that remove the ``async_track_state_change_event`` subscriptions.
        self._unsubscribers: list[callback] = []

    @property
    def manual_preset(self) -> Preset:
        """Return the hidden manual preset, creating it on demand."""
        preset = self.presets.get(PRESET_MANUAL)
        if preset is None:
            preset = Preset(PRESET_MANUAL, PRESET_MANUAL, hidden=True)
            self.presets[PRESET_MANUAL] = preset
        return preset

    def visible_presets(self) -> list[Preset]:
        """Return the presets a user can pick."""
        return [preset for preset in self.presets.values() if not preset.hidden]

    def preset_options(self) -> list[str]:
        """Return the preset ids offered by the climate entities."""
        return [preset.name for preset in self.visible_presets()]

    def preset_id_by_name(self, name: str) -> str | None:
        """Return the id of the visible preset that carries a name."""
        for preset in self.visible_presets():
            if preset.name == name:
                return preset.preset_id
        return None

    def default_preset(self) -> Preset:
        """Return the preset used for rooms that have no target yet.

        It is the hidden manual preset: a room never starts on one of the
        user presets, those are switched deliberately.
        """
        return self.manual_preset

    def async_add_listener(self, listener: callback) -> callback:
        """Register a callback notified about preset and runtime changes."""
        self._listeners.append(listener)

        @callback
        def _remove_listener() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return _remove_listener

    def async_add_room_listener(self, room_id: str, listener: callback) -> callback:
        """Register a callback notified about changes of one room."""
        self._room_listeners.setdefault(room_id, []).append(listener)

        @callback
        def _remove_listener() -> None:
            listeners = self._room_listeners.get(room_id, [])
            if listener in listeners:
                listeners.remove(listener)

        return _remove_listener

    @callback
    def async_notify_listeners(self, room_ids: Iterable[str] | None = None) -> None:
        """Notify the listeners of the given rooms, or all of them by default."""
        if room_ids is None:
            for listener in list(self._listeners):
                listener()
            for room_id in list(self._room_listeners):
                self._notify_room(room_id)
            return
        for room_id in set(room_ids):
            self._notify_room(room_id)

    @callback
    def _notify_room(self, room_id: str) -> None:
        """Notify the listeners that follow a single room."""
        for listener in list(self._room_listeners.get(room_id, [])):
            listener()

    async def async_load_state(self) -> None:
        """Restore room runtime state from the store."""
        stored = self._store.runtime if self._store else {}
        default = self.default_preset()
        for room_id, config in self.rooms.items():
            data = stored.get(room_id, {})
            configured_target = default.temperature_for(room_id)
            stored_target = data.get("target_temperature")
            runtime = RoomRuntime(
                config=config,
                preset_id=data.get("preset_id", PRESET_MANUAL),
                target_temperature=float(
                    stored_target
                    if stored_target is not None
                    else self.manual_preset.temperature_for(
                        room_id, DEFAULT_PRESET_TEMPERATURE
                    )
                ),
                manual_temperature=(
                    float(data["manual_temperature"])
                    if data.get("manual_temperature") is not None
                    else None
                ),
            )
            if runtime.preset_id not in self.presets:
                runtime.preset_id = PRESET_MANUAL
            self.runtime[room_id] = runtime

    def async_schedule_save(self) -> None:
        """Persist the current room runtime state."""
        if self._store is None:
            return
        self._store.runtime = {
            room_id: {
                "preset_id": runtime.preset_id,
                "target_temperature": runtime.target_temperature,
                "manual_temperature": runtime.manual_temperature,
            }
            for room_id, runtime in self.runtime.items()
        }
        self._store.async_schedule_save()

    @callback
    def async_start(self) -> None:
        """Start watching the temperature sensors of all rooms."""
        sensors = [
            room.temperature_sensor
            for room in self.rooms.values()
            if room.temperature_sensor
        ]
        if sensors:
            self._unsubscribers.append(
                async_track_state_change_event(
                    self.hass, sensors, self._async_sensor_changed
                )
            )
        self.hass.async_create_task(self.async_forward_all_temperatures())

    @callback
    def async_stop(self) -> None:
        """Stop watching the sensors."""
        while self._unsubscribers:
            self._unsubscribers.pop()()
        self._listeners.clear()

    @callback
    def _async_sensor_changed(self, event: Event[EventStateChangedData]) -> None:
        """Forward a changed sensor value to the thermostats of its rooms."""
        entity_id = event.data["entity_id"]
        new_state = event.data.get("new_state")
        if new_state is None or new_state.state in ("unknown", "unavailable"):
            return
        self.hass.async_create_task(self.async_forward_temperatures(entity_id))
        self.async_notify_listeners(
            room.room_id for room in self.rooms_using_sensor(entity_id)
        )

    async def async_forward_all_temperatures(self) -> None:
        """Forward every room sensor to its thermostats."""
        for entity_id in {
            room.temperature_sensor
            for room in self.rooms.values()
            if room.temperature_sensor
        }:
            await self.async_forward_temperatures(entity_id)

    async def async_forward_temperatures(self, sensor_entity_id: str) -> None:
        """Write the sensor value into the temperature input of its rooms."""
        state = self.hass.states.get(sensor_entity_id)
        if state is None or state.state in ("unknown", "unavailable"):
            return
        try:
            value = float(state.state)
        except (TypeError, ValueError):
            return
        for room in self.rooms.values():
            if room.temperature_sensor != sensor_entity_id or not room.temperature_input:
                continue
            await self.async_set_temperature_input(room, value)

    async def async_set_temperature_input(self, room: RoomConfig, value: float) -> None:
        """Set a room's remote temperature input when the value actually changed."""
        current = self.hass.states.get(room.temperature_input)
        if current is not None and current.state not in ("unknown", "unavailable"):
            try:
                if round(float(current.state), 2) == round(value, 2):
                    return
            except (TypeError, ValueError):
                pass
        await self.hass.services.async_call(
            "number",
            "set_value",
            {"entity_id": room.temperature_input, "value": value},
            blocking=False,
        )
        self.last_forwarded[room.room_id] = round(value, 2)
        self.async_notify_listeners([room.room_id])

    async def async_apply_preset(self, room_id: str, preset_id: str) -> None:
        """Apply a preset to one room and push the target onto its thermostats."""
        runtime = self.runtime.get(room_id)
        if runtime is None:
            return
        preset = self.presets.get(preset_id) or self.presets.get(
            self.preset_id_by_name(preset_id) or ""
        )
        if preset is None:
            return
        # A preset without a value for the room falls back to that room's
        # manual temperature. Falling back to the target the room runs with
        # would keep the temperature when switching between such presets.
        await self.async_set_room_target(
            room_id,
            preset,
            self.manual_preset.temperature_for(room_id, DEFAULT_PRESET_TEMPERATURE),
            room_id,
        )

    async def async_apply_preset_to_all(self, preset_id: str) -> None:
        """Apply a preset to every room."""
        for room_id in list(self.runtime):
            await self.async_apply_preset(room_id, preset_id)

    async def async_set_room_target(
        self,
        room_id: str,
        preset: Preset,
        fallback: float,
        preset_room_id: str | None = None,
    ) -> None:
        """Store the target of a preset for one room and push it to the thermostats.

        ``preset_room_id`` is the room key inside the preset; it defaults to the
        room whose runtime state is changed.
        """
        runtime = self.runtime.get(room_id)
        if runtime is None:
            return
        target = preset.temperature_for(
            room_id if preset_room_id is None else preset_room_id, fallback
        )
        runtime.preset_id = preset.preset_id
        runtime.target_temperature = round(float(target), 2)
        self.async_schedule_save()
        self.async_notify_listeners([room_id])
        await self.async_push_target(room_id)

    async def async_set_manual_temperature(self, room_id: str, temperature: float) -> None:
        """Store a user-set temperature in the hidden manual preset."""
        runtime = self.runtime.get(room_id)
        if runtime is None:
            return
        value = round(float(temperature), 2)
        runtime.preset_id = PRESET_MANUAL
        runtime.target_temperature = value
        runtime.manual_temperature = value
        self.manual_preset.temperatures[room_id] = value
        self.async_schedule_save()
        self.async_notify_listeners([room_id])

    async def async_clear_preset(self, room_id: str) -> None:
        """Leave the presets of a room and restore its manually set temperature."""
        runtime = self.runtime.get(room_id)
        if runtime is None:
            return
        runtime.preset_id = PRESET_NONE
        # Without a manual value yet the room keeps the target it has now.
        if runtime.manual_temperature is not None:
            runtime.target_temperature = runtime.manual_temperature
        self.async_schedule_save()
        self.async_notify_listeners([room_id])
        await self.async_push_target(room_id)

    async def async_push_target(self, room_id: str) -> None:
        """Send the room target temperature to every bound thermostat."""
        runtime = self.runtime.get(room_id)
        if runtime is None or not runtime.config.thermostats:
            return
        await self.hass.services.async_call(
            CLIMATE_DOMAIN,
            "set_temperature",
            {
                "entity_id": runtime.config.thermostats,
                "temperature": runtime.target_temperature,
            },
            blocking=False,
        )

    async def async_flush(self) -> None:
        """Write the store to disk now."""
        if self._store is not None:
            self.async_schedule_save()
            await self._store.async_flush()

    async def async_set_presets(self, presets: dict[str, Preset]) -> None:
        """Replace the global presets and write them to disk.

        The store holds its own reference to the preset dict created during
        setup, so it is updated together with the manager to keep later saves
        consistent with the presets being served.
        """
        self.presets = presets
        if self._store is not None:
            self._store.presets = presets
        self.async_schedule_save()
        await self.async_flush()
        self.async_notify_listeners()

    @callback
    def async_remove_room(self, room_id: str) -> None:
        """Forget a removed room."""
        self.rooms.pop(room_id, None)
        self.runtime.pop(room_id, None)
        self.last_forwarded.pop(room_id, None)
        self._room_listeners.pop(room_id, None)
        self.manual_preset.temperatures.pop(room_id, None)

    def rooms_using_sensor(self, sensor_entity_id: str) -> Iterable[RoomConfig]:
        """Return the rooms bound to a sensor."""
        return [
            room for room in self.rooms.values() if room.temperature_sensor == sensor_entity_id
        ]
