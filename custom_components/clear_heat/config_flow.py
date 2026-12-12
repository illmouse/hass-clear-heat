"""Native creation and editing of independent room entries."""

from __future__ import annotations

import math
from copy import deepcopy

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, OptionsFlow
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import selector
from homeassistant.helpers.translation import async_get_translations

from .const import DOMAIN, NAME
from .models import validate_temperature

BASIC_FIELDS = {
    "name",
    "thermostats",
    "temperature_sensor",
    "temperature_inputs",
    "opening_sensors",
}
ADVANCED_FIELDS = {
    "heating_control_enabled",
    "opportunistic_heating",
    "estimate_expected_heating",
    "adaptive_early_stop",
    "thermal_min_interval_minutes",
    "heating_hysteresis",
    "early_stop_delta",
    "working_opening",
    "physical_accuracy",
    "thermostat_controls",
}

ADVANCED_SECTIONS = {
    "heating_control": (
        "heating_control_enabled",
        "heating_hysteresis",
        "early_stop_delta",
        "opportunistic_heating",
    ),
    "residual_heat": (
        "estimate_expected_heating",
        "adaptive_early_stop",
        "thermal_min_interval_minutes",
    ),
    "valve_settings": ("working_opening", "physical_accuracy"),
}


def _thermostat_sections(hass, defaults):
    """Use readable, unambiguous headings while retaining climate IDs in storage."""
    sections = {}
    for entity_id in defaults.get("thermostats", []):
        state = hass.states.get(entity_id)
        name = state.attributes.get("friendly_name") if state else None
        base = name or entity_id.split(".", 1)[-1].replace("_", " ")
        heading = base
        suffix = 2
        while (
            heading in sections
            or heading in ADVANCED_SECTIONS
            or heading in ADVANCED_SECTIONS["valve_settings"]
        ):
            heading = f"{base} ({suffix})"
            suffix += 1
        sections[heading] = entity_id
    return sections


def _advanced_schema(hass, defaults, thermostat_sections=None, labels=None):
    flat = _room_schema(defaults).schema
    fields = {}
    for name, keys in ADVANCED_SECTIONS.items():
        if name == "valve_settings":
            continue
        fields[vol.Optional(name)] = section(
            vol.Schema(
                {key: value for key, value in flat.items() if key.schema in keys}
            ),
            {"collapsed": True},
        )
    valve_fields = {
        key: value
        for key, value in flat.items()
        if key.schema in ADVANCED_SECTIONS["valve_settings"]
    }
    controls = defaults.get("thermostat_controls") or {}
    labels = labels or {}
    for heading, entity_id in (
        thermostat_sections
        if thermostat_sections is not None
        else _thermostat_sections(hass, defaults)
    ).items():
        saved = controls.get(entity_id, {}) if isinstance(controls, dict) else {}
        saved = saved if isinstance(saved, dict) else {}
        registry = er.async_get(hass)
        thermostat = registry.async_get(entity_id)
        device_id = getattr(thermostat, "device_id", None)
        candidates = (
            [
                item.entity_id
                for item in er.async_entries_for_device(registry, device_id)
                if item.entity_id.startswith("number.")
            ]
            if device_id
            else []
        )
        candidates = sorted(
            set(candidates)
            | {
                value
                for value in saved.values()
                if isinstance(value, str) and value.startswith("number.")
            }
        )
        binding_fields = {}
        for key in ("opening_entity", "accuracy_entity"):
            marker = (
                vol.Optional(
                    f"{heading}: {labels.get(key, key)}",
                    description={"suggested_value": saved[key]},
                )
                if saved.get(key)
                else vol.Optional(f"{heading}: {labels.get(key, key)}")
            )
            binding_fields[marker] = selector.EntitySelector(
                selector.EntitySelectorConfig(
                    domain="number",
                    include_entities=candidates,
                    exclude_entities=[]
                    if candidates
                    else [state.entity_id for state in hass.states.async_all("number")],
                )
            )
        valve_fields.update(binding_fields)
    fields[vol.Optional("valve_settings")] = section(
        vol.Schema(valve_fields), {"collapsed": True}
    )
    return vol.Schema(fields)


