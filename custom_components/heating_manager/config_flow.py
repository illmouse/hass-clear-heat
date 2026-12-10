"""Config and options flow of the Heating Manager integration."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.helpers.typing import Undefined
from homeassistant.util import slugify
import voluptuous as vol

from .const import (
    CONF_OPENING_SENSORS,
    CONF_ROOMS,
    CONF_ROOM_ID,
    CONF_ROOM_NAME,
    CONF_TARGET_TEMPERATURE,
    CONF_TEMPERATURE_SENSOR,
    CONF_THERMOSTATS,
    CONF_TEMPERATURE_INPUT,
    DEFAULT_PRESET_TEMPERATURE,
    DOMAIN,
    NAME,
    PRESET_MANUAL,
    PRESET_NIGHT,
    PRESET_NONE,
)
from .models import Preset

CONF_GLOBAL_PRESET = "global_preset"
CONF_PRESET_MODE = "preset_mode"
CONF_SELECTED_ROOM = "room"
CONF_SELECTED_PRESET = "preset"
MENU_ROOM = "room"
MENU_EDIT_ROOM = "edit_room"
MENU_DELETE_ROOM = "delete_room"
MENU_PRESET = "preset"
MENU_EDIT_PRESET = "edit_preset"
MENU_APPLY_PRESET = "apply_preset"
CONF_PRESET_OPTIONS = "preset_options"
CONF_DELETE_PRESET = "delete_preset"


def _room_schema(defaults: dict[str, Any] | None = None) -> vol.Schema:
    """Return the schema of one room definition.

    Only values that exist are passed as defaults: ``Undefined`` inside a
    schema default cannot be serialized and breaks the form with
    ``Unable to serialize to JSON``. An optional binding without a stored
    value therefore keeps no default at all.
    """
    defaults = defaults or {}
    fields: dict[Any, Any] = {
        vol.Required(
            CONF_ROOM_NAME, default=defaults.get(CONF_ROOM_NAME) or ""
        ): selector.TextSelector(),
        vol.Required(
            CONF_THERMOSTATS, default=defaults.get(CONF_THERMOSTATS, [])
        ): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="climate", multiple=True)
        ),
        vol.Required(
            CONF_TEMPERATURE_SENSOR,
            default=defaults.get(CONF_TEMPERATURE_SENSOR) or vol.UNDEFINED,
        ): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="sensor", device_class="temperature")
        ),
        vol.Optional(
            CONF_OPENING_SENSORS,
            default=defaults.get(CONF_OPENING_SENSORS, []),
        ): selector.EntitySelector(
            selector.EntitySelectorConfig(
                domain="binary_sensor",
                device_class=["door", "window", "opening"],
                multiple=True,
            )
        ),
        vol.Optional(
            CONF_TEMPERATURE_INPUT,
            default=defaults.get(CONF_TEMPERATURE_INPUT) or vol.UNDEFINED,
        ): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="number", device_class="temperature")
        ),
    }
    if CONF_TARGET_TEMPERATURE in defaults:
        fields[
            vol.Optional(
                CONF_TARGET_TEMPERATURE,
                default=defaults.get(
                    CONF_TARGET_TEMPERATURE, DEFAULT_PRESET_TEMPERATURE
                ),
            )
        ] = selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=5.0, max=30.0, step=0.5, unit_of_measurement="°C"
            )
        )
    if CONF_PRESET_MODE in defaults:
        fields[
            vol.Optional(
                CONF_PRESET_MODE, default=defaults.get(CONF_PRESET_MODE)
            )
        ] = selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=defaults.get(CONF_PRESET_OPTIONS, []),
                mode=selector.SelectSelectorMode.DROPDOWN,
            )
        )
    return vol.Schema(fields)


def _slug(value: str) -> str:
    """Return a stable id for a user supplied room or preset name."""
    return slugify(value) or "room"


def _scalar_defaults(
    raw: dict[str, Any], sentinel: Any | Undefined = Undefined
) -> dict[str, Any]:
    """Keep only scalar user input, dropping ``None`` and section markers."""
    return {
        key: value
        for key, value in raw.items()
        if value is not None and isinstance(value, str | int | float)
        and value is not sentinel
    }


def _room_form_defaults(
    stored_room: dict[str, Any], user_input: dict[str, Any]
) -> dict[str, Any]:
    """Return the form defaults of a room after a rejected submit.

    The bindings come from the stored room, so a section that the submitted
    input did not carry, such as the opening sensors, is not lost from the
    form.
    """
    defaults = {
        CONF_ROOM_NAME: stored_room.get(CONF_ROOM_NAME),
        CONF_THERMOSTATS: list(stored_room.get(CONF_THERMOSTATS) or []),
        CONF_TEMPERATURE_SENSOR: stored_room.get(CONF_TEMPERATURE_SENSOR),
        CONF_OPENING_SENSORS: list(stored_room.get(CONF_OPENING_SENSORS) or []),
        CONF_TEMPERATURE_INPUT: stored_room.get(CONF_TEMPERATURE_INPUT),
    }
    for key in (
        CONF_THERMOSTATS,
        CONF_OPENING_SENSORS,
        CONF_TARGET_TEMPERATURE,
        CONF_PRESET_MODE,
        CONF_PRESET_OPTIONS,
    ):
        if key in user_input and user_input[key] is not None:
            defaults[key] = user_input[key]
    return defaults


class HeatingManagerConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up the integration and its first room."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Create the entry together with the first room."""
        if user_input is not None:
            if self._async_current_entries():
                return self.async_abort(reason="single_instance_allowed")
            room = dict(user_input)
            room[CONF_ROOM_ID] = _slug(room[CONF_ROOM_NAME])
            return self.async_create_entry(title=NAME, data={CONF_ROOMS: [room]})
        return self.async_show_form(step_id="user", data_schema=_room_schema())

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> HeatingManagerOptionsFlow:
        """Return the options flow."""
        return HeatingManagerOptionsFlow()


