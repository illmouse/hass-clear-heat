"""Native options entry points with a small HA/selector boundary fake."""

import ast
import asyncio
import importlib
import math
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from test_backend import backend  # noqa: F401


class Marker:
    def __init__(self, schema, default=None, description=None):
        self.schema = schema
        self.default = default
        self.description = description or {}


class Schema:
    def __init__(self, schema):
        self.schema = schema


class Section:
    def __init__(self, schema, options=None):
        self.schema = schema
        self.options = options or {}


class Flow:
    def async_show_form(self, **kwargs):
        return {"type": "form", **kwargs}

    def async_show_menu(self, **kwargs):
        return {"type": "menu", **kwargs}

    def async_create_entry(self, **kwargs):
        return {"type": "create_entry", **kwargs}

    def async_abort(self, **kwargs):
        return {"type": "abort", **kwargs}


@pytest.fixture
def native(backend):  # noqa: F811
    source = Path("custom_components/clear_heat/config_flow.py")
    tree = ast.parse(source.read_text())
    nodes = [
        node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.Assign))
        or isinstance(node, ast.ClassDef)
        and node.name == "ClearHeatOptionsFlow"
    ]
    vol = SimpleNamespace(
        Schema=Schema,
        Required=Marker,
        Optional=Marker,
        All=lambda *args: args,
        Coerce=lambda value: value,
        Range=lambda **kwargs: kwargs,
    )
    selector = SimpleNamespace(
        **{
            key: (lambda *args, **kwargs: args or kwargs)
            for key in [
                "TextSelector",
                "EntitySelector",
                "EntitySelectorConfig",
                "ObjectSelector",
                "SelectSelector",
                "SelectSelectorConfig",
                "NumberSelector",
                "NumberSelectorConfig",
            ]
        }
    )

    async def translations(*args):
        return {}

    namespace = {
        "OptionsFlow": Flow,
        "async_get_translations": translations,
        "section": Section,
        "math": math,
        "vol": vol,
        "selector": selector,
        "DOMAIN": "clear_heat",
        "deepcopy": deepcopy,
        "HomeAssistantError": backend.HAError,
        "validate_temperature": importlib.import_module(
            "heating_backend_test.models"
        ).validate_temperature,
        "er": SimpleNamespace(
            async_get=lambda hass: SimpleNamespace(async_get=lambda entity: None),
            async_entries_for_device=lambda registry, device: [],
        ),
    }
    exec(  # noqa: S102 - trusted local source
        compile(ast.Module(body=nodes, type_ignores=[]), str(source), "exec"), namespace
    )
    backend.hass.states.async_all = lambda domain: []
    backend.hass.config = SimpleNamespace(language="en")
    backend.hass.data = {"clear_heat": backend.coordinator}
    entry = SimpleNamespace(
        entry_id="room1",
        title="Room",
        data={
            "kind": "room",
            "name": "Room",
            "thermostats": ["climate.a"],
            "temperature_sensor": "sensor.room",
            "temperature_input": "number.input",
        },
        options={
            "heating_hysteresis": 0.6,
            "early_stop_delta": 0.1,
            "custom_option": "keep",
        },
    )
    backend.hass.config_entries = SimpleNamespace(
        async_update_entry=Mock(), async_entries=lambda domain: [entry]
    )
    backend.state("climate.a", "heat")
    backend.state("sensor.room", "19", unit_of_measurement="°C")
    backend.state("number.input", "19", unit_of_measurement="°C")

    def flow():
        instance = namespace["ClearHeatOptionsFlow"]()
        instance.hass = backend.hass
        instance.config_entry = entry
        return instance

    return SimpleNamespace(flow=flow, entry=entry, backend=backend)


def fields(result):
    return {marker.schema: marker.default for marker in result["data_schema"].schema}


