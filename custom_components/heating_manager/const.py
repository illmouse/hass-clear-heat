"""Constants for the Heating Manager integration."""

from __future__ import annotations

DOMAIN = "heating_manager"
NAME = "Heating Manager"

# Config entry data keys.
CONF_ROOMS = "rooms"

# Keys inside one room definition.
CONF_ROOM_ID = "room_id"
CONF_ROOM_NAME = "name"
CONF_THERMOSTATS = "thermostats"
CONF_TEMPERATURE_SENSOR = "temperature_sensor"
CONF_OPENING_SENSORS = "opening_sensors"
# Runtime setting of a room, edited through the room form.
CONF_TARGET_TEMPERATURE = "target_temperature"

# Keys inside one preset definition.
CONF_PRESET_ID = "preset_id"
CONF_PRESET_NAME = "name"
CONF_PRESET_HIDDEN = "hidden"
CONF_PRESET_TEMPERATURES = "temperatures"

# Built-in presets. ``manual`` is maintained by the integration itself and
# is hidden from the preset picker. It is also the fallback of every room:
# a room falls back to its own manual temperature, never to a user preset.
PRESET_MANUAL = "manual"
PRESET_NIGHT = "night"
# State of a room that keeps its temperature without an active preset.
# Home Assistant sends this value from the preset picker to leave a preset.
PRESET_NONE = "none"
# ``night`` is only created as a starting preset, it is not a built-in state
# the rooms fall back to.
BUILTIN_PRESETS = (PRESET_MANUAL,)
DEFAULT_PRESET_TEMPERATURE = 18.0

# Remote temperature forwarding.
CONF_TEMPERATURE_INPUT = "temperature_input"

ATTR_PRESET_TEMPERATURES = "preset_temperatures"

# Room settings exposed on the climate entity of a room.
ATTR_PRESET = "preset"
ATTR_TARGET_TEMPERATURE = "target_temperature"
ATTR_THERMOSTATS = "thermostats"
ATTR_TEMPERATURE_SENSOR = "temperature_sensor"
ATTR_TEMPERATURE_INPUT = "temperature_input"
ATTR_OPENING_SENSORS = "opening_sensors"
