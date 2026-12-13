"""Boiler lifecycle regressions through options and startup entry points."""

import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from test_backend import backend  # noqa: F401
from test_control import controlled_room, run, runtime, switch_calls  # noqa: F401


def options_callback():
    source = Path("custom_components/clear_heat/__init__.py").read_text()
    function = next(
        node
        for node in ast.parse(source).body
        if isinstance(node, ast.AsyncFunctionDef)
        and node.name == "_async_update_options"
    )
    namespace = {"DOMAIN": "clear_heat"}
    exec(  # noqa: S102 - trusted local callback
        compile(ast.Module(body=[function], type_ignores=[]), "<options>", "exec"),
        namespace,
    )
    return namespace["_async_update_options"]


def test_startup_does_not_command_boiler_before_rooms_load(runtime):  # noqa: F811
    async def scenario():
        runtime.hass.is_running = False
        runtime.state("switch.boiler", "on")
        await runtime.coordinator.async_configure_boiler("switch.boiler")
        assert switch_calls(runtime) == []
        room = controlled_room(runtime, temperature=19.8)
        room.own_demand = True
        await room.async_reconcile()
        assert switch_calls(runtime) == []
        runtime.hass.is_running = True
        await runtime.coordinator.async_evaluate_control()
        assert room.heating_allowed
        assert switch_calls(runtime) == []
        runtime.state("sensor.room1", "20", unit_of_measurement="°C")
        await runtime.coordinator.async_evaluate_control()
        assert switch_calls(runtime)[0].args[1] == "turn_off"

    run(runtime, scenario)


@pytest.mark.parametrize("outcome", ["success", "false", "exception"])
def test_options_reload_holds_boiler_and_always_releases_gate(runtime, outcome):  # noqa: F811
    async def scenario():
        room = controlled_room(runtime, temperature=19.8)
        room.own_demand = True
        runtime.state("switch.boiler", "on")
        runtime.coordinator.boiler_entity = "switch.boiler"
        runtime.hass.data = {"clear_heat": runtime.coordinator}
        entry = SimpleNamespace(entry_id=room.entry_id, data={"kind": "room"})

        async def reload(_entry_id):
            runtime.coordinator.rooms.pop(room.entry_id)
            await runtime.coordinator.async_evaluate_control()
            assert switch_calls(runtime) == []
            if outcome == "exception":
                raise RuntimeError("setup failed")
            if outcome == "false":
                return False
            runtime.coordinator.rooms[room.entry_id] = room
            await runtime.coordinator.async_evaluate_control()
            return True

        runtime.hass.config_entries = SimpleNamespace(
            async_reload=AsyncMock(side_effect=reload)
        )
        if outcome == "exception":
            with pytest.raises(RuntimeError, match="setup failed"):
                await options_callback()(runtime.hass, entry)
        else:
            await options_callback()(runtime.hass, entry)
        assert runtime.coordinator.reloading_entries == 0
        if outcome == "success":
            assert switch_calls(runtime) == []
            assert room.own_demand
        else:
            assert switch_calls(runtime)[0].args[1] == "turn_off"

    run(runtime, scenario)


def test_startup_does_not_close_valves_before_control_is_ready(runtime):  # noqa: F811
    async def scenario():
        room = controlled_room(runtime, temperature=19.8)
        room.own_demand = True
        runtime.state("number.room1_opening", "100", min=0, max=100, step=1)
        runtime.hass.is_running = False
        await room.async_reconcile()
        assert room.own_demand
        runtime.hass.services.async_call.assert_not_called()

    run(runtime, scenario)


def test_real_room_removal_still_stops_boiler(runtime):  # noqa: F811
    async def scenario():
        room = controlled_room(runtime)
        runtime.state("switch.boiler", "on")
        runtime.coordinator.boiler_entity = "switch.boiler"
        runtime.coordinator.rooms.pop(room.entry_id)
        await runtime.coordinator.async_evaluate_control()
        assert switch_calls(runtime)[0].args[1] == "turn_off"

    run(runtime, scenario)


