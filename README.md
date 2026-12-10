# Heating Manager

Home Assistant custom integration: room thermostats on top of real TRVs.

## What it does (MVP)

- **Room thermostats.** Each room is a climate entity bound to one or more real thermostats (`climate.*`), one room temperature sensor (`sensor.*`, `device_class: temperature`) and any number of opening sensors (`binary_sensor.*`: door, window or opening). Opening sensors are stored on the entity; blocking by open windows is a later step.
- **Remote temperature forwarding.** The temperature sensor of a room is forwarded to the remote temperature input of the real thermostat (`number.*`, optional per room; e.g. the `external_temperature_input` of a SONOFF TRVZB). The integration listens to the sensors, writes only when the value actually changed and forwards every value once at start.
- **Global presets.** Presets are defined once for the whole integration: a name plus one target temperature per room. The preset picker of every room thermostat offers the same list.
  - `manual` is a hidden built-in preset: a manual target temperature change is recorded in it, and the active preset becomes empty (manual).
  - `night` is a regular preset, present from the first start.
  - New presets are added through the integration options.

## Structure

```
custom_components/heating_manager/
  __init__.py     setup/unload, store of presets and room runtime state
  const.py        constants and config keys
  models.py       Preset
  manager.py      rooms, bindings, remote temperature forwarding, preset application
  climate.py      climate entity per room
  config_flow.py  config entry (first room) and options (add room, add preset)
  manifest.json
  strings.json / translations/en.json
```

## Install

Copy `custom_components/heating_manager` into `/config/custom_components/` and restart Home Assistant, then add the integration in Settings -> Devices & services.

## Status

Version 0.1.0, MVP. Not yet delivered to Home Assistant; delivery is agreed separately.