def nested_fields(result):
    """Inspect leaf defaults in native form sections."""
    values = {}
    for marker, validator in result["data_schema"].schema.items():
        if isinstance(validator, Section):
            values[marker.schema] = {
                field.schema: field.default for field in validator.schema.schema
            }
        else:
            values[marker.schema] = marker.default
    return values


def basic_values(**changes):
    return {
        "name": "Updated Room",
        "thermostats": ["climate.a"],
        "temperature_sensor": "sensor.room",
        "temperature_inputs": ["number.input"],
        **changes,
    }


async def seed_presets(native):
    coordinator = native.backend.coordinator
    await coordinator.async_save_preset(
        "night", "Night", {"room1": 18, "room2": 16}, coordinator.revision
    )
    await coordinator.async_save_preset(
        "away", "Away", {"room1": 15, "room2": 14}, coordinator.revision
    )


def manager_flow(native):
    instance = native.flow()
    instance.config_entry = SimpleNamespace(
        entry_id="manager", data={"kind": "manager"}, options={}
    )
    return instance


def configured_unloaded_room(native):
    unloaded = SimpleNamespace(
        entry_id="room2",
        title="Old name",
        data={"kind": "room", "name": "Bedroom"},
        options={"name": "Guest Bedroom"},
    )
    manager = SimpleNamespace(entry_id="manager", data={"kind": "manager"}, options={})
    native.backend.hass.config_entries.async_entries = lambda domain: [
        native.entry,
        unloaded,
        manager,
    ]


def test_room_wizard_final_save_and_human_preset_fields(native):
    async def scenario():
        await seed_presets(native)
        coordinator = native.backend.coordinator
        await coordinator.async_rename_preset("away", "Night", coordinator.revision)
        original = deepcopy(coordinator.presets)
        writes = list(native.backend.Store.writes)
        original_entry = deepcopy(vars(native.entry))
        flow = native.flow()
        result = await flow.async_step_init()
        assert result["step_id"] == "basic"
        assert result["last_step"] is False
        assert fields(result)["temperature_inputs"] == ["number.input"]
        assert "heating_hysteresis" not in fields(result)
        result = await flow.async_step_basic(basic_values())
        assert result["step_id"] == "room_presets"
        assert nested_fields(result) == {
            "Night": {"Target temperature": 18},
            "Night (2)": {"Target temperature": 15},
        }
        assert result["last_step"] is False
        result = await flow.async_step_room_presets(
            {
                "Night": {"Target temperature": 20},
                "Night (2)": {"Target temperature": 17},
            }
        )
        assert result["step_id"] == "advanced"
        assert result["last_step"] is True
        assert nested_fields(result)["heating_control"]["heating_hysteresis"] == 0.6
        assert coordinator.presets == original
        assert native.backend.Store.writes == writes
        assert vars(native.entry) == original_entry
        native.backend.hass.config_entries.async_update_entry.assert_not_called()
        result = await flow.async_step_advanced({})
        assert result["type"] == "create_entry"
        assert result["data"]["name"] == "Updated Room"
        assert result["data"]["custom_option"] == "keep"
        assert result["data"]["heating_hysteresis"] == 0.6
        assert result["data"]["early_stop_delta"] == 0.1
        assert native.entry.data["temperature_input"] == "number.input"
        assert coordinator.presets["night"]["temperatures"] == {
            "room1": 20,
            "room2": 16,
        }
        assert coordinator.presets["away"]["temperatures"] == {"room1": 17, "room2": 14}
        assert native.backend.Store.writes == [*writes, "clear_heat.catalog"]
        native.backend.hass.config_entries.async_update_entry.assert_called_once_with(
            native.entry, title="Updated Room"
        )

    asyncio.run(scenario())