def _advanced_input(hass, defaults, user_input, thermostat_sections=None, labels=None):
    """Flatten only recognized sections into the existing persisted format."""
    labels = labels or {}
    values = {}
    for name, keys in ADVANCED_SECTIONS.items():
        submitted = user_input.get(name, {})
        values.update({key: submitted[key] for key in keys if key in submitted})
    submitted_bindings = {**user_input, **user_input.get("valve_settings", {})}
    for heading in thermostat_sections or _thermostat_sections(hass, defaults):
        flat_binding = {
            key: submitted_bindings[f"{heading}: {labels.get(key, key)}"]
            for key in ("opening_entity", "accuracy_entity")
            if f"{heading}: {labels.get(key, key)}" in submitted_bindings
        }
        if flat_binding:
            submitted_bindings[heading] = {
                labels.get(key, key): value for key, value in flat_binding.items()
            }
    if any(
        heading in submitted_bindings
        for heading in (thermostat_sections or _thermostat_sections(hass, defaults))
    ):
        submitted = submitted_bindings
        existing = defaults.get("thermostat_controls") or {}
        controls = deepcopy(existing) if isinstance(existing, dict) else {}
        enabled = values.get(
            "heating_control_enabled", defaults.get("heating_control_enabled", False)
        )
        for heading, entity_id in (
            thermostat_sections
            if thermostat_sections is not None
            else _thermostat_sections(hass, defaults)
        ).items():
            if heading in submitted:
                controls[entity_id] = {
                    key: submitted[heading][labels.get(key, key)]
                    for key in ("opening_entity", "accuracy_entity")
                    if submitted[heading].get(labels.get(key, key))
                }
        if enabled:
            controls = {
                entity_id: binding
                for entity_id, binding in controls.items()
                if entity_id in defaults.get("thermostats", [])
            }
        values["thermostat_controls"] = controls
    return values


def _room_schema(defaults=None):
    defaults = defaults or {}
    fields = {
        vol.Required("name", default=defaults.get("name", "")): selector.TextSelector()
    }
    bindings = (
        ("thermostats", True, {"domain": "climate", "multiple": True}),
        (
            "temperature_sensor",
            True,
            {"domain": "sensor", "device_class": "temperature"},
        ),
        ("temperature_inputs", False, {"domain": "number", "multiple": True}),
        (
            "opening_sensors",
            False,
            {
                "domain": "binary_sensor",
                "multiple": True,
                "device_class": ["door", "window", "opening"],
            },
        ),
    )
    for key, required, config in bindings:
        marker = vol.Required if required else vol.Optional
        field = marker(key, default=defaults[key]) if key in defaults else marker(key)
        fields[field] = selector.EntitySelector(selector.EntitySelectorConfig(**config))
    fields[
        vol.Required(
            "heating_control_enabled",
            default=defaults.get("heating_control_enabled", False),
        )
    ] = bool
    fields[
        vol.Required(
            "opportunistic_heating",
            default=defaults.get("opportunistic_heating", False),
        )
    ] = bool
    for key in ("estimate_expected_heating", "adaptive_early_stop"):
        fields[vol.Required(key, default=defaults.get(key, False))] = bool
    for key, default, low, high in (
        ("heating_hysteresis", 0.4, 0.1, 5),
        ("thermal_min_interval_minutes", 5, 1, 30),
        ("early_stop_delta", 0, 0, 4),
        ("working_opening", 100, 1, 100),
        ("physical_accuracy", -0.2, -1, -0.2),
    ):
        fields[vol.Required(key, default=defaults.get(key, default))] = vol.All(
            vol.Coerce(float), vol.Range(min=low, max=high)
        )
    fields[
        vol.Optional(
            "thermostat_controls", default=defaults.get("thermostat_controls") or {}
        )
    ] = selector.ObjectSelector()
    return vol.Schema(fields)