def test_overlapping_option_reloads_release_only_after_last_reload(runtime):  # noqa: F811
    import asyncio

    async def scenario():
        first = controlled_room(runtime)
        second = controlled_room(runtime, "room2")
        runtime.state("switch.boiler", "on")
        runtime.coordinator.boiler_entity = "switch.boiler"
        runtime.hass.data = {"clear_heat": runtime.coordinator}
        entered = {room.entry_id: asyncio.Event() for room in (first, second)}
        release = {room.entry_id: asyncio.Event() for room in (first, second)}

        async def reload(entry_id):
            runtime.coordinator.rooms.pop(entry_id)
            entered[entry_id].set()
            await release[entry_id].wait()
            return False

        runtime.hass.config_entries = SimpleNamespace(
            async_reload=AsyncMock(side_effect=reload)
        )
        callback = options_callback()
        tasks = [
            asyncio.create_task(
                callback(
                    runtime.hass,
                    SimpleNamespace(entry_id=room.entry_id, data={"kind": "room"}),
                )
            )
            for room in (first, second)
        ]
        await asyncio.gather(*(event.wait() for event in entered.values()))
        assert runtime.coordinator.reloading_entries == 2
        release[first.entry_id].set()
        await tasks[0]
        assert runtime.coordinator.reloading_entries == 1
        assert switch_calls(runtime) == []
        release[second.entry_id].set()
        await tasks[1]
        assert runtime.coordinator.reloading_entries == 0
        assert switch_calls(runtime)[0].args[1] == "turn_off"

    run(runtime, scenario)


def test_start_event_reconciles_loaded_rooms(runtime):  # noqa: F811
    async def scenario():
        source = Path("custom_components/clear_heat/__init__.py").read_text()
        setup = next(
            node
            for node in ast.parse(source).body
            if isinstance(node, ast.AsyncFunctionDef) and node.name == "async_setup"
        )
        callback = next(
            node
            for node in setup.body
            if isinstance(node, ast.AsyncFunctionDef) and node.name == "started"
        )
        room = controlled_room(runtime, temperature=19.8)
        room.own_demand = True
        room.async_reconcile = AsyncMock(wraps=room.async_reconcile)
        namespace = {"coordinator": runtime.coordinator}
        exec(  # noqa: S102 - trusted local callback
            compile(ast.Module(body=[callback], type_ignores=[]), "<startup>", "exec"),
            namespace,
        )
        runtime.state("switch.boiler", "on")
        runtime.coordinator.boiler_entity = "switch.boiler"
        await namespace["started"](None)
        room.async_reconcile.assert_awaited()
        assert room.heating_allowed
        assert switch_calls(runtime) == []

    run(runtime, scenario)


@pytest.mark.parametrize("initial", ["unknown", "off", "unavailable"])
@pytest.mark.parametrize("resolution", ["on", "off", "timeout"])
def test_startup_snapshot_preserves_open_valve_until_fresh_report_or_bound(
    runtime,  # noqa: F811
    monkeypatch,
    initial,
    resolution,
):
    import sys

    async def scenario():
        coordinator = runtime.coordinator
        coordinator._startup_reconciliation = True
        clock = [100.0]
        monkeypatch.setattr(
            sys.modules[coordinator.__module__], "monotonic", lambda: clock[0]
        )
        room = controlled_room(runtime, temperature=19.8)
        room.config.opportunistic_heating = True
        runtime.state("number.room1_opening", "100", min=0, max=100, step=1)
        runtime.state("switch.boiler", initial)
        coordinator.boiler_entity = "switch.boiler"
        await room.async_reconcile()
        assert room.startup_reconciliation
        assert room.command_status == "pending"
        assert not any(
            c.args[0] == "number"
            for c in runtime.hass.services.async_call.await_args_list
        )
        assert not room.own_demand
        assert not room.heating_allowed
        if resolution == "timeout":
            clock[0] += 61
        else:
            old = runtime.hass.states.get("switch.boiler")
            runtime.state("switch.boiler", resolution)
            coordinator._boiler_changed(
                SimpleNamespace(
                    data={
                        "entity_id": "switch.boiler",
                        "old_state": old,
                        "new_state": runtime.hass.states.get("switch.boiler"),
                    }
                )
            )
        await room.async_reconcile()
        assert not room.startup_reconciliation
        assert room.heating_allowed == (resolution == "on")
        calls = runtime.hass.services.async_call.await_args_list
        assert any(
            c.args[0] == "number" and c.args[2]["value"] == 0 for c in calls
        ) == (resolution != "on")
        if resolution == "on":
            runtime.state("switch.boiler", "off")
            await room.async_reconcile()
            assert not room.heating_allowed
            assert not room.startup_reconciliation

    run(runtime, scenario)