@pytest.mark.parametrize("cancel_at", ["basic", "room_presets", "advanced"])
def test_room_wizard_cancel_leaves_options_catalog_and_cache_untouched(
    native, cancel_at
):
    async def scenario():
        await seed_presets(native)
        room = native.backend.room()
        await room.async_load()
        await room.async_update_catalog(
            native.backend.coordinator.presets, native.backend.coordinator.revision
        )
        entry = deepcopy(vars(native.entry))
        catalog = deepcopy(native.backend.coordinator.presets)
        cache = deepcopy(room.presets)
        storage = deepcopy(native.backend.Store.data)
        writes = list(native.backend.Store.writes)
        flow = native.flow()
        result = await flow.async_step_init()
        if cancel_at != "basic":
            result = await flow.async_step_basic(basic_values())
        if cancel_at == "advanced":
            result = await flow.async_step_room_presets(
                {
                    "Night": {"Target temperature": 22},
                    "Away": {"Target temperature": 19},
                }
            )
        assert result["step_id"] == cancel_at
        # HA cancels by discarding the flow without submitting its final form.
        del flow
        assert vars(native.entry) == entry
        assert native.backend.coordinator.presets == catalog
        assert room.presets == cache
        assert native.backend.Store.data == storage
        assert native.backend.Store.writes == writes
        native.backend.hass.config_entries.async_update_entry.assert_not_called()

    asyncio.run(scenario())


def test_room_optional_bindings_clear_and_legacy_options_survive(native):
    async def scenario():
        native.entry.options.update(
            temperature_input="number.input", opening_sensors=["binary_sensor.window"]
        )
        flow = native.flow()
        await flow.async_step_init()
        result = await flow.async_step_basic(basic_values(temperature_inputs=[]))
        assert result["step_id"] == "advanced"
        result = await flow.async_step_advanced(
            {"heating_control": {"early_stop_delta": 0.2}}
        )
        assert result["type"] == "create_entry"
        assert result["data"]["temperature_inputs"] == []
        assert result["data"]["opening_sensors"] == []
        assert result["data"]["temperature_input"] == "number.input"
        assert result["data"]["custom_option"] == "keep"
        assert result["data"]["heating_hysteresis"] == 0.6
        assert result["data"]["early_stop_delta"] == 0.2

    asyncio.run(scenario())


def test_changed_trvs_can_repair_controls_on_advanced_page(native):
    async def scenario():
        native.entry.options.update(
            heating_control_enabled=True,
            thermostat_controls={"climate.a": {"opening_entity": "number.old"}},
        )
        native.backend.state("climate.new", "heat")
        native.backend.state("number.valve", "0", min=0, max=100, step=1)
        flow = native.flow()
        await flow.async_step_init()
        result = await flow.async_step_basic(basic_values(thermostats=["climate.new"]))
        assert result["step_id"] == "advanced"
        result = await flow.async_step_advanced({})
        assert "invalid_binding" in result["errors"].values()
        native.backend.hass.config_entries.async_update_entry.assert_not_called()
        controls = {"new": {"opening_entity": "number.valve"}}
        result = await flow.async_step_advanced(controls)
        assert result["type"] == "create_entry"
        assert result["data"]["thermostats"] == ["climate.new"]
        assert result["data"]["thermostat_controls"] == {
            "climate.new": {"opening_entity": "number.valve"}
        }

    asyncio.run(scenario())


@pytest.mark.parametrize("missing_runtime", [False, True])
def test_room_saves_without_manager_and_does_not_change_cached_catalog(
    native, missing_runtime
):
    async def scenario():
        await seed_presets(native)
        room = native.backend.room()
        await room.async_load()
        await room.async_update_catalog(
            native.backend.coordinator.presets, native.backend.coordinator.revision
        )
        native.backend.coordinator.manager_entry_id = None
        if missing_runtime:
            native.backend.hass.data.clear()
        cache = deepcopy(room.presets)
        storage = deepcopy(native.backend.Store.data)
        flow = native.flow()
        await flow.async_step_init()
        result = await flow.async_step_basic(basic_values())
        assert result["step_id"] == "advanced"
        result = await flow.async_step_advanced({})
        assert result["type"] == "create_entry"
        assert room.presets == cache
        assert native.backend.Store.data == storage

    asyncio.run(scenario())