def _control_errors(hass, data):
    if data.get("adaptive_early_stop") and not (
        data.get("estimate_expected_heating") and data.get("heating_control_enabled")
    ):
        return {"adaptive_early_stop": "adaptive_requires_estimation"}
    interval = data.get("thermal_min_interval_minutes", 5)
    if (
        isinstance(interval, bool)
        or not isinstance(interval, (int, float))
        or not math.isfinite(interval)
        or not 1 <= interval <= 30
    ):
        return {"thermal_min_interval_minutes": "invalid_interval"}
    if not data.get("heating_control_enabled"):
        return {}
    hysteresis = data.get("heating_hysteresis", 0.4)
    stop = data.get("early_stop_delta", 0)
    if (
        not math.isfinite(hysteresis)
        or not math.isfinite(stop)
        or not 0 <= stop < hysteresis
    ):
        return {"early_stop_delta": "invalid_thresholds"}
    controls = data.get("thermostat_controls") or {}
    if not isinstance(controls, dict) or set(controls) != set(
        data.get("thermostats", [])
    ):
        return {"thermostat_controls": "invalid_binding"}
    used = set()
    for binding in controls.values():
        if not isinstance(binding, dict) or not binding.get("opening_entity"):
            return {"thermostat_controls": "invalid_binding"}
        for field, value in (
            ("opening_entity", data.get("working_opening", 100)),
            ("accuracy_entity", data.get("physical_accuracy", -0.2)),
        ):
            entity_id = binding.get(field)
            if not entity_id and field == "accuracy_entity":
                continue
            if (
                not isinstance(entity_id, str)
                or not entity_id.startswith("number.")
                or entity_id in used
            ):
                return {"thermostat_controls": "invalid_binding"}
            used.add(entity_id)
            state = hass.states.get(entity_id)
            if state is None:
                return {"thermostat_controls": "invalid_binding"}
            try:
                minimum, maximum = (
                    float(state.attributes["min"]),
                    float(state.attributes["max"]),
                )
                step = float(state.attributes.get("step", 1))
                if (
                    not minimum <= value <= maximum
                    or step <= 0
                    or not math.isfinite(value)
                ):
                    return {"thermostat_controls": "invalid_binding"}
                if field == "opening_entity" and minimum > 0:
                    return {"thermostat_controls": "invalid_binding"}
                if (
                    abs((value - minimum) / step - round((value - minimum) / step))
                    > 1e-6
                ):
                    return {"thermostat_controls": "invalid_binding"}
            except (KeyError, TypeError, ValueError):
                return {"thermostat_controls": "invalid_binding"}
    return {}


def _room_errors(hass, data):
    errors = _control_errors(hass, data)
    if errors:
        return errors
    if not str(data.get("name", "")).strip():
        return {"name": "invalid_name"}
    if not data.get("thermostats"):
        return {"thermostats": "no_thermostats"}
    registry = er.async_get(hass)
    for entity_id in data["thermostats"]:
        item = registry.async_get(entity_id)
        if (
            not entity_id.startswith("climate.")
            or (item and item.platform == DOMAIN)
            or hass.states.get(entity_id) is None
        ):
            return {"thermostats": "invalid_binding"}
    sensor = hass.states.get(data.get("temperature_sensor", ""))
    if sensor is None or sensor.attributes.get("unit_of_measurement") not in (
        "°C",
        "°F",
    ):
        return {"temperature_sensor": "invalid_binding"}
    for entity_id in data.get("temperature_inputs", []):
        state = hass.states.get(entity_id)
        if (
            not entity_id.startswith("number.")
            or state is None
            or state.attributes.get("unit_of_measurement") not in ("°C", "°F")
            or "calibration" in entity_id
            or "offset" in entity_id
        ):
            return {"temperature_inputs": "invalid_binding"}
    for entity_id in data.get("opening_sensors", []):
        if (
            not entity_id.startswith("binary_sensor.")
            or hass.states.get(entity_id) is None
        ):
            return {"opening_sensors": "invalid_binding"}
    for key in ("thermostats", "temperature_inputs", "opening_sensors"):
        if len(data.get(key, [])) != len(set(data.get(key, []))):
            return {key: "invalid_binding"}
    return {}


