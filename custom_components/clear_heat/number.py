"""Native configuration numbers for each room's shared preset temperatures."""

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.const import EntityCategory, UnitOfTemperature
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.translation import async_get_translations

from .const import DOMAIN


async def async_setup_entry(hass, entry, async_add_entities):
    translations = await async_get_translations(
        hass, hass.config.language, "entity", {DOMAIN}
    )
    platform = RoomPresetNumbers(hass, entry, async_add_entities)
    platform.name_template = translations.get(
        f"component.{DOMAIN}.entity.number.preset_temperature.name",
        "Preset temperature {preset}",
    )
    entry.async_on_unload(platform.stop)
    platform.unsubscribe = platform.room.coordinator.async_add_listener(
        platform.changed
    )
    await platform.async_sync()


class RoomPresetNumbers:
    """Serialize catalog changes, including changes while HA is adding entities."""

    def __init__(self, hass, entry, async_add_entities):
        self.name_template = "Preset temperature {preset}"
        self.hass = hass
        self.entry = entry
        self.room = entry.runtime_data
        self.add_entities = async_add_entities
        self.entities = {}
        self.task = None
        self.dirty = False
        self.stopped = False
        self.unsubscribe = None
        self.prefix = f"{DOMAIN}_{self.room.entry_id}_preset_"

    @property
    def presets(self):
        coordinator = self.room.coordinator
        if coordinator.manager_entry_id is None:
            return self.room.presets
        return coordinator.presets

    def stop(self):
        self.stopped = True
        if self.unsubscribe is not None:
            self.unsubscribe()
            self.unsubscribe = None
        if self.task is not None:
            self.task.cancel()

    def changed(self):
        if self.stopped:
            return
        self.dirty = True
        if self.task is None:
            self.task = self.hass.async_create_task(self.async_process_changes())

    async def async_process_changes(self):
        try:
            while self.dirty and not self.stopped:
                self.dirty = False
                await self.async_sync()
        finally:
            self.task = None

    async def async_sync(self):
        for key, entity in tuple(self.entities.items()):
            if key not in self.presets and entity.added:
                await entity.async_remove()
                self.entities.pop(key)
                if self.stopped:
                    return

        # Include disabled entries and leftovers from previous platform sessions.
        registry = er.async_get(self.hass)
        for registered in tuple(
            er.async_entries_for_config_entry(registry, self.entry.entry_id)
        ):
            if (
                registered.domain == "number"
                and registered.platform == DOMAIN
                and registered.unique_id.startswith(self.prefix)
            ):
                key = registered.unique_id[len(self.prefix) :]
                if key in self.presets:
                    name = self.name_template.format(preset=self.presets[key]["name"])
                    if registered.original_name != name:
                        registry.async_update_entity(
                            registered.entity_id, original_name=name
                        )
                elif self.room.coordinator.manager_entry_id is not None:
                    registry.async_remove(registered.entity_id)
                    # Disabled entities never enter async_added_to_hass.
                    if registered.disabled_by is not None:
                        self.entities.pop(key, None)

        added = []
        for key in self.presets:
            entity = self.entities.get(key)
            if entity is None:
                entity = RoomPresetNumber(self, key)
                self.entities[key] = entity
                added.append(entity)
            elif entity.added:
                entity.async_write_ha_state()
        if added:
            self.add_entities(added)


class RoomPresetNumber(NumberEntity):
    """Edit one room mapping through the coordinator's single-writer API."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_entity_category = EntityCategory.CONFIG
    _attr_device_class = NumberDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_native_min_value = 5
    _attr_native_max_value = 30
    _attr_native_step = 0.5
    _attr_mode = NumberMode.BOX

    def __init__(self, platform, preset_id):
        self.preset_platform = platform
        self.room = platform.room
        self.preset_id = preset_id
        self.added = False
        self._attr_unique_id = f"{platform.prefix}{preset_id}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, self.room.entry_id)})

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.added = True
        self.preset_platform.changed()

    async def async_will_remove_from_hass(self):
        self.added = False
        await super().async_will_remove_from_hass()

    @property
    def name(self):
        preset = self.preset_platform.presets.get(self.preset_id, {}).get("name", "")
        return self.preset_platform.name_template.format(preset=preset)

    @property
    def available(self):
        coordinator = self.room.coordinator
        return (
            not self.preset_platform.stopped
            and coordinator.manager_entry_id is not None
            and self.preset_id in coordinator.presets
        )

    @property
    def native_value(self):
        preset = self.preset_platform.presets.get(self.preset_id, {})
        return preset.get("temperatures", {}).get(self.room.entry_id)

    async def async_set_native_value(self, value):
        if not self.available:
            raise HomeAssistantError("manager_unavailable")
        await self.room.coordinator.async_set_room_preset_temperature(
            self.preset_id, self.room.entry_id, value
        )