def test_preset_create_name_only_all_configured_rooms_without_options_save(native):
    async def scenario():
        configured_unloaded_room(native)
        native.backend.hass.config_entries.async_reload = Mock()
        flow = manager_flow(native)
        menu = await flow.async_step_init()
        assert menu["menu_options"] == ["manager", "presets", "preset_apply"]
        result = await flow.async_step_preset_create()
        assert fields(result) == {"name": ""}
        assert native.backend.coordinator.presets == {}
        assert native.backend.Store.writes == []
        result = await flow.async_step_preset_create({"name": " Cozy "})
        assert result == {"type": "abort", "reason": "preset_saved"}
        presets = native.backend.coordinator.presets
        assert len(presets) == 1
        preset = next(iter(presets.values()))
        assert preset["name"] == "Cozy"
        assert preset["temperatures"] == {"room1": 18, "room2": 18}
        native.backend.hass.config_entries.async_update_entry.assert_not_called()
        native.backend.hass.config_entries.async_reload.assert_not_called()

    asyncio.run(scenario())


def test_preset_rename_keeps_key_and_every_temperature(native):
    async def scenario():
        await seed_presets(native)
        original = deepcopy(native.backend.coordinator.presets)
        flow = manager_flow(native)
        result = await flow.async_step_preset_edit({"preset_id": "night"})
        assert set(fields(result)) == {"name", "delete"}
        result = await flow.async_step_preset_values({"name": "Sleep", "delete": False})
        assert result["reason"] == "preset_saved"
        original["night"]["name"] = "Sleep"
        assert native.backend.coordinator.presets == original
        native.backend.hass.config_entries.async_update_entry.assert_not_called()

    asyncio.run(scenario())


def test_preset_delete_requires_explicit_confirmation(native):
    async def scenario():
        await seed_presets(native)
        original = deepcopy(native.backend.coordinator.presets)
        writes = list(native.backend.Store.writes)
        flow = manager_flow(native)
        await flow.async_step_preset_edit({"preset_id": "night"})
        result = await flow.async_step_preset_values({"name": "Night", "delete": True})
        assert result["step_id"] == "preset_delete_confirm"
        result = await flow.async_step_preset_delete_confirm({"confirm": False})
        assert result["type"] == "form"
        assert native.backend.coordinator.presets == original
        assert native.backend.Store.writes == writes
        result = await flow.async_step_preset_delete_confirm({"confirm": True})
        assert result["reason"] == "preset_deleted"
        assert native.backend.coordinator.presets == {"away": original["away"]}
        native.backend.hass.config_entries.async_update_entry.assert_not_called()

    asyncio.run(scenario())


@pytest.mark.parametrize("failure", ["version_conflict", "storage"])
def test_room_catalog_failure_does_not_save_options(native, monkeypatch, failure):
    async def scenario():
        await seed_presets(native)
        coordinator = native.backend.coordinator
        flow = native.flow()
        await flow.async_step_init()
        await flow.async_step_basic(basic_values())
        await flow.async_step_room_presets(
            {"Night": {"Target temperature": 22}, "Away": {"Target temperature": 19}}
        )
        if failure == "version_conflict":
            await coordinator.async_rename_preset(
                "night", "Sleep", coordinator.revision
            )
        else:

            async def fail_save(data):
                raise OSError("disk full")

            monkeypatch.setattr(coordinator._store, "async_save", fail_save)
        catalog = deepcopy(coordinator.presets)
        revision = coordinator.revision
        storage = deepcopy(native.backend.Store.data)
        entry = deepcopy(vars(native.entry))
        result = await flow.async_step_advanced({})
        assert result["step_id"] == "advanced"
        assert result["errors"] == {
            "base": "version_conflict"
            if failure == "version_conflict"
            else "operation_failed"
        }
        assert coordinator.presets == catalog
        assert coordinator.revision == revision
        assert native.backend.Store.data == storage
        assert vars(native.entry) == entry
        native.backend.hass.config_entries.async_update_entry.assert_not_called()

    asyncio.run(scenario())


