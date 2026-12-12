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