def _normalized(data):
    return {
        **{
            key: data[key]
            for key in (
                "heating_control_enabled",
                "heating_hysteresis",
                "early_stop_delta",
                "estimate_expected_heating",
                "adaptive_early_stop",
                "thermal_min_interval_minutes",
                "opportunistic_heating",
                "working_opening",
                "physical_accuracy",
                "thermostat_controls",
            )
            if key in data
        },
        "name": data["name"].strip(),
        "thermostats": list(data["thermostats"]),
        "temperature_sensor": data["temperature_sensor"],
        "temperature_inputs": list(data.get("temperature_inputs", [])),
        "opening_sensors": list(data.get("opening_sensors", [])),
    }


def _manager_errors(hass, data):
    entity = data.get("boiler_entity")
    if entity and (
        not isinstance(entity, str)
        or not entity.startswith("switch.")
        or hass.states.get(entity) is None
    ):
        return {"boiler_entity": "invalid_binding"}
    return {}


def _manager_schema(defaults=None):
    defaults = defaults or {}
    fields = {}
    marker = (
        vol.Optional("boiler_entity", default=defaults["boiler_entity"])
        if defaults.get("boiler_entity")
        else vol.Optional("boiler_entity")
    )
    fields[marker] = selector.EntitySelector(
        selector.EntitySelectorConfig(domain="switch")
    )
    return vol.Schema(fields)


class ClearHeatConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 2

    async def async_step_user(self, user_input=None):
        return self.async_show_menu(step_id="user", menu_options=["room", "manager"])

    async def async_step_manager(self, user_input=None):
        await self.async_set_unique_id("manager")
        self._abort_if_unique_id_configured()
        if any(
            entry.data.get("kind") == "manager"
            for entry in self._async_current_entries()
        ):
            return self.async_abort(reason="single_manager_allowed")
        if user_input is not None:
            errors = _manager_errors(self.hass, user_input)
            if errors:
                return self.async_show_form(
                    step_id="manager",
                    data_schema=_manager_schema(user_input),
                    errors=errors,
                )
            return self.async_create_entry(
                title=NAME, data={"kind": "manager", **user_input}
            )
        return self.async_show_form(step_id="manager", data_schema=_manager_schema())

    async def async_step_room(self, user_input=None):
        errors = {}
        if user_input is not None:
            errors = _room_errors(self.hass, user_input)
            if not errors:
                data = _normalized(user_input)
                return self.async_create_entry(
                    title=data["name"], data={"kind": "room", **data}
                )
        return self.async_show_form(
            step_id="room", data_schema=_room_schema(user_input), errors=errors
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return ClearHeatOptionsFlow()


class ClearHeatOptionsFlow(OptionsFlow):
    def _defaults(self):
        values = {**self.config_entry.data, **self.config_entry.options}
        if "temperature_inputs" not in values and values.get("temperature_input"):
            values["temperature_inputs"] = [values["temperature_input"]]
        return values

    def _coordinator(self):
        runtime = self.hass.data.get(DOMAIN)
        if runtime is None or runtime.manager_entry_id is None:
            raise HomeAssistantError("manager_unavailable")
        return runtime

    def _error(self, err):
        key = str(err)
        return (
            key
            if key
            in {
                "version_conflict",
                "manager_unavailable",
                "preset_not_found",
                "invalid_name",
                "invalid_temperature",
                "invalid_preset_key",
                "invalid_schedule",
                "duplicate_schedule",
                "schedule_not_found",
            }
            else "operation_failed"
        )

    async def async_step_init(self, user_input=None):
        if self.config_entry.data.get("kind") == "manager":
            return self.async_show_menu(
                step_id="init", menu_options=["manager", "presets", "preset_apply"]
            )
        self._draft = deepcopy(self._defaults())
        return await self.async_step_basic()

    def _room_draft(self):
        if not hasattr(self, "_draft"):
            self._draft = deepcopy(self._defaults())
        return self._draft

    async def async_step_basic(self, user_input=None):
        draft = self._room_draft()
        errors = {}
        if user_input is not None:
            draft.update(user_input)
            for key in ("temperature_inputs", "opening_sensors"):
                draft[key] = list(user_input.get(key, []))
            # Advanced bindings may need repairing after changing the TRVs.
            errors = _room_errors(
                self.hass,
                {
                    **draft,
                    "heating_control_enabled": False,
                    "adaptive_early_stop": False,
                },
            )
            if not errors:
                return await self.async_step_room_presets()
        return self._room_form("basic", BASIC_FIELDS, errors, last_step=False)

    def _room_form(self, step, fields, errors, last_step):
        if step == "advanced":
            self._displayed_thermostats = _thermostat_sections(
                self.hass, self._room_draft()
            )
            schema = _advanced_schema(
                self.hass,
                self._room_draft(),
                self._displayed_thermostats,
                self._binding_labels,
            )
            errors = {"base": next(iter(errors.values()))} if errors else {}
        else:
            schema = vol.Schema(
                {
                    key: value
                    for key, value in _room_schema(self._room_draft()).schema.items()
                    if key.schema in fields
                }
            )
        return self.async_show_form(
            step_id=step,
            data_schema=schema,
            errors=errors,
            last_step=last_step,
        )

    async def async_step_room_presets(self, user_input=None):
        try:
            runtime = self._coordinator()
        except HomeAssistantError:
            self._preset_values = {}
            return await self.async_step_advanced()
        if not hasattr(self, "_preset_temperature_label"):
            translations = await async_get_translations(
                self.hass, self.hass.config.language, "options", {DOMAIN}
            )
            self._preset_temperature_label = translations.get(
                f"component.{DOMAIN}.options.step.room_presets.data.temperature",
                "Target temperature",
            )
        if not hasattr(self, "_preset_fields"):
            self._revision = runtime.revision
            self._preset_fields = {}
            self._preset_original = {}
            used = set()
            for index, (key, preset) in enumerate(runtime.presets.items(), 1):
                label = preset["name"]
                while label in used:
                    label = f"{preset['name']} ({index})"
                    index += 1
                used.add(label)
                self._preset_fields[label] = key
                self._preset_original[key] = preset["temperatures"].get(
                    self.config_entry.entry_id
                )
            self._preset_values = {
                key: value if value is not None else 18.0
                for key, value in self._preset_original.items()
            }
        if not self._preset_fields:
            return await self.async_step_advanced()
        errors = {}
        if user_input is not None:
            try:
                self._preset_values = {
                    key: validate_temperature(
                        user_input[label][self._preset_temperature_label]
                    )
                    for label, key in self._preset_fields.items()
                }
            except (ValueError, TypeError, KeyError) as err:
                errors["base"] = self._error(err)
            else:
                return await self.async_step_advanced()
        return self.async_show_form(
            step_id="room_presets",
            data_schema=vol.Schema(
                {
                    vol.Required(label): section(
                        vol.Schema(
                            {
                                vol.Required(
                                    self._preset_temperature_label,
                                    default=self._preset_values[key],
                                ): selector.NumberSelector(
                                    selector.NumberSelectorConfig(
                                        min=5,
                                        max=30,
                                        step=0.5,
                                        mode="box",
                                        unit_of_measurement="°C",
                                    )
                                )
                            }
                        ),
                        {"collapsed": False},
                    )
                    for label, key in self._preset_fields.items()
                }
            ),
            errors=errors,
            description_placeholders={
                "room": self._room_draft()["name"],
            },
            last_step=False,
        )

    async def async_step_advanced(self, user_input=None):
        if not hasattr(self, "_binding_labels"):
            translations = await async_get_translations(
                self.hass, self.hass.config.language, "options", {DOMAIN}
            )
            prefix = f"component.{DOMAIN}.options.step.advanced.sections.thermostat_controls.data"
            self._binding_labels = {
                key: translations.get(f"{prefix}.{key}", key)
                for key in ("opening_entity", "accuracy_entity")
            }
        draft = self._room_draft()
        errors = {}
        if user_input is not None:
            draft.update(
                _advanced_input(
                    self.hass,
                    draft,
                    user_input,
                    getattr(self, "_displayed_thermostats", None),
                    self._binding_labels,
                )
            )
            errors = _room_errors(self.hass, draft)
            if errors and any(key not in ADVANCED_FIELDS for key in errors):
                return await self.async_step_basic()
            if not errors:
                try:
                    changed = {
                        key: value
                        for key, value in getattr(self, "_preset_values", {}).items()
                        if value != self._preset_original.get(key)
                    }
                    if changed:
                        runtime = self._coordinator()
                        await runtime.async_set_room_preset_temperatures(
                            self.config_entry.entry_id, changed, self._revision
                        )
                        self._revision = runtime.revision
                        self._preset_original.update(changed)
                except (HomeAssistantError, ValueError, TypeError, OSError) as err:
                    errors["base"] = self._error(err)
                else:
                    data = {**self.config_entry.options, **_normalized(draft)}
                    self.hass.config_entries.async_update_entry(
                        self.config_entry, title=data["name"]
                    )
                    return self.async_create_entry(title="", data=data)
        return self._room_form("advanced", ADVANCED_FIELDS, errors, last_step=True)

    async def async_step_manager(self, user_input=None):
        defaults = self._defaults()
        errors = {}
        if user_input is not None:
            errors = _manager_errors(self.hass, user_input)
            if not errors:
                return self.async_create_entry(
                    title="",
                    data={
                        **self.config_entry.options,
                        "boiler_entity": user_input.get("boiler_entity"),
                    },
                )
            defaults.update(user_input)
        return self.async_show_form(
            step_id="manager", data_schema=_manager_schema(defaults), errors=errors
        )

    async def async_step_presets(self, user_input=None):
        return self.async_show_menu(
            step_id="presets",
            menu_options=["preset_create", "preset_edit", "schedules"],
        )

    async def async_step_schedules(self, user_input=None):
        return self.async_show_menu(
            step_id="schedules",
            menu_options=["schedule_add", "schedule_edit", "schedule_conflicts"],
        )

    async def async_step_schedule_add(self, user_input=None):
        return await self._schedule_form(user_input, new=True)

    async def async_step_schedule_edit(self, user_input=None):
        runtime = self._coordinator()
        bindings = runtime.scheduler.bindings
        if not bindings:
            return self.async_abort(reason="no_schedules")
        if user_input is not None:
            key = user_input.get("binding_id")
            if key not in bindings:
                return self.async_abort(reason="schedule_not_found")
            self._schedule_id = key
            self._schedule_revision = runtime.scheduler.revision
            return await self.async_step_schedule_values()
        return self.async_show_form(
            step_id="schedule_edit",
            last_step=False,
            data_schema=vol.Schema(
                {
                    vol.Required("binding_id"): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=[
                                {
                                    "value": key,
                                    "label": item["schedule_entity"]
                                    + " → "
                                    + runtime.presets.get(item["preset_id"], {}).get(
                                        "name", item["preset_id"]
                                    ),
                                }
                                for key, item in bindings.items()
                            ],
                            mode="dropdown",
                        )
                    )
                }
            ),
        )

    async def async_step_schedule_values(self, user_input=None):
        return await self._schedule_form(user_input, new=False)

    async def _schedule_form(self, user_input, *, new):
        runtime = self._coordinator()
        scheduler = runtime.scheduler
        if not runtime.presets:
            if not new:
                return await self.async_step_schedule_delete()
            return self.async_abort(reason="no_presets")
        if user_input is None and new:
            self._schedule_id = None
            self._schedule_revision = scheduler.revision
        defaults = scheduler.bindings.get(getattr(self, "_schedule_id", None), {})
        errors = {}
        if user_input is not None:
            if user_input.get("delete") and not new:
                return await self.async_step_schedule_delete()
            try:
                await scheduler.async_save_binding(
                    self._schedule_id,
                    user_input["schedule_entity"],
                    user_input["preset_id"],
                    user_input.get("enabled", False),
                    self._schedule_revision,
                )
            except (HomeAssistantError, ValueError, OSError) as err:
                errors["base"] = self._error(err)
            else:
                return self.async_abort(reason="schedule_saved")
            defaults = user_input
        fields = {
            vol.Required(
                "schedule_entity", default=defaults.get("schedule_entity", "")
            ): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="schedule")
            ),
            vol.Required(
                "preset_id",
                default=defaults.get("preset_id", next(iter(runtime.presets))),
            ): self._preset_select(runtime),
            vol.Required("enabled", default=defaults.get("enabled", True)): bool,
        }
        if not new:
            fields[vol.Optional("delete", default=False)] = bool
        return self.async_show_form(
            step_id="schedule_add" if new else "schedule_values",
            data_schema=vol.Schema(fields),
            errors=errors,
            last_step=True,
        )

    async def async_step_schedule_delete(self, user_input=None):
        errors = {}
        if user_input is not None:
            if not user_input.get("confirm"):
                return await self.async_step_schedule_values()
            try:
                await self._coordinator().scheduler.async_delete_binding(
                    self._schedule_id, self._schedule_revision
                )
            except (HomeAssistantError, ValueError, OSError) as err:
                errors["base"] = self._error(err)
            else:
                return self.async_abort(reason="schedule_deleted")
        return self.async_show_form(
            step_id="schedule_delete",
            data_schema=vol.Schema({vol.Required("confirm", default=False): bool}),
            errors=errors,
            last_step=True,
        )

    async def async_step_schedule_conflicts(self, user_input=None):
        if user_input is not None:
            return await self.async_step_schedules()
        scheduler = self._coordinator().scheduler
        result = await scheduler.async_diagnostics()
        lines = []
        for conflict in result["conflicts"]:
            first = scheduler.bindings[conflict["first"]]["schedule_entity"]
            second = scheduler.bindings[conflict["second"]]["schedule_entity"]
            start, end = int(conflict["from"]), int(conflict["to"])
            lines.append(
                f"{first} / {second}: {conflict['day']} {start // 3600:02}:{start % 3600 // 60:02}–{end // 3600:02}:{end % 3600 // 60:02}"
            )
        return self.async_show_form(
            step_id="schedule_conflicts",
            data_schema=vol.Schema({}),
            description_placeholders={
                "conflicts": chr(10).join(lines) or "—",
                "unavailable": ", ".join(result["unavailable_definitions"]) or "—",
            },
            last_step=False,
        )

    def _preset_select(self, runtime):
        return selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=[
                    {"value": key, "label": preset["name"]}
                    for key, preset in runtime.presets.items()
                ],
                mode="dropdown",
            )
        )

    async def _select_preset(self, step, user_input, next_step):
        try:
            runtime = self._coordinator()
        except HomeAssistantError:
            return self.async_abort(reason="manager_unavailable")
        if not runtime.presets:
            return self.async_abort(reason="no_presets")
        errors = {}
        if user_input is not None:
            key = user_input.get("preset_id")
            if key in runtime.presets:
                self._selected = key
                self._revision = runtime.revision
                self._preset = deepcopy(runtime.presets[key])
                return await next_step()
            errors["preset_id"] = "preset_not_found"
        return self.async_show_form(
            step_id=step,
            data_schema=vol.Schema(
                {
                    vol.Required("preset_id"): self._preset_select(runtime),
                }
            ),
            errors=errors,
            last_step=False,
        )

    async def async_step_preset_create(self, user_input=None):
        try:
            runtime = self._coordinator()
        except HomeAssistantError:
            return self.async_abort(reason="manager_unavailable")
        errors = {}
        if user_input is None:
            self._revision = runtime.revision
        else:
            try:
                await runtime.async_create_preset(user_input["name"], self._revision)
            except (HomeAssistantError, ValueError, TypeError, OSError) as err:
                errors["base"] = self._error(err)
            else:
                return self.async_abort(reason="preset_saved")
        return self.async_show_form(
            step_id="preset_create",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        "name", default=(user_input or {}).get("name", "")
                    ): str,
                }
            ),
            errors=errors,
            last_step=True,
        )

    async def async_step_preset_edit(self, user_input=None):
        return await self._select_preset(
            "preset_edit", user_input, self.async_step_preset_values
        )

    async def async_step_preset_values(self, user_input=None):
        errors = {}
        if user_input is not None:
            if user_input.get("delete"):
                return await self.async_step_preset_delete_confirm()
            try:
                await self._coordinator().async_rename_preset(
                    self._selected, user_input["name"], self._revision
                )
            except (HomeAssistantError, ValueError, TypeError, OSError) as err:
                errors["base"] = self._error(err)
            else:
                return self.async_abort(reason="preset_saved")
        return self.async_show_form(
            step_id="preset_values",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        "name",
                        default=(user_input or {}).get("name", self._preset["name"]),
                    ): str,
                    vol.Required("delete", default=False): bool,
                }
            ),
            errors=errors,
            last_step=True,
            description_placeholders={"preset": self._preset["name"]},
        )

    async def async_step_preset_delete_confirm(self, user_input=None):
        errors = {}
        if user_input is not None and user_input.get("confirm"):
            try:
                await self._coordinator().async_delete_preset(
                    self._selected, self._revision
                )
            except (HomeAssistantError, ValueError, OSError) as err:
                errors["base"] = self._error(err)
            else:
                return self.async_abort(reason="preset_deleted")
        return self.async_show_form(
            step_id="preset_delete_confirm",
            data_schema=vol.Schema({vol.Required("confirm", default=False): bool}),
            errors=errors,
            last_step=True,
            description_placeholders={"preset": self._preset["name"]},
        )

    async def async_step_preset_apply(self, user_input=None):
        return await self._select_preset(
            "preset_apply", user_input, self.async_step_preset_apply_scope
        )

    async def async_step_preset_apply_scope(self, user_input=None):
        try:
            runtime = self._coordinator()
        except HomeAssistantError:
            return self.async_abort(reason="manager_unavailable")
        self._apply_rooms = runtime.configured_rooms()
        if not self._apply_rooms:
            return self.async_abort(reason="no_rooms")
        if user_input is not None:
            if user_input.get("scope") == "all":
                self._apply_ids = list(self._apply_rooms)
                return await self.async_step_preset_apply_confirm()
            if user_input.get("scope") == "selected":
                return await self.async_step_preset_apply_rooms()
        return self.async_show_form(
            step_id="preset_apply_scope",
            data_schema=vol.Schema(
                {
                    vol.Required("scope", default="all"): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=["all", "selected"],
                            translation_key="apply_scope",
                            mode="list",
                        )
                    )
                }
            ),
            last_step=False,
        )

    async def async_step_preset_apply_rooms(self, user_input=None):
        errors = {}
        if user_input is not None:
            rooms = user_input.get("entry_ids", [])
            if not rooms or any(key not in self._apply_rooms for key in rooms):
                errors["base"] = "no_rooms"
            else:
                self._apply_ids = list(dict.fromkeys(rooms))
                return await self.async_step_preset_apply_confirm()
        return self.async_show_form(
            step_id="preset_apply_rooms",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        "entry_ids", default=(user_input or {}).get("entry_ids", [])
                    ): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=[
                                {"value": key, "label": name}
                                for key, name in self._apply_rooms.items()
                            ],
                            multiple=True,
                        )
                    )
                }
            ),
            errors=errors,
            last_step=False,
        )

    async def async_step_preset_apply_confirm(self, user_input=None):
        errors = {}
        if user_input is not None and user_input.get("confirm"):
            try:
                results = await self._coordinator().async_apply_preset(
                    self._selected, self._apply_ids
                )
            except (HomeAssistantError, ValueError, OSError) as err:
                errors["base"] = self._error(err)
            else:
                self._apply_failed = [
                    self._apply_rooms[item["entry_id"]]
                    for item in results
                    if not item["success"]
                ]
                self._apply_success = [
                    self._apply_rooms[item["entry_id"]]
                    for item in results
                    if item["success"]
                ]
                return await self.async_step_preset_apply_result()
        return self.async_show_form(
            step_id="preset_apply_confirm",
            data_schema=vol.Schema({vol.Required("confirm", default=False): bool}),
            errors=errors,
            last_step=True,
            description_placeholders={
                "preset": self._preset["name"],
                "rooms": ", ".join(self._apply_rooms[key] for key in self._apply_ids),
            },
        )

    async def async_step_preset_apply_result(self, user_input=None):
        if user_input is not None:
            return self.async_abort(reason="apply_finished")
        return self.async_show_form(
            step_id="preset_apply_result",
            data_schema=vol.Schema({}),
            last_step=True,
            errors={"base": "partial_failure"} if self._apply_failed else {},
            description_placeholders={
                "succeeded": ", ".join(self._apply_success) or "-",
                "failed": ", ".join(self._apply_failed) or "-",
            },
        )