@pytest.mark.parametrize("scope", ["all", "selected"])
def test_apply_scope_confirmation_and_named_partial_results(native, scope):
    async def scenario():
        configured_unloaded_room(native)
        native.backend.state("climate.b", "heat")
        room = native.backend.room()
        await room.async_load()
        await seed_presets(native)
        flow = manager_flow(native)
        result = await flow.async_step_preset_apply({"preset_id": "night"})
        assert result["step_id"] == "preset_apply_scope"
        result = await flow.async_step_preset_apply_scope({"scope": scope})
        if scope == "selected":
            assert result["step_id"] == "preset_apply_rooms"
            result = await flow.async_step_preset_apply_rooms(
                {"entry_ids": ["room1", "room2"]}
            )
        assert result["step_id"] == "preset_apply_confirm"
        assert result["description_placeholders"]["rooms"] == "Room, Guest Bedroom"
        assert room.preset_id == "none"
        result = await flow.async_step_preset_apply_confirm({"confirm": False})
        assert result["step_id"] == "preset_apply_confirm"
        assert room.preset_id == "none"
        result = await flow.async_step_preset_apply_confirm({"confirm": True})
        assert room.preset_id == "night"
        assert result["step_id"] == "preset_apply_result"
        assert result["errors"] == {"base": "partial_failure"}
        assert result["description_placeholders"] == {
            "succeeded": "Room",
            "failed": "Guest Bedroom",
        }
        result = await flow.async_step_preset_apply_result({})
        assert result["reason"] == "apply_finished"
        native.backend.hass.config_entries.async_update_entry.assert_not_called()

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "invalid_ids", [[], ["missing"], ["room1", "missing"], ["manager"]]
)
def test_selected_apply_rejects_invalid_rooms(native, invalid_ids):
    async def scenario():
        configured_unloaded_room(native)
        await seed_presets(native)
        flow = manager_flow(native)
        await flow.async_step_preset_apply({"preset_id": "night"})
        await flow.async_step_preset_apply_scope({"scope": "selected"})
        result = await flow.async_step_preset_apply_rooms({"entry_ids": invalid_ids})
        assert result["step_id"] == "preset_apply_rooms"
        assert result["errors"] == {"base": "no_rooms"}
        native.backend.hass.services.async_call.assert_not_called()
        result = await flow.async_step_preset_apply_rooms(
            {"entry_ids": ["room2", "room2"]}
        )
        assert result["step_id"] == "preset_apply_confirm"
        assert result["description_placeholders"]["rooms"] == "Guest Bedroom"
        result = await flow.async_step_preset_apply_confirm({"confirm": True})
        assert result["description_placeholders"] == {
            "succeeded": "-",
            "failed": "Guest Bedroom",
        }

    asyncio.run(scenario())


def test_concurrent_single_room_catalog_edits_merge_without_losing_other_values(native):
    async def scenario():
        await seed_presets(native)
        coordinator = native.backend.coordinator
        await asyncio.gather(
            coordinator.async_set_room_preset_temperature("night", "room1", 21),
            coordinator.async_set_room_preset_temperature("night", "room2", 19),
        )
        assert coordinator.presets["night"]["temperatures"] == {
            "room1": 21,
            "room2": 19,
        }
        assert coordinator.presets["away"]["temperatures"] == {"room1": 15, "room2": 14}
        assert coordinator.revision == 4
        assert native.backend.Store.data["clear_heat.catalog"]["revision"] == 4

    asyncio.run(scenario())


