# Heating Manager

Home Assistant custom integration: room thermostats on top of real TRVs.

## What it does (MVP)

- **Room thermostats.** Each room is a climate entity bound to one or more real thermostats (`climate.*`), one room temperature sensor (`sensor.*`, `device_class: temperature`) and any number of opening sensors (`binary_sensor.*`: door, window or opening). Opening sensors are stored on the entity; blocking by open windows is a later step.
- **Remote temperature forwarding.** The temperature sensor of a room is forwarded to the remote temperature input of the real thermostat (`number.*` with `device_class: temperature`, optional per room; e.g. the `external_temperature_input` of a SONOFF TRVZB). The integration listens to the sensors, writes only when the value actually changed and forwards every value once at start.
- **Global presets.** Presets are defined once for the whole integration: a name plus one target temperature per room. The preset picker of every room thermostat offers the same list.
  - `manual` is a hidden built-in preset: a manual target temperature change is recorded in it and becomes the active preset (shown as no preset).
  - `night` is a regular preset, present from the first start and used as the default target for a room that has no stored target yet.
  - New presets are added through the integration options; the options also apply a preset to all rooms in one step.

## Structure

```
custom_components/heating_manager/
  __init__.py     setup/unload, store of presets and room runtime state
  const.py        constants and config keys
  models.py       Preset
  manager.py      rooms, bindings, remote temperature forwarding, preset application
  climate.py      climate entity per room
  config_flow.py  config entry (first room) and options (add room, add preset, apply preset)
  manifest.json
  strings.json / translations/en.json
```

## Install

Copy `custom_components/heating_manager` into `/config/custom_components/` and restart Home Assistant, then add the integration in Settings -> Devices & services. The procedure used for the home instance (SSH through the Advanced SSH & Web Terminal add-on, `tar` + `scp`, backup of the previous copy) is written down in the Trilium runbook "Runbook: доставка custom integration в Home Assistant".

The temperature input of a room must be the remote temperature input of the TRV (a `number` entity with `device_class: temperature`, e.g. `number.termostat_kabinet_external_temperature_input`), not the temperature calibration of a sensor.

## Status

Version 0.1.3, MVP. Delivered to the home Home Assistant instance; one room (`climate.kabinet`) is configured.
