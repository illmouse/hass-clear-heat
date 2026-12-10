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
    DOMAIN,
    NAME,
    PRESET_MANUAL,
    PRESET_NIGHT,
)
from .models import Preset


def _room_schema(defaults: dict[str, Any] | None = None) -> vol.Schema:
    """Return the schema of one room definition."""
    defaults = defaults or {}
    return vol.Schema(
        {
            vol.Required(
                CONF_ROOM_NAME, default=defaults.get(CONF_ROOM_NAME, "")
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
                selector.EntitySelectorConfig(domain="number")
            ),
        }
    )


def _slug(value: str) -> str:
    """Return a stable id for a user supplied room or preset name."""
    return slugify(value) or "room"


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
    """Manage rooms and the global presets."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose what to edit."""
        return self.async_show_menu(step_id="init", menu_options=["room", "preset"])

    async def async_step_room(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Add a room to the integration."""
        if user_input is not None:
            rooms = list(self.config_entry.data.get(CONF_ROOMS, []))
            room = dict(user_input)
            room[CONF_ROOM_ID] = _slug(room[CONF_ROOM_NAME])
            rooms.append(room)
            self.hass.config_entries.async_update_entry(
                self.config_entry, data={**self.config_entry.data, CONF_ROOMS: rooms}
            )
            return self.async_create_entry(title="", data=self.config_entry.options)
        return self.async_show_form(step_id="room", data_schema=_room_schema())

    async def async_step_preset(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Add a preset and its temperature for every configured room."""
        if user_input is not None:
            presets = self._stored_presets()
            preset = Preset(
                preset_id=_slug(user_input["name"]),
                name=user_input["name"],
                temperatures={
                    room[CONF_ROOM_ID]: float(user_input[room[CONF_ROOM_ID]])
                    for room in self.config_entry.data.get(CONF_ROOMS, [])
                    if user_input.get(room[CONF_ROOM_ID]) is not None
                },
            )
            presets[preset.preset_id] = preset
            await self._async_save_presets(presets)
            return self.async_create_entry(title="", data=self.config_entry.options)
        return self.async_show_form(step_id="preset", data_schema=self._preset_schema())

    def _stored_presets(self) -> dict[str, Preset]:
        """Return the currently stored presets."""
        manager = self.hass.data.get(DOMAIN, {}).get(self.config_entry.entry_id)
        if manager is not None:
            return dict(manager.presets)
        return {
            PRESET_MANUAL: Preset(PRESET_MANUAL, PRESET_MANUAL, hidden=True),
            PRESET_NIGHT: Preset(PRESET_NIGHT, PRESET_NIGHT),
        }

    async def _async_save_presets(self, presets: dict[str, Preset]) -> None:
        """Write the presets into the integration store."""
        manager = self.hass.data.get(DOMAIN, {}).get(self.config_entry.entry_id)
        if manager is None:
            return
        manager.presets = presets
        manager.async_schedule_save()
        await manager.async_flush()

    def _preset_schema(self) -> vol.Schema:
        """Return the schema for a new preset across all rooms."""
        fields: dict[Any, Any] = {vol.Required("name"): selector.TextSelector()}
        for room in self.config_entry.data.get(CONF_ROOMS, []):
            fields[vol.Required(room[CONF_ROOM_ID], default=18.0)] = selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=5.0, max=30.0, step=0.5, unit_of_measurement="degC"
                )
            )
        return vol.Schema(fields)