def test_grouped_options_roundtrip(native):
    async def scenario():
        flow = native.flow()
        await flow.async_step_init()
        await flow.async_step_basic(basic_values())
        result = await flow.async_step_advanced(
            {
                "heating_control": {"heating_hysteresis": 0.8, "early_stop_delta": 0.2},
                "residual_heat": {"estimate_expected_heating": True},
                "valve_settings": {"working_opening": 80},
            }
        )
        assert result["type"] == "create_entry"
        assert result["data"]["heating_hysteresis"] == 0.8
        assert result["data"]["early_stop_delta"] == 0.2
        assert result["data"]["estimate_expected_heating"] is True
        assert result["data"]["working_opening"] == 80
        assert (
            not {"heating_control", "residual_heat", "valve_settings"}
            & result["data"].keys()
        )

    asyncio.run(scenario())


def test_grouped_bindings_preserve_omitted_and_clear_optional_accuracy(native):
    async def scenario():
        controls = {
            "climate.a": {
                "opening_entity": "number.valve",
                "accuracy_entity": "number.accuracy",
            }
        }
        native.entry.options.update(
            heating_control_enabled=True, thermostat_controls=controls
        )
        native.backend.state("number.valve", "0", min=0, max=100, step=1)
        native.backend.state("number.accuracy", "-0.2", min=-1, max=-0.2, step=0.1)
        flow = native.flow()
        await flow.async_step_init()
        form = await flow.async_step_basic(basic_values())
        groups = {
            key.schema: value for key, value in form["data_schema"].schema.items()
        }
        bindings = {
            key: value
            for key, value in groups["valve_settings"].schema.schema.items()
            if ": " in key.schema
        }
        heading = next(iter(bindings)).schema.split(": ", 1)[0]
        assert all(group.options.get("collapsed", False) for group in groups.values())
        result = await flow.async_step_advanced({})
        assert result["data"]["thermostat_controls"] == controls
        flow = native.flow()
        await flow.async_step_init()
        await flow.async_step_basic(basic_values())
        result = await flow.async_step_advanced(
            {"valve_settings": {f"{heading}: opening_entity": "number.valve"}}
        )
        assert result["type"] == "create_entry"
        assert result["data"]["thermostat_controls"] == {
            "climate.a": {"opening_entity": "number.valve"}
        }

    asyncio.run(scenario())


def test_grouped_adaptive_prerequisites_keep_draft(native):
    async def scenario():
        flow = native.flow()
        await flow.async_step_init()
        await flow.async_step_basic(basic_values())
        result = await flow.async_step_advanced(
            {
                "residual_heat": {
                    "adaptive_early_stop": True,
                    "estimate_expected_heating": False,
                }
            }
        )
        assert result["type"] == "form"
        assert "adaptive_requires_estimation" in result["errors"].values()
        assert nested_fields(result)["residual_heat"]["adaptive_early_stop"] is True
        native.backend.hass.config_entries.async_update_entry.assert_not_called()

    asyncio.run(scenario())


def test_binding_heading_rename_does_not_drop_submitted_values(native):
    async def scenario():
        native.backend.state("climate.a", "heat", friendly_name="Before")
        flow = native.flow()
        await flow.async_step_init()
        form = await flow.async_step_basic(basic_values())
        groups = {
            key.schema: value for key, value in form["data_schema"].schema.items()
        }
        heading = next(
            key.schema.split(": ", 1)[0]
            for key, value in groups["valve_settings"].schema.schema.items()
            if ": " in key.schema
        )
        native.backend.state("climate.a", "heat", friendly_name="After")
        result = await flow.async_step_advanced(
            {"valve_settings": {f"{heading}: opening_entity": "number.valve"}}
        )
        assert result["data"]["thermostat_controls"] == {
            "climate.a": {"opening_entity": "number.valve"}
        }

    asyncio.run(scenario())


def test_advanced_form_never_nests_expandable_sections(native):
    async def scenario():
        flow = native.flow()
        await flow.async_step_init()
        form = await flow.async_step_basic(basic_values())
        groups = {
            key.schema: value for key, value in form["data_schema"].schema.items()
        }
        assert set(groups) == {"heating_control", "residual_heat", "valve_settings"}
        for group in groups.values():
            nested = [
                field
                for field in group.schema.schema.values()
                if isinstance(field, Section)
            ]
            assert not nested

    asyncio.run(scenario())