@pytest.mark.parametrize("stop", ["off", "hot", "sensor_missing"])
def test_startup_preservation_never_masks_stop_conditions(runtime, stop):  # noqa: F811
    async def scenario():
        runtime.coordinator._startup_reconciliation = True
        room = controlled_room(runtime, temperature=19.8)
        room.config.opportunistic_heating = True
        runtime.state("number.room1_opening", "100", min=0, max=100, step=1)
        runtime.state("switch.boiler", "unknown")
        runtime.coordinator.boiler_entity = "switch.boiler"
        if stop == "off":
            room.hvac_mode = "off"
        else:
            runtime.state(
                "sensor.room1",
                "20" if stop == "hot" else "unavailable",
                unit_of_measurement="°C",
            )
        await room.async_reconcile()
        assert not room.startup_reconciliation
        assert any(
            c.args[0] == "number" and c.args[2]["value"] == 0
            for c in runtime.hass.services.async_call.await_args_list
        )

    run(runtime, scenario)


def test_startup_ready_climate_waits_for_unknown_opening(runtime):  # noqa: F811
    async def scenario():
        runtime.coordinator._startup_reconciliation = True
        room = controlled_room(runtime, temperature=19.8)
        room.config.opportunistic_heating = True
        room.own_demand = True
        runtime.state("number.room1_opening", "unknown")
        await room.async_reconcile()
        assert not any(
            c.args[0:2] == ("climate", "set_hvac_mode")
            and c.args[2].get("hvac_mode") == "off"
            for c in runtime.hass.services.async_call.await_args_list
        )
        assert room.command_status == "pending"
        runtime.state("number.room1_opening", "100", min=0, max=100, step=1)
        await room.async_reconcile()
        assert room.command_status == "sent"

    run(runtime, scenario)


def test_startup_binding_change_schedules_recovery(runtime):  # noqa: F811
    import asyncio

    async def scenario():
        runtime.coordinator._startup_reconciliation = True
        room = controlled_room(runtime)
        runtime.state("number.room1_opening", "unknown")
        await room.async_reconcile()
        assert room.command_status == "pending"
        old = runtime.hass.states.get("number.room1_opening")
        runtime.state("number.room1_opening", "0", min=0, max=100, step=1)
        room._changed(SimpleNamespace(data={
            "entity_id": "number.room1_opening",
            "old_state": old,
            "new_state": runtime.hass.states.get("number.room1_opening"),
        }))
        await asyncio.gather(*runtime.tasks)
        assert room.command_status == "sent"
        assert room.heating_allowed

    run(runtime, scenario)


def test_startup_waits_for_all_trv_bindings_and_recovers(runtime):  # noqa: F811
    async def scenario():
        runtime.coordinator._startup_reconciliation = True
        room = controlled_room(runtime)
        room.config.thermostats.append("climate.second")
        room.config.thermostat_controls["climate.second"] = {
            "opening_entity": "number.second_opening",
            "accuracy_entity": "number.second_accuracy",
        }
        runtime.state("climate.second", "unavailable")
        runtime.state("number.second_opening", "unknown")
        runtime.state("number.second_accuracy", "unknown")
        for entity, state, attrs in (
            ("climate.second", "heat", {"temperature": 20}),
            ("number.second_opening", "0", {"min": 0, "max": 100, "step": 1}),
            ("number.second_accuracy", "-0.2", {"min": -5, "max": 5, "step": 0.1}),
        ):
            await room.async_reconcile()
            assert room.command_status == "pending"
            assert not room.heating_allowed
            assert not runtime.hass.services.async_call.await_args_list
            runtime.state(entity, state, **attrs)
        await room.async_reconcile()
        assert room.command_status == "sent"
        assert room.heating_allowed
        assert not room.errors

    run(runtime, scenario)


