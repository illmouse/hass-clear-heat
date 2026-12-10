"""Climate entities of the Heating Manager integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_state_change_event

from .const import (
    ATTR_OPENING_SENSORS,
    ATTR_PRESET,
    ATTR_PRESET_TEMPERATURES,
    ATTR_TARGET_TEMPERATURE,
    ATTR_TEMPERATURE_INPUT,
    ATTR_TEMPERATURE_SENSOR,
    ATTR_THERMOSTATS,
    DOMAIN,
    PRESET_MANUAL,
    PRESET_NONE,
)
from .manager import HeatingManager, RoomRuntime

SUPPORTED_HVAC_MODES = [HVACMode.OFF, HVACMode.HEAT]


def _preset_options(manager: HeatingManager) -> list[str]:
    """Return the presets plus the choice to leave them."""
    return [*manager.preset_options(), PRESET_NONE]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up one climate entity per configured room."""
    manager: HeatingManager = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        RoomThermostat(manager, room_id) for room_id in manager.rooms
    )


class RoomThermostat(ClimateEntity):
    """A room thermostat backed by one or more real TRVs."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_hvac_modes = SUPPORTED_HVAC_MODES
    _attr_min_temp = 5.0
    _attr_max_temp = 30.0
    _attr_target_temperature_step = 0.5

    def __init__(self, manager: HeatingManager, room_id: str) -> None:
        """Initialize the entity for a room."""
        self._manager = manager
        self._room_id = room_id
        self._attr_unique_id = f"{DOMAIN}_{room_id}"
        # The device already carries the room name, so the entity adds none.
        self._attr_name = None
        self._attr_preset_modes = _preset_options(manager)
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, room_id)})

    @property
    def _runtime(self) -> RoomRuntime:
        return self._manager.runtime[self._room_id]

    @property
    def supported_features(self) -> ClimateEntityFeature:
        """Support target temperature and presets."""
        return ClimateEntityFeature.TARGET_TEMPERATURE | ClimateEntityFeature.PRESET_MODE

    @property
    def native_current_temperature(self) -> float | None:
        """Return the temperature of the bound sensor."""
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

    @property
    def native_target_temperature(self) -> float | None:
        """Return the current target temperature."""
        return self._runtime.target_temperature

    @property
    def preset_mode(self) -> str | None:
        """Return the active user preset, if any.

        The hidden manual preset is not offered in the preset picker, so a
        room running on its own temperature has no preset: reporting the
        manual id would show a selection that does not exist.
        """
        preset_id = self._runtime.preset_id
        if preset_id == PRESET_MANUAL:
            return None
        # The entity offers preset names, so a renamed preset stays selected.
        preset = self._manager.presets.get(preset_id)
        if preset is not None and preset.name in self._attr_preset_modes:
            return preset.name
        return None

    @property
    def hvac_mode(self) -> HVACMode:
        """Mirror the mode of the bound real thermostat."""
        thermostat = self._first_thermostat()
        if thermostat is None:
            return HVACMode.OFF
        state = self.hass.states.get(thermostat)
        if state is None:
            return HVACMode.OFF
        if state.state in (HVACMode.OFF, "unknown", "unavailable"):
            return HVACMode.OFF
        return HVACMode.HEAT

    @property
    def hvac_action(self) -> HVACAction | None:
        """Mirror the action of the bound real thermostat."""
        thermostat = self._first_thermostat()
        if thermostat is None:
            return None
        state = self.hass.states.get(thermostat)
        if state is None:
            return None
        action = state.attributes.get("hvac_action")
        return HVACAction(action) if action in HVACAction else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose the settings the room runs with.

        The bindings, the active preset and the target temperature are what
        the room form edits, so they are readable on the entity itself.
        """
        room = self._manager.rooms[self._room_id]
        return {
            ATTR_PRESET: self.preset_mode,
            ATTR_TARGET_TEMPERATURE: self._runtime.target_temperature,
            ATTR_THERMOSTATS: list(room.thermostats),
            ATTR_TEMPERATURE_SENSOR: room.temperature_sensor,
            ATTR_TEMPERATURE_INPUT: room.temperature_input,
            ATTR_OPENING_SENSORS: list(room.opening_sensors),
            "manual_temperature": self._runtime.manual_temperature,
            ATTR_PRESET_TEMPERATURES: {
                preset.preset_id: preset.temperatures.get(self._room_id)
                for preset in self._manager.presets.values()
                if self._room_id in preset.temperatures
            },
        }

    def _first_thermostat(self) -> str | None:
        """Return the first bound real thermostat."""
        thermostats = self._manager.rooms[self._room_id].thermostats
        return thermostats[0] if thermostats else None

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Treat a manual target as the hidden manual preset."""
        temperature = kwargs.get(ATTR_TEMPERATURE)
        if temperature is None:
            return
        await self._manager.async_set_manual_temperature(self._room_id, float(temperature))
        await self._manager.async_push_target(self._room_id)
        self.async_write_ha_state()

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        """Apply a global preset to this room, or leave the presets."""
        if preset_mode in (PRESET_NONE, PRESET_MANUAL):
            await self._manager.async_clear_preset(self._room_id)
        else:
            # The entity offers preset names; the manager resolves the id.
            await self._manager.async_apply_preset(self._room_id, preset_mode)
        self.async_write_ha_state()

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Pass the HVAC mode to every bound thermostat."""
        thermostats = self._manager.rooms[self._room_id].thermostats
        if not thermostats:
            return
        await self.hass.services.async_call(
            "climate",
            "set_hvac_mode",
            {"entity_id": thermostats, "hvac_mode": hvac_mode},
            blocking=False,
        )
        self.async_write_ha_state()

    async def async_added_to_hass(self) -> None:
        """Subscribe to the bound sensors and thermostats."""
        self.async_on_remove(
            async_track_state_change_event(
                self.hass, self._tracked_entities(), self._handle_tracked_change
            )
        )
        self.async_on_remove(self._manager.async_add_listener(self._handle_manager_update))

    def _tracked_entities(self) -> list[str]:
        """Return every entity the entity state depends on."""
        room = self._manager.rooms[self._room_id]
        entities = list(room.thermostats) + list(room.opening_sensors)
        if room.temperature_sensor:
            entities.append(room.temperature_sensor)
        return entities

    @callback
    def _handle_tracked_change(self, _event) -> None:
        """Refresh the entity when a bound entity changes."""
        self._attr_preset_modes = _preset_options(self._manager)
        self.async_write_ha_state()

    @callback
    def _handle_manager_update(self) -> None:
        """Refresh the entity when presets are edited through the options flow."""
        self._attr_preset_modes = _preset_options(self._manager)
        self.async_write_ha_state()