def test_thermostat_selector_only_includes_its_device_and_saved_bindings(
    native, monkeypatch
):
    async def scenario():
        flow = native.flow()
        er = flow._room_form.__globals__["er"]
        registry = SimpleNamespace(
            async_get=lambda entity: SimpleNamespace(
                device_id="device_a", platform="mqtt"
            )
        )
        monkeypatch.setattr(er, "async_get", lambda hass: registry)
        monkeypatch.setattr(
            er,
            "async_entries_for_device",
            lambda registry, device: [
                SimpleNamespace(entity_id="number.own_valve"),
                SimpleNamespace(entity_id="number.own_accuracy"),
                SimpleNamespace(entity_id="sensor.battery"),
            ],
        )
        native.backend.state("climate.a", "heat", friendly_name="Bathroom thermostat")
        native.entry.options["thermostat_controls"] = {
            "climate.a": {"opening_entity": "number.saved_legacy"}
        }
        await flow.async_step_init()
        form = await flow.async_step_basic(basic_values())
        groups = {
            key.schema: value for key, value in form["data_schema"].schema.items()
        }
        groups = {
            key.schema: value
            for key, value in groups["valve_settings"].schema.schema.items()
            if ": " in key.schema
        }
        assert len(groups) == 2
        assert all(key.startswith("Bathroom thermostat: ") for key in groups)
        for validator in groups.values():
            assert set(validator[0]["include_entities"]) == {
                "number.own_valve",
                "number.own_accuracy",
                "number.saved_legacy",
            }

    asyncio.run(scenario())


def test_preset_headings_are_above_temperature_fields_without_summary(native):
    async def scenario():
        await seed_presets(native)
        flow = native.flow()
        await flow.async_step_init()
        form = await flow.async_step_basic(basic_values())
        assert form["step_id"] == "room_presets"
        assert set(form["description_placeholders"]) == {"room"}
        assert nested_fields(form) == {
            "Night": {"Target temperature": 18},
            "Away": {"Target temperature": 15},
        }
        for group in form["data_schema"].schema.values():
            assert isinstance(group, Section)
            assert group.options["collapsed"] is False

    asyncio.run(scenario())


def test_duplicate_thermostat_names_have_no_entity_ids(native):
    async def scenario():
        native.backend.state("climate.a", "heat", friendly_name="Radiator")
        native.backend.state("climate.b", "heat", friendly_name="Radiator")
        flow = native.flow()
        await flow.async_step_init()
        form = await flow.async_step_basic(
            basic_values(thermostats=["climate.a", "climate.b"])
        )
        valves = next(
            value
            for key, value in form["data_schema"].schema.items()
            if key.schema == "valve_settings"
        )
        assert {"Radiator", "Radiator (2)"} <= {
            key.schema.split(": ", 1)[0] for key in valves.schema.schema
        }
        assert not any("climate." in heading for heading in fields(form))

    asyncio.run(scenario())


def test_unregistered_thermostat_does_not_offer_unrelated_entities(native):
    async def scenario():
        native.backend.hass.states.async_all = lambda domain: [
            SimpleNamespace(entity_id="number.other_valve")
        ]
        flow = native.flow()
        await flow.async_step_init()
        form = await flow.async_step_basic(basic_values())
        valves = next(
            value
            for key, value in form["data_schema"].schema.items()
            if key.schema == "valve_settings"
        )
        bindings = [
            value
            for key, value in valves.schema.schema.items()
            if key.schema.startswith("a: ")
        ]
        assert len(bindings) == 2
        for validator in bindings:
            assert validator[0]["include_entities"] == []
            assert validator[0]["exclude_entities"] == ["number.other_valve"]

    asyncio.run(scenario())