@pytest.mark.parametrize("stop", ["off", "hot", "sensor_missing"])
def test_binding_wait_does_not_mask_stop(runtime, stop):  # noqa: F811
    async def scenario():
        runtime.coordinator._startup_reconciliation = True
        room = controlled_room(runtime)
        room.own_demand = True
        runtime.state("number.room1_opening", "unknown")
        if stop == "off":
            room.hvac_mode = "off"
        else:
            runtime.state("sensor.room1", "20" if stop == "hot" else "unknown")
        await room.async_reconcile()
        assert not room.heating_allowed
        assert room.command_status == "error"
        assert any(
            c.args[0:2] == ("climate", "set_hvac_mode")
            and c.args[2].get("hvac_mode") == "off"
            for c in runtime.hass.services.async_call.await_args_list
        )

    run(runtime, scenario)


def test_startup_binding_timeout_and_later_recovery(runtime, monkeypatch):  # noqa: F811
    import sys

    async def scenario():
        runtime.coordinator._startup_reconciliation = True
        room = controlled_room(runtime)
        clock = [100.0]
        monkeypatch.setattr(sys.modules[room.__class__.__module__], "monotonic", lambda: clock[0])
        runtime.state("number.room1_opening", "unknown")
        await room.async_reconcile()
        assert room.command_status == "pending"
        clock[0] += 61
        await room.async_reconcile()
        assert room.command_status == "error"
        assert any(c.args[0:2] == ("climate", "set_hvac_mode") for c in runtime.hass.services.async_call.await_args_list)
        runtime.state("number.room1_opening", "0", min=0, max=100, step=1)
        await room.async_reconcile()
        assert room.command_status == "sent"
        assert room.heating_allowed

    run(runtime, scenario)


def test_runtime_control_loss_and_service_failure_remain_safe(runtime):  # noqa: F811
    async def scenario():
        runtime.coordinator._startup_reconciliation = True
        room = controlled_room(runtime)
        await room.async_reconcile()
        assert room.command_status == "sent"
        runtime.hass.services.async_call.reset_mock()
        runtime.state("number.room1_opening", "unknown")
        await room.async_reconcile()
        assert room.command_status == "error"
        assert any(c.args[0:2] == ("climate", "set_hvac_mode") for c in runtime.hass.services.async_call.await_args_list)
        runtime.state("number.room1_opening", "0", min=0, max=100, step=1)
        async def fail_number(domain, service, data, **kwargs):
            if domain == "number":
                raise runtime.HAError("service failed")
        runtime.hass.services.async_call.reset_mock()
        runtime.hass.services.async_call.side_effect = fail_number
        await room.async_reconcile()
        assert room.command_status == "error"
        assert any(c.args[0:2] == ("climate", "set_hvac_mode") for c in runtime.hass.services.async_call.await_args_list)

    run(runtime, scenario)


def test_binding_disappears_during_startup_service_call(runtime):  # noqa: F811
    async def scenario():
        runtime.coordinator._startup_reconciliation = True
        room = controlled_room(runtime)
        room.config.thermostat_controls["climate.room1"]["accuracy_entity"] = "number.accuracy"
        runtime.state("number.accuracy", "0", min=-5, max=5, step=0.1)
        async def lose_accuracy(domain, service, data, **kwargs):
            if domain == "number" and data["entity_id"] == "number.room1_opening":
                runtime.state("number.accuracy", "unknown")
        runtime.hass.services.async_call.side_effect = lose_accuracy
        await room.async_reconcile()
        assert room.command_status == "pending"
        assert not any(c.args[0:2] == ("climate", "set_hvac_mode") for c in runtime.hass.services.async_call.await_args_list)
        runtime.hass.services.async_call.side_effect = None
        runtime.state("number.accuracy", "0", min=-5, max=5, step=0.1)
        await room.async_reconcile()
        assert room.command_status == "sent"

    run(runtime, scenario)