class HeatingManagerOptionsFlow(OptionsFlowWithReload):
    """Manage rooms, the global presets and their application."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose what to edit."""
        return self.async_show_menu(
            step_id="init",
            menu_options=[
                MENU_ROOM,
                MENU_EDIT_ROOM,
                MENU_DELETE_ROOM,
                MENU_PRESET,
                MENU_EDIT_PRESET,
                MENU_APPLY_PRESET,
            ],
        )

    async def async_step_room(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Add a room to the integration."""
        if user_input is not None:
            rooms = self._rooms()
            room = _scalar_defaults(dict(user_input))
            room_id = self._unique_room_id(room[CONF_ROOM_NAME], rooms)
            room[CONF_ROOM_ID] = room_id
            rooms.append(room)
            self._async_store_rooms(rooms)
            self._adopt_preset_target(room_id)
            return self.async_create_entry(title="", data=self.config_entry.options)
        return self.async_show_form(step_id=MENU_ROOM, data_schema=_room_schema())

    async def async_step_edit_room(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pick a room to edit."""
        if not self._rooms():
            return self.async_abort(reason="no_rooms")
        if user_input is not None:
            self._selected_room_id = user_input[CONF_SELECTED_ROOM]
            return await self.async_step_edit_room_settings()
        return self.async_show_form(
            step_id=MENU_EDIT_ROOM, data_schema=self._room_picker_schema()
        )

    async def async_step_edit_room_settings(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change every setting of the selected room.

        The form carries the bindings stored in the config entry and the
        target temperature and preset the room currently follows, so the
        whole room is edited in one place.
        """
        rooms = self._rooms()
        index = self._room_index(rooms, self._selected_room_id)
        if index is None:
            return self.async_abort(reason="room_not_found")
        room_id = rooms[index][CONF_ROOM_ID]
        # The form starts from the stored bindings, so a wrong value can be
        # corrected instead of being retyped. Markers carry no defaults, so the
        # same settings are repeated in the step description.
        field_defaults = {
            CONF_ROOM_NAME: rooms[index].get(CONF_ROOM_NAME),
            CONF_THERMOSTATS: list(rooms[index].get(CONF_THERMOSTATS) or []),
            CONF_TEMPERATURE_SENSOR: rooms[index].get(CONF_TEMPERATURE_SENSOR),
            CONF_OPENING_SENSORS: list(rooms[index].get(CONF_OPENING_SENSORS) or []),
            CONF_TEMPERATURE_INPUT: rooms[index].get(CONF_TEMPERATURE_INPUT),
            CONF_TARGET_TEMPERATURE: self._room_target(room_id),
            CONF_PRESET_MODE: self._room_preset(room_id),
            CONF_PRESET_OPTIONS: self._preset_picker_options(),
        }
        field_defaults.update(_scalar_defaults(user_input or {}))
        if user_input is not None:
            return await self._async_save_room(rooms, index, room_id, user_input)
        return self.async_show_form(
            step_id="edit_room_settings",
            data_schema=_room_schema(field_defaults),
            description_placeholders=self._room_placeholders(room_id),
        )

    async def _async_save_room(
        self,
        rooms: list[dict[str, Any]],
        index: int,
        room_id: str,
        user_input: dict[str, Any],
    ) -> ConfigFlowResult:
        """Store the edited room and apply its target temperature and preset."""
        updated = _scalar_defaults(dict(user_input))
        updated[CONF_THERMOSTATS] = list(user_input.get(CONF_THERMOSTATS) or [])
        updated[CONF_OPENING_SENSORS] = list(
            user_input.get(CONF_OPENING_SENSORS) or []
        )
        if not updated[CONF_THERMOSTATS]:
            return self.async_show_form(
                step_id="edit_room_settings",
                data_schema=_room_schema(_room_form_defaults(rooms[index], user_input)),
                errors={"base": "no_thermostats"},
                description_placeholders=self._room_placeholders(room_id),
            )
        updated[CONF_ROOM_ID] = room_id
        rooms[index] = updated
        await self._async_apply_room_runtime(
            room_id,
            user_input.get(CONF_PRESET_MODE),
            user_input.get(CONF_TARGET_TEMPERATURE),
        )
        self._async_store_rooms(rooms)
        return self.async_create_entry(title="", data=self.config_entry.options)

    async def _async_apply_room_runtime(
        self,
        room_id: str,
        preset_mode: str | None,
        target_temperature: Any,
    ) -> None:
        """Apply the preset and the target picked in the room form.

        The chosen preset decides the target, so a preset switch without a
        temperature change is enough to move the room. ``manual`` keeps the
        temperature entered in the form.
        """
        manager = self._manager()
        if manager is None:
            return
        if preset_mode == PRESET_MANUAL:
            if _is_number(target_temperature):
                await manager.async_set_manual_temperature(
                    room_id, float(target_temperature)
                )
                await manager.async_push_target(room_id)
            return
        if preset_mode == PRESET_NONE:
            if _is_number(target_temperature):
                await manager.async_set_manual_temperature(
                    room_id, float(target_temperature)
                )
            await manager.async_clear_preset(room_id)
            return
        if preset_mode is not None and preset_mode in manager.presets:
            await manager.async_apply_preset(room_id, preset_mode)
        elif _is_number(target_temperature):
            await manager.async_set_manual_temperature(
                room_id, float(target_temperature)
            )
            await manager.async_push_target(room_id)

    def _room_target(self, room_id: str) -> float:
        """Return the target temperature the room currently follows."""
        manager = self._manager()
        runtime = None if manager is None else manager.runtime.get(room_id)
        if runtime is None:
            return DEFAULT_PRESET_TEMPERATURE
        return runtime.target_temperature

    def _room_preset(self, room_id: str) -> str:
        """Return the preset a room currently follows, as offered by the picker."""
        manager = self._manager()
        runtime = None if manager is None else manager.runtime.get(room_id)
        preset_id = None if runtime is None else runtime.preset_id
        if preset_id in (PRESET_MANUAL, PRESET_NONE):
            return str(preset_id)
        if manager is not None and preset_id in manager.presets:
            return preset_id
        return PRESET_NONE

    def _preset_picker_options(self) -> list[selector.SelectOptionDict]:
        """Return the preset choices of the room form."""
        options = [
            selector.SelectOptionDict(
                value=preset.preset_id, label=preset.name
            )
            for preset in self._stored_presets().values()
            if not preset.hidden
        ]
        options.append(
            selector.SelectOptionDict(
                value=PRESET_MANUAL, label="manual (current temperature)"
            )
        )
        options.append(
            selector.SelectOptionDict(value=PRESET_NONE, label="none (leave presets)")
        )
        return options

    def _room_placeholders(self, room_id: str) -> dict[str, str]:
        """Return the current settings shown in the room form description."""
        manager = self._manager()
        runtime = None if manager is None else manager.runtime.get(room_id)
        room = None if manager is None else manager.rooms.get(room_id)
        sensor = None if room is None else room.temperature_sensor
        temperature = None
        if sensor is not None:
            state = self.hass.states.get(sensor)
            if state is not None and state.state not in ("unknown", "unavailable"):
                temperature = state.state
        return {
            "current_thermostats": ", ".join(room.thermostats) if room else "-",
            "current_temperature_sensor": sensor or "-",
            "current_temperature_input": (
                room.temperature_input if room and room.temperature_input else "-"
            ),
            "current_opening_sensors": (
                ", ".join(room.opening_sensors)
                if room and room.opening_sensors
                else "-"
            ),
            "current_target": (
                f"{runtime.target_temperature:g}" if runtime else "-"
            ),
            "current_preset": (
                runtime.preset_id if runtime and runtime.preset_id else "-"
            ),
            "current_temperature": temperature or "-",
        }

    async def async_step_delete_room(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Remove a room with its device and entities."""
        if not self._rooms():
            return self.async_abort(reason="no_rooms")
        if user_input is not None:
            room_id = user_input[CONF_SELECTED_ROOM]
            rooms = [
                room for room in self._rooms() if room[CONF_ROOM_ID] != room_id
            ]
            self._async_store_rooms(rooms)
            return self.async_create_entry(title="", data=self.config_entry.options)
        return self.async_show_form(
            step_id=MENU_DELETE_ROOM, data_schema=self._room_picker_schema()
        )

    async def async_step_preset(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Add a preset and its temperature for every configured room."""
        preset_name = (user_input or {}).get("name")
        if user_input is not None and preset_name is not None:
            preset = Preset(
                preset_id=self._unique_preset_id(preset_name),
                name=preset_name,
                temperatures={
                    room[CONF_ROOM_ID]: float(user_input[room[CONF_ROOM_ID]])
                    for room in self.config_entry.data.get(CONF_ROOMS, [])
                    if _is_number(user_input.get(room[CONF_ROOM_ID]))
                },
            )
            presets = self._stored_presets()
            presets[preset.preset_id] = preset
            await self._async_save_presets(presets)
            return self.async_create_entry(title="", data=self.config_entry.options)
        return self.async_show_form(
            step_id=MENU_PRESET,
            data_schema=self._preset_schema(_scalar_defaults(user_input or {})),
        )

    async def async_step_edit_preset(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pick a preset to edit."""
        if not self._editable_presets():
            return self.async_abort(reason="no_presets")
        if user_input is not None:
            self._selected_preset_id = user_input[CONF_SELECTED_PRESET]
            return await self.async_step_edit_preset_settings()
        return self.async_show_form(
            step_id=MENU_EDIT_PRESET, data_schema=self._preset_picker_schema()
        )

    async def async_step_edit_preset_settings(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the name and the per-room temperatures of a preset.

        The temperatures are the values the preset carries for each room, so
        the form shows what the rooms receive when the preset is applied.
        """
        presets = self._stored_presets()
        preset = presets.get(self._selected_preset_id)
        if preset is None:
            return self.async_abort(reason="preset_not_found")
        if user_input is not None:
            return await self._async_save_preset(preset, user_input)
        defaults = {
            "name": preset.name,
            CONF_DELETE_PRESET: False,
            **{
                room[CONF_ROOM_ID]: preset.temperatures.get(
                    room[CONF_ROOM_ID], DEFAULT_PRESET_TEMPERATURE
                )
                for room in self._rooms()
            },
        }
        return self.async_show_form(
            step_id="edit_preset_settings",
            data_schema=self._edit_preset_schema(defaults),
            description_placeholders={
                "preset_name": preset.name,
                "preset_rooms": ", ".join(
                    f"{self._room_name(room_id)} {value:g}"
                    for room_id, value in preset.temperatures.items()
                )
                or "-",
            },
        )

    async def _async_save_preset(
        self, preset: Preset, user_input: dict[str, Any]
    ) -> ConfigFlowResult:
        """Store the edited preset, or remove it, and update the rooms using it."""
        manager = self._manager()
        if manager is None:
            return self.async_abort(reason="not_loaded")
        presets = self._stored_presets()
        if user_input.get(CONF_DELETE_PRESET):
            return await self._async_delete_preset(preset)
        preset_name = str(user_input.get("name") or preset.name).strip()
        preset.name = preset_name or preset.name
        preset.temperatures = {
            room[CONF_ROOM_ID]: float(user_input[room[CONF_ROOM_ID]])
            for room in self._rooms()
            if _is_number(user_input.get(room[CONF_ROOM_ID]))
        }
        presets[preset.preset_id] = preset
        await self._async_save_presets(presets)
        await self._async_refresh_rooms_on_preset(preset.preset_id)
        return self.async_create_entry(title="", data=self.config_entry.options)

    async def _async_delete_preset(self, preset: Preset) -> ConfigFlowResult:
        """Remove a preset and move the rooms using it out of the presets."""
        manager = self._manager()
        if manager is None:
            return self.async_abort(reason="not_loaded")
        rooms_using = [
            room_id
            for room_id, runtime in manager.runtime.items()
            if runtime.preset_id == preset.preset_id
        ]
        for room_id in rooms_using:
            await manager.async_clear_preset(room_id)
        presets = {
            preset_id: stored
            for preset_id, stored in self._stored_presets().items()
            if preset_id != preset.preset_id
        }
        await self._async_save_presets(presets)
        return self.async_create_entry(title="", data=self.config_entry.options)

    async def _async_refresh_rooms_on_preset(self, preset_id: str) -> None:
        """Push the new temperatures to the rooms that follow the preset."""
        manager = self._manager()
        if manager is None:
            return
        for room_id, runtime in list(manager.runtime.items()):
            if runtime.preset_id == preset_id:
                await manager.async_apply_preset(room_id, preset_id)

    def _editable_presets(self) -> list[Preset]:
        """Return the presets a user can rename or change."""
        return [
            preset
            for preset in self._stored_presets().values()
            if not preset.hidden
        ]

    def _preset_picker_schema(self) -> vol.Schema:
        """Return the schema that picks one of the stored presets."""
        return vol.Schema(
            {
                vol.Required(CONF_SELECTED_PRESET): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=[
                            selector.SelectOptionDict(
                                value=preset.preset_id, label=preset.name
                            )
                            for preset in self._editable_presets()
                        ]
                    )
                )
            }
        )

    def _edit_preset_schema(self, defaults: dict[str, Any]) -> vol.Schema:
        """Return the schema that edits a preset and its temperatures."""
        fields: dict[Any, Any] = {
            vol.Required("name", default=defaults["name"]): selector.TextSelector(),
        }
        for room in self._rooms():
            room_id = room[CONF_ROOM_ID]
            fields[
                vol.Optional(
                    room_id,
                    default=defaults.get(room_id, DEFAULT_PRESET_TEMPERATURE),
                )
            ] = selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=5.0, max=30.0, step=0.5, unit_of_measurement="°C"
                )
            )
        fields[vol.Optional(CONF_DELETE_PRESET, default=False)] = (
            selector.BooleanSelector()
        )
        return vol.Schema(fields)

    def _room_name(self, room_id: str) -> str:
        """Return the configured name of a room."""
        for room in self._rooms():
            if room[CONF_ROOM_ID] == room_id:
                return room.get(CONF_ROOM_NAME) or room_id
        return room_id

    async def async_step_apply_preset(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Apply a stored preset to every room and push it to the thermostats."""
        manager = self._manager()
        preset_id = (user_input or {}).get(CONF_GLOBAL_PRESET)
        if user_input is not None and preset_id is not None and manager is not None:
            await manager.async_apply_preset_to_all(preset_id)
            return self.async_create_entry(title="", data=self.config_entry.options)
        return self.async_show_form(
            step_id=MENU_APPLY_PRESET, data_schema=self._apply_schema()
        )

    def _rooms(self) -> list[dict[str, Any]]:
        """Return a mutable copy of the configured rooms."""
        return [dict(room) for room in self.config_entry.data.get(CONF_ROOMS, [])]

    def _async_store_rooms(self, rooms: list[dict[str, Any]]) -> None:
        """Write the room list into the config entry."""
        self.hass.config_entries.async_update_entry(
            self.config_entry, data={**self.config_entry.data, CONF_ROOMS: rooms}
        )

    @staticmethod
    def _room_index(rooms: list[dict[str, Any]], room_id: str | None) -> int | None:
        """Return the position of a room in the room list."""
        for index, room in enumerate(rooms):
            if room[CONF_ROOM_ID] == room_id:
                return index
        return None

    def _room_picker_schema(self) -> vol.Schema:
        """Return the schema that picks one of the configured rooms."""
        return vol.Schema(
            {
                vol.Required(CONF_SELECTED_ROOM): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=[
                            selector.SelectOptionDict(
                                value=room[CONF_ROOM_ID],
                                label=room.get(CONF_ROOM_NAME) or room[CONF_ROOM_ID],
                            )
                            for room in self._rooms()
                        ]
                    )
                )
            }
        )

    def _manager(self):
        """Return the running manager, if the integration is set up."""
        return self.hass.data.get(DOMAIN, {}).get(self.config_entry.entry_id)

    def _stored_presets(self) -> dict[str, Preset]:
        """Return the currently stored presets."""
        manager = self._manager()
        if manager is not None:
            return dict(manager.presets)
        return {
            PRESET_MANUAL: Preset(PRESET_MANUAL, PRESET_MANUAL, hidden=True),
            PRESET_NIGHT: Preset(PRESET_NIGHT, PRESET_NIGHT),
        }

    def _adopt_preset_target(self, room_id: str) -> None:
        """Give a newly added room the target of the active presets."""
        manager = self._manager()
        if manager is None:
            return
        for preset in manager.presets.values():
            if room_id not in preset.temperatures:
                preset.temperatures[room_id] = DEFAULT_PRESET_TEMPERATURE

    async def _async_save_presets(self, presets: dict[str, Preset]) -> None:
        """Write the presets into the integration store."""
        manager = self._manager()
        if manager is None:
            return
        await manager.async_set_presets(presets)

    def _preset_schema(self, defaults: dict[str, Any]) -> vol.Schema:
        """Return the schema for a new preset across all rooms."""
        fields: dict[Any, Any] = {vol.Required("name"): selector.TextSelector()}
        for room in self.config_entry.data.get(CONF_ROOMS, []):
            room_id = room[CONF_ROOM_ID]
            fields[
                vol.Optional(room_id, default=defaults.get(room_id, DEFAULT_PRESET_TEMPERATURE))
            ] = selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=5.0, max=30.0, step=0.5, unit_of_measurement="°C"
                )
            )
        return vol.Schema(fields)

    def _apply_schema(self) -> vol.Schema:
        """Return the schema that picks a preset to apply everywhere."""
        options = [
            selector.SelectOptionDict(value=preset.preset_id, label=preset.name)
            for preset in self._stored_presets().values()
            if not preset.hidden
        ]
        return vol.Schema(
            {
                vol.Required(CONF_GLOBAL_PRESET): selector.SelectSelector(
                    selector.SelectSelectorConfig(options=options)
                )
            }
        )

    def _unique_room_id(self, name: str, rooms: list[dict[str, Any]]) -> str:
        """Return a room id that is not used yet."""
        base = _slug(name)
        used = {room[CONF_ROOM_ID] for room in rooms}
        candidate, counter = base, 2
        while candidate in used:
            candidate = f"{base}_{counter}"
            counter += 1
        return candidate

    def _unique_preset_id(self, name: str) -> str:
        """Return a preset id that is not used yet and never hides the manual preset."""
        base = slugify(name) or "preset"
        used = set(self._stored_presets()) | {PRESET_MANUAL}
        candidate, counter = base, 2
        while candidate in used:
            candidate = f"{base}_{counter}"
            counter += 1
        return candidate


def _is_number(value: Any) -> bool:
    """Tell numbers apart from unselected form fields."""
    return isinstance(value, int | float) and not isinstance(value, bool)
