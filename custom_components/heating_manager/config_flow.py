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
from homeassistant.helpers.typing import UNDEFINED, UndefinedType
from homeassistant.util import slugify
import voluptuous as vol

from .const import (
    CONF_OPENING_SENSORS,
    CONF_ROOMS,
    CONF_ROOM_ID,
    CONF_ROOM_NAME,
    CONF_TEMPERATURE_SENSOR,
    CONF_THERMOSTATS,
    CONF_TEMPERATURE_INPUT,
    DEFAULT_PRESET_TEMPERATURE,
    DOMAIN,
    NAME,
    PRESET_MANUAL,
    PRESET_NIGHT,
)
from .models import Preset

CONF_GLOBAL_PRESET = "global_preset"
MENU_PRESET = "preset"
MENU_APPLY_PRESET = "apply_preset"


def _room_schema(
    defaults: dict[str, Any] | None = None,
    *,
    name_default: str | UndefinedType = UNDEFINED,
) -> vol.Schema:
    """Return the schema of one room definition."""
    defaults = defaults or {}
    return vol.Schema(
        {
            vol.Required(
                CONF_ROOM_NAME, default=name_default
            ): selector.TextSelector(),
            vol.Required(
                CONF_THERMOSTATS, default=defaults.get(CONF_THERMOSTATS, [])
            ): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="climate", multiple=True)
            ),
            vol.Required(
                CONF_TEMPERATURE_SENSOR,
                default=defaults.get(CONF_TEMPERATURE_SENSOR),
            ): selector.EntitySelector(
                selector.EntitySelectorConfig(
                    domain="sensor", device_class="temperature"
                )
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
                default=defaults.get(CONF_TEMPERATURE_INPUT),
            ): selector.EntitySelector(
                selector.EntitySelectorConfig(
                    domain="number", device_class="temperature"
                )
            ),
        }
    )


def _slug(value: str) -> str:
    """Return a stable id for a user supplied room or preset name."""
    return slugify(value) or "room"


def _scalar_defaults(
    raw: dict[str, Any], sentinel: Any | UndefinedType = UNDEFINED
) -> dict[str, Any]:
    """Keep only scalar user input, dropping ``None`` and section markers."""
    return {
        key: value
        for key, value in raw.items()
        if value is not None and isinstance(value, str | int | float)
        and value is not sentinel
    }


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
            step_id="init", menu_options=["room", MENU_PRESET, MENU_APPLY_PRESET]
        )

    async def async_step_room(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Add a room to the integration."""
        if user_input is not None:
            rooms = [dict(room) for room in self.config_entry.data.get(CONF_ROOMS, [])]
            room = _scalar_defaults(dict(user_input))
            room_id = self._unique_room_id(room[CONF_ROOM_NAME], rooms)
            room[CONF_ROOM_ID] = room_id
            rooms.append(room)
            self.hass.config_entries.async_update_entry(
                self.config_entry, data={**self.config_entry.data, CONF_ROOMS: rooms}
            )
            self._adopt_preset_target(room_id)
            return self.async_create_entry(title="", data=self.config_entry.options)
        return self.async_show_form(step_id="room", data_schema=_room_schema())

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
        manager.presets = presets
        manager.async_schedule_save()
        await manager.async_flush()
        manager.async_notify_listeners()

    def _preset_schema(self, defaults: dict[str, Any]) -> vol.Schema:
        """Return the schema for a new preset across all rooms."""
        fields: dict[Any, Any] = {
            vol.Required("name", default=defaults.get("name", UNDEFINED)): selector.TextSelector()
        }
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
