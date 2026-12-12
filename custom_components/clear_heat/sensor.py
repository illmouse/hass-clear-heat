"""Room measurement and diagnostic sensors."""

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import EntityCategory, UnitOfTemperature
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo

from .const import DOMAIN


async def async_setup_entry(hass, entry, async_add_entities):
    enabled = (
        entry.runtime_data.config.estimate_expected_heating
        or entry.runtime_data.config.adaptive_early_stop
    )
    registry = er.async_get(hass)
    for key in ("thermal_measurements", "thermal_learning_status"):
        entity_id = registry.async_get_entity_id(
            "sensor", DOMAIN, f"{DOMAIN}_{entry.entry_id}_{key}"
        )
        registered = registry.async_get(entity_id) if entity_id else None
        if registered is not None:
            if not enabled and registered.disabled_by is None:
                registry.async_update_entity(
                    entity_id, disabled_by=er.RegistryEntryDisabler.INTEGRATION
                )
            elif (
                enabled
                and registered.disabled_by == er.RegistryEntryDisabler.INTEGRATION
            ):
                registry.async_update_entity(entity_id, disabled_by=None)
    async_add_entities(
        [
            RoomSensor(entry.runtime_data, key)
            for key in (
                "room_temperature",
                "target_temperature",
                "thermostats",
                "forwarded_temperature",
                "expected_heating_rise",
                "stop_temperature",
                "thermal_measurements",
                "thermal_learning_status",
            )
        ]
    )


class RoomSensor(SensorEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, room, key):
        self.room, self.key = room, key
        self._attr_unique_id = f"{DOMAIN}_{room.entry_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, room.entry_id)})
        if key not in (
            "thermostats",
            "thermal_measurements",
            "thermal_learning_status",
        ):
            if key != "expected_heating_rise":
                self._attr_device_class = SensorDeviceClass.TEMPERATURE
            self._attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
            self._attr_state_class = SensorStateClass.MEASUREMENT
        if key in ("thermal_measurements", "thermal_learning_status"):
            self._attr_entity_registry_enabled_default = (
                room.config.estimate_expected_heating or room.config.adaptive_early_stop
            )
        if key == "thermal_learning_status":
            self._attr_device_class = SensorDeviceClass.ENUM
            self._attr_options = [
                "disabled",
                "unavailable",
                "idle",
                "collecting_heating",
                "waiting_for_peak",
                "waiting_for_cooldown",
            ]
        if key in (
            "thermal_measurements",
            "thermal_learning_status",
            "thermostats",
            "forwarded_temperature",
            "expected_heating_rise",
            "stop_temperature",
        ):
            self._attr_entity_category = EntityCategory.DIAGNOSTIC

    async def async_added_to_hass(self):
        self.async_on_remove(self.room.async_add_listener(self.async_write_ha_state))

    @property
    def native_value(self):
        if self.key in ("thermal_measurements", "thermal_learning_status"):
            return self.room.thermal_diagnostics[self.key]
        if self.key == "room_temperature":
            return self.room.temperature
        if self.key == "target_temperature":
            return self.room.target_temperature
        if self.key == "thermostats":
            return len(self.room.config.thermostats)
        if self.key in (
            "expected_heating_rise",
            "stop_temperature",
            "thermal_learning_status",
            "thermal_measurements",
        ):
            return self.room.thermal_diagnostics[self.key]
        inputs = self.room.config.inputs
        return (
            self.room._temperature(self.hass.states.get(inputs[0])) if inputs else None
        )

    @property
    def extra_state_attributes(self):
        if self.key in (
            "expected_heating_rise",
            "stop_temperature",
            "thermal_learning_status",
            "thermal_measurements",
        ):
            return self.room.thermal_diagnostics
        if self.key == "thermostats":
            return {"thermostats": self.room.config.thermostats}
        if self.key == "forwarded_temperature":
            return {"temperature_inputs": self.room.config.inputs}
        return None
