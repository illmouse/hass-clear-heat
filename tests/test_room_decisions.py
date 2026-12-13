"""Coordinator snapshots for the room decision indicators."""

import asyncio

import pytest
from test_backend import backend  # noqa: F401
from test_control import controlled_room, run, runtime  # noqa: F401


def test_snapshot_request_and_opportunistic_relay_transitions(runtime):  # noqa: F811
    async def scenario():
        owner = controlled_room(runtime)
        guest = controlled_room(runtime, "room2", temperature=19.8)
        guest.config.opportunistic_heating = True
        coordinator = runtime.coordinator
        coordinator.manager_entry_id = "manager"
        runtime.state("switch.boiler", "on")
        await coordinator.async_configure_boiler("switch.boiler")
        assert coordinator.room_decisions[owner.entry_id] == (True, False)
        assert coordinator.room_decisions[guest.entry_id] == (False, True)
        for relay, expected in [("off", False), ("unknown", None), ("on", True)]:
            runtime.state("switch.boiler", relay)
            await coordinator.async_evaluate_control()
            assert coordinator.room_decisions[guest.entry_id] == (False, expected)
        runtime.state("sensor.room1", "unavailable")
        await coordinator.async_evaluate_control()
        assert owner.own_demand
        assert coordinator.room_decisions[owner.entry_id] == (False, False)

    run(runtime, scenario)


def test_snapshot_failure_clears_previous_and_recovery_notifies(runtime):  # noqa: F811
    async def scenario():
        room = controlled_room(runtime)
        coordinator = runtime.coordinator
        coordinator.manager_entry_id = "manager"
        runtime.state("switch.boiler", "on")
        await coordinator.async_configure_boiler("switch.boiler")
        notifications = []
        coordinator.async_add_listener(
            lambda: notifications.append(coordinator.room_decisions)
        )
        room.update_thermal = lambda: (_ for _ in ()).throw(RuntimeError("failure"))
        with pytest.raises(RuntimeError, match="failure"):
            await coordinator.async_evaluate_control()
        assert coordinator.room_decisions is None
        assert notifications == [None]
        del room.update_thermal
        await coordinator.async_evaluate_control()
        assert coordinator.room_decisions[room.entry_id] == (True, False)
        assert notifications[-1] == coordinator.room_decisions

    run(runtime, scenario)


@pytest.mark.parametrize(
    "condition", ["off", "stop", "missing_temperature", "missing_control"]
)
def test_unknown_relay_definite_inhibition(runtime, condition):  # noqa: F811
    async def scenario():
        room = controlled_room(runtime, temperature=19.8)
        room.config.opportunistic_heating = True
        room.config.early_stop_delta = 0.1
        if condition == "off":
            room.hvac_mode = "off"
        elif condition == "stop":
            runtime.state("sensor.room1", "20", unit_of_measurement="°C")
        elif condition == "missing_temperature":
            room.own_demand = True
            runtime.state("sensor.room1", "unavailable")
        else:
            room.config.thermostats.append("climate.second")
        runtime.state("switch.boiler", "unknown")
        await runtime.coordinator.async_configure_boiler("switch.boiler")
        assert runtime.coordinator.room_decisions[room.entry_id] == (False, False)
        if condition == "missing_temperature":
            assert room.own_demand

    run(runtime, scenario)


def test_command_failure_preserves_completed_request(runtime):  # noqa: F811
    async def scenario():
        room = controlled_room(runtime)
        runtime.state("switch.boiler", "off")
        runtime.hass.services.async_call.side_effect = runtime.HAError("failed")
        await runtime.coordinator.async_configure_boiler("switch.boiler")
        assert runtime.coordinator.room_decisions[room.entry_id] == (True, False)
        assert runtime.coordinator.boiler_error

    run(runtime, scenario)


def test_partial_room_failure_cannot_publish_partial_snapshot(runtime):  # noqa: F811
    async def scenario():
        first = controlled_room(runtime)
        second = controlled_room(runtime, "room2")
        runtime.state("switch.boiler", "on")
        await runtime.coordinator.async_configure_boiler("switch.boiler")
        assert runtime.coordinator.room_decisions[first.entry_id] == (True, False)
        second.update_thermal = lambda: (_ for _ in ()).throw(RuntimeError("partial"))
        with pytest.raises(RuntimeError, match="partial"):
            await runtime.coordinator.async_evaluate_control()
        assert runtime.coordinator.room_decisions is None
        del second.update_thermal

    run(runtime, scenario)


def test_repeated_evaluation_preserves_snapshot_until_new_result(runtime):  # noqa: F811
    async def scenario():
        room = controlled_room(runtime)
        coordinator = runtime.coordinator
        runtime.state("switch.boiler", "on")
        await coordinator.async_configure_boiler("switch.boiler")
        notifications = []
        coordinator.async_add_listener(
            lambda: notifications.append(coordinator.room_decisions)
        )
        await coordinator.async_evaluate_control()
        assert notifications == [{room.entry_id: (True, False)}]
        room.hvac_mode = "off"
        await coordinator.async_evaluate_control()
        assert notifications[-1] == {room.entry_id: (False, False)}
        assert None not in notifications

    run(runtime, scenario)


def test_cancelled_waiter_preserves_snapshot(runtime):  # noqa: F811
    async def scenario():
        room = controlled_room(runtime)
        coordinator = runtime.coordinator
        await coordinator.async_evaluate_control()
        room.hvac_mode = "off"
        await coordinator.async_evaluate_control()
        completed_snapshot = coordinator.room_decisions
        assert completed_snapshot == {room.entry_id: (False, False)}
        async with coordinator._control_lock:
            task = asyncio.create_task(coordinator.async_evaluate_control())
            await asyncio.sleep(0)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert coordinator.room_decisions is completed_snapshot

    run(runtime, scenario)


def test_invalidation_during_evaluation_prevents_stale_snapshot(runtime):  # noqa: F811
    async def scenario():
        room = controlled_room(runtime)
        coordinator = runtime.coordinator
        await coordinator.async_evaluate_control()
        while runtime.tasks:
            tasks, runtime.tasks = runtime.tasks, []
            await asyncio.gather(*tasks)
        started = asyncio.Event()
        resume = asyncio.Event()
        original = coordinator.history.async_record

        async def pause(*args, **kwargs):
            started.set()
            await resume.wait()
            return await original(*args, **kwargs)

        coordinator.history.async_record = pause

        async def reconcile():
            pass

        room.async_reconcile = reconcile
        room.hvac_mode = "off"
        task = asyncio.create_task(coordinator.async_evaluate_control())
        await started.wait()
        await coordinator.async_release_boiler()
        assert coordinator.room_decisions is None
        resume.set()
        await task
        assert coordinator.room_decisions is None
        coordinator.history.async_record = original
        await coordinator.async_evaluate_control()
        assert coordinator.room_decisions == {room.entry_id: (False, False)}

    run(runtime, scenario)
