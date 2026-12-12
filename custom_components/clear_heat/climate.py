"""Standard heat/off climate contract for each room."""

from typing import ClassVar

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACMode,
)
from homeassistant.const import UnitOfTemperature
from homeassistant.helpers.device_registry import DeviceInfo

from .const import DOMAIN, NAME


class PresetModes(list):
    """Publish labels while accepting stable IDs in HA service validation."""

    def __init__(self, labels):
        super().__init__(labels.values())
        self.ids = frozenset(labels)

    def __contains__(self, value):
        return super().__contains__(value) or value in self.ids


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([RoomThermostat(entry.runtime_data)])


class RoomThermostat(ClimateEntity):
    _attr_has_entity_name = True
    _attr_name = None
    _attr_should_poll = False
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_hvac_modes: ClassVar = [HVACMode.HEAT, HVACMode.OFF]
    _attr_min_temp = 5.0
    _attr_max_temp = 30.0
    _attr_target_temperature_step = 0.5
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.PRESET_MODE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )

    def __init__(self, room):
        self.room = room
        self._attr_unique_id = f"{DOMAIN}_{room.entry_id}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, room.entry_id)},
            name=room.config.name,
            manufacturer=NAME,
            model="Room thermostat",
        )

    async def async_added_to_hass(self):
        self.room.entity_id = self.entity_id
        self.room.climate = self
        self.async_on_remove(self.room.async_add_listener(self.async_write_ha_state))
        self.room.notify()

    async def async_will_remove_from_hass(self):
        self.room.entity_id = None
        self.room.climate = None

    @property
    def available(self):
        return self.room.available

    @property
    def native_current_temperature(self):
        return self.room.temperature

    @property
    def native_target_temperature(self):
        return self.room.target_temperature

    @property
    def current_temperature(self):
        return self.native_current_temperature

    @property
    def target_temperature(self):
        return self.native_target_temperature

    @property
    def hvac_mode(self):
        return self.room.hvac_mode

    @property
    def hvac_action(self):
        return self.room.hvac_action

    def _preset_labels(self):
        ids = self.room.preset_options()
        labels = {"none": "none"}
        if "night" in ids:
            labels["night"] = "night"
        # Reserve IDs too: names must never redirect legacy service calls.
        reserved = set(ids)
        for preset_id in sorted(set(ids) - labels.keys()):
            name = self.room.presets[preset_id]["name"]
            label = name
            suffix = 2
            while label in labels.values() or (
                label in reserved and label != preset_id
            ):
                label = f"{name} ({suffix})"
                suffix += 1
            labels[preset_id] = label
        return {preset_id: labels[preset_id] for preset_id in ids}

    @property
    def preset_mode(self):
        return self._preset_labels().get(self.room.preset_id, "none")

    @property
    def preset_modes(self):
        return PresetModes(self._preset_labels())

    @property
    def extra_state_attributes(self):
        return {
            **{
                key: value
                for key, value in self.room.snapshot().items()
                if key
                in (
                    "heating_control_enabled",
                    "own_demand",
                    "participation",
                    "heating_allowed",
                    "decision_id",
                    "physical_actions",
                )
            },
            **self.room.thermal_diagnostics,
            "manual_temperature": self.room.manual_temperature,
            "errors": dict(self.room.errors),
            "command_status": self.room.command_status,
            "thermostats": self.room.config.thermostats,
            "temperature_sensor": self.room.config.temperature_sensor,
            "temperature_inputs": self.room.config.inputs,
            "opening_sensors": self.room.config.opening_sensors,
        }

    async def async_set_temperature(self, **kwargs):
        await self.room.async_set_temperature(
            kwargs.get("temperature"), kwargs.get("hvac_mode"), context=self._context
        )

    async def async_set_hvac_mode(self, hvac_mode):
        await self.room.async_set_temperature(
            hvac_mode=hvac_mode, context=self._context
        )

    async def async_set_preset_mode(self, preset_mode):
        labels = self._preset_labels()
        preset_id = (
            preset_mode
            if preset_mode in labels
            else next(
                (key for key, label in labels.items() if label == preset_mode),
                preset_mode,
            )
        )
        await self.room.async_set_preset(preset_id, context=self._context)

    async def async_turn_on(self):
        await self.async_set_hvac_mode(HVACMode.HEAT)

    async def async_turn_off(self):
        await self.async_set_hvac_mode(HVACMode.OFF)
