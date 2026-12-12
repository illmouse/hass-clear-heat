"""Runtime heating decisions and reconciliation regressions."""

import asyncio
from unittest.mock import AsyncMock, call

import pytest
from test_backend import backend  # noqa: F401 - shared HA boundary fixture


@pytest.fixture
def runtime(backend):  # noqa: F811 - imported pytest fixture
    backend.tasks = []

    def create_task(coro):
        task = asyncio.create_task(coro)
        backend.tasks.append(task)
        return task

    backend.hass.async_create_task = create_task
    backend.coordinator.history.async_record = AsyncMock(return_value="decision-id")
    return backend


def run(runtime, scenario):
    async def execute():
        try:
            await asyncio.wait_for(scenario(), timeout=2)
            while runtime.tasks:
                tasks, runtime.tasks = runtime.tasks, []
                await asyncio.wait_for(asyncio.gather(*tasks), timeout=2)
        finally:
            pending = [
                task
                for task in asyncio.all_tasks()
                if task is not asyncio.current_task()
            ]
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)

    asyncio.run(execute())


def controlled_room(runtime, entry_id="room1", temperature=19):
    room = runtime.room(entry_id)
    room.config.heating_control_enabled = True
    room.config.temperature_sensor = f"sensor.{entry_id}"
    room.config.temperature_inputs = []
    room.config.thermostats = [f"climate.{entry_id}"]
    room.config.thermostat_controls = {
        f"climate.{entry_id}": {"opening_entity": f"number.{entry_id}_opening"}
    }
    room.hvac_mode = "heat"
    room.target_temperature = 20
    runtime.state(f"sensor.{entry_id}", str(temperature), unit_of_measurement="°C")
    runtime.state(f"climate.{entry_id}", "heat", temperature=20, hvac_action="idle")
    runtime.state(f"number.{entry_id}_opening", "0", min=0, max=100, step=1)
    return room


def switch_calls(runtime):
    return [
        item
        for item in runtime.hass.services.async_call.await_args_list
        if item.args[0] == "switch"
    ]


@pytest.mark.parametrize(
    ("temperature", "previous", "demand", "reason"),
    [
        (19.601, False, False, "within_hysteresis"),
        (19.6, False, True, "own_demand"),
        (19.599, False, True, "own_demand"),
        (19.601, True, True, "own_demand"),
        (19.799, True, True, "own_demand"),
        (19.8, True, False, "stop_threshold_reached"),
        (19.801, True, False, "stop_threshold_reached"),
    ],
)
def test_own_demand_hysteresis_thresholds(
    runtime, temperature, previous, demand, reason
):
    async def scenario():
        room = controlled_room(runtime, temperature=temperature)
        room.config.early_stop_delta = 0.2
        room.own_demand = previous
        await room.async_load()
        room.hvac_mode = "heat"
        room.target_temperature = 20
        room.own_demand = previous
        await room.async_reconcile()
        assert room.own_demand is demand
        assert room.heating_allowed is demand
        assert room.decision_reason == reason
        assert room.hvac_action == ("heating" if demand else "idle")
        if demand != previous:
            assert (
                runtime.Store.data["clear_heat.room.room1"]["own_demand"] is demand
            )

    run(runtime, scenario)


def test_opportunistic_heating_never_feeds_back_into_boiler_demand(runtime):
    async def scenario():
        owner = controlled_room(runtime)
        participant = controlled_room(runtime, "room2", temperature=19.8)
        participant.config.opportunistic_heating = True
        runtime.state("switch.boiler", "on")
        await runtime.coordinator.async_configure_boiler("switch.boiler")
        assert owner.own_demand
        assert not participant.own_demand
        assert participant.heating_allowed
        assert participant.decision_reason == "opportunistic_heating"
        runtime.hass.services.async_call.reset_mock()
        runtime.state("sensor.room1", "20", unit_of_measurement="°C")
        for _ in range(3):
            await runtime.coordinator.async_evaluate_control()
            assert not owner.own_demand
            assert not participant.own_demand
            assert participant.heating_allowed
        assert switch_calls(runtime) == [
            call("switch", "turn_off", {"entity_id": "switch.boiler"}, blocking=True)
        ]
        runtime.state("switch.boiler", "off")
        await participant.async_reconcile()
        assert not participant.heating_allowed
        assert participant.decision_reason == "within_hysteresis"
        assert not any(item.args[1] == "turn_on" for item in switch_calls(runtime))

    run(runtime, scenario)


def test_no_boiler_binding_never_calls_switch(runtime):
    async def scenario():
        room = controlled_room(runtime)
        runtime.state("switch.unrelated", "on")
        await room.async_reconcile()
        assert room.own_demand and room.heating_allowed
        await room.async_set_temperature(hvac_mode="off")
        await runtime.coordinator.async_evaluate_control()
        assert not room.own_demand and not room.heating_allowed
        assert switch_calls(runtime) == []

    run(runtime, scenario)


def test_off_closes_valve_and_boiler_without_target_or_heat_command(runtime):
    async def scenario():
        room = controlled_room(runtime)
        room.config.opportunistic_heating = True
        room.own_demand = True
        room.heating_allowed = True
        runtime.state("number.room1_opening", "100", min=0, max=100, step=1)
        runtime.state("switch.boiler", "on")
        runtime.coordinator.boiler_entity = "switch.boiler"
        await room.async_set_temperature(hvac_mode="off")
        assert not room.own_demand and not room.heating_allowed
        assert room.decision_reason == "user_off"
        assert room.hvac_action == "off"
        calls = runtime.hass.services.async_call.await_args_list
        assert (
            call(
                "number",
                "set_value",
                {"entity_id": "number.room1_opening", "value": 0},
                blocking=True,
            )
            in calls
        )
        assert (
            call(
                "climate",
                "set_hvac_mode",
                {"entity_id": "climate.room1", "hvac_mode": "off"},
                blocking=True,
            )
            in calls
        )
        assert (
            call("switch", "turn_off", {"entity_id": "switch.boiler"}, blocking=True)
            in calls
        )
        assert not any(item.args[1] in ("set_temperature", "turn_on") for item in calls)

    run(runtime, scenario)


@pytest.mark.parametrize(
    "failure",
    [
        "missing_binding",
        "missing_opening",
        "unknown_opening",
        "unavailable_opening",
        "unavailable_trv",
        "range",
    ],
)
def test_unusable_controls_cannot_request_boiler_and_recover(runtime, failure):
    async def scenario():
        room = controlled_room(runtime)
        if failure == "missing_binding":
            room.config.thermostat_controls = {}
        elif failure == "missing_opening":
            room.config.thermostat_controls["climate.room1"]["opening_entity"] = (
                "number.absent"
            )
        elif failure == "unavailable_trv":
            runtime.state("climate.room1", "unavailable")
        elif failure == "range":
            runtime.state("number.room1_opening", "0", min=0, max=50, step=1)
        else:
            runtime.state("number.room1_opening", failure.removesuffix("_opening"))
        runtime.state("switch.boiler", "off")
        await runtime.coordinator.async_configure_boiler("switch.boiler")
        await room.async_reconcile()
        assert room.own_demand
        assert not room.control_usable
        assert not room.heating_allowed
        assert room.decision_reason == "control_unavailable"
        if failure != "range":
            assert "climate.room1" in room.errors
        else:
            # Zero remains a valid close command for the reduced range.
            assert not room.errors
        assert switch_calls(runtime) == []
        room.config.thermostat_controls = {
            "climate.room1": {"opening_entity": "number.room1_opening"}
        }
        runtime.state("climate.room1", "heat", temperature=20)
        runtime.state("number.room1_opening", "0", min=0, max=100, step=1)
        await room.async_reconcile()
        assert room.control_usable and room.heating_allowed
        assert not room.errors
        assert call(
            "switch", "turn_on", {"entity_id": "switch.boiler"}, blocking=True
        ) in switch_calls(runtime)

    run(runtime, scenario)


def test_concurrent_reconcile_and_catalog_update_do_not_deadlock(runtime):
    async def scenario():
        first = controlled_room(runtime)
        second = controlled_room(runtime, "room2")
        await first.async_load()
        await second.async_load()
        for room in (first, second):
            room.hvac_mode = "heat"
            room.target_temperature = 20

        async def yielding_service(*args, **kwargs):
            await asyncio.sleep(0)

        runtime.hass.services.async_call.side_effect = yielding_service
        await asyncio.gather(
            first.async_reconcile(),
            second.async_reconcile(),
            runtime.coordinator.async_evaluate_control(),
            runtime.coordinator.async_save_preset(
                "warm", "Warm", {"room1": 21, "room2": 21}, 0
            ),
        )
        assert first.own_demand and second.own_demand
        assert first.heating_allowed and second.heating_allowed
        assert first.catalog_revision == second.catalog_revision == 1
        assert not first._lock.locked()
        assert not second._lock.locked()
        assert not runtime.coordinator._control_lock.locked()

    run(runtime, scenario)


def test_boiler_release_and_explicit_unlink(runtime):
    async def scenario():
        coordinator = runtime.coordinator
        runtime.state("switch.boiler", "on")
        coordinator.boiler_entity = "switch.boiler"
        await coordinator.async_release_boiler()
        runtime.hass.services.async_call.assert_not_awaited()
        assert coordinator.boiler_entity is None
        coordinator.boiler_entity = "switch.boiler"
        await coordinator.async_configure_boiler(None)
        runtime.hass.services.async_call.assert_awaited_once_with(
            "switch", "turn_off", {"entity_id": "switch.boiler"}, blocking=True
        )
        assert coordinator.snapshot()["boiler"]["entity_id"] is None

    run(runtime, scenario)


def test_unknown_boiler_can_receive_recovery_command(runtime):
    async def scenario():
        coordinator = runtime.coordinator
        coordinator.boiler_entity = "switch.boiler"
        runtime.state("switch.boiler", "unknown")
        await coordinator._async_boiler_command(False)
        runtime.hass.services.async_call.assert_awaited_once_with(
            "switch", "turn_off", {"entity_id": "switch.boiler"}, blocking=True
        )
        runtime.hass.services.async_call.reset_mock()
        runtime.state("switch.boiler", "unavailable")
        await coordinator._async_boiler_command(True)
        runtime.hass.services.async_call.assert_not_awaited()
        assert coordinator.boiler_error == "unavailable"

    run(runtime, scenario)


def test_unconfirmed_boiler_commands_are_rate_limited(runtime):
    async def scenario():
        coordinator = runtime.coordinator
        coordinator.boiler_entity = "switch.boiler"
        runtime.state("switch.boiler", "unknown")
        await coordinator._async_boiler_command(False)
        await coordinator._async_boiler_command(False)
        assert runtime.hass.services.async_call.await_count == 1
        await coordinator._async_boiler_command(True)
        assert runtime.hass.services.async_call.await_count == 2
        coordinator._boiler_last_command_time -= 6
        await coordinator._async_boiler_command(True)
        assert runtime.hass.services.async_call.await_count == 3

    run(runtime, scenario)


def test_native_activity_only_on_decision_transition_and_keeps_context(runtime):
    async def scenario():
        room = controlled_room(runtime)
        room.entity_id = "climate.room1"
        await room.async_load()
        room.hvac_mode = "heat"
        room.target_temperature = 20
        runtime.coordinator.boiler_entity = "switch.boiler"
        runtime.state("switch.boiler", "off")
        context = object()
        await runtime.coordinator.async_evaluate_control(context=context)
        records = runtime.coordinator.history.async_record.await_args_list
        messages = [c for c in records if c.kwargs.get("message")]
        assert len(messages) == 2
        assert all(c.kwargs["context"] is context for c in messages)
        assert {c.kwargs["entity_id"] for c in messages} == {
            "switch.boiler",
            "climate.room1",
        }
        assert runtime.hass.services.async_call.await_args.kwargs["context"] is context
        runtime.coordinator.history.async_record.reset_mock()
        runtime.state("sensor.room1", "19.1", unit_of_measurement="°C")
        await runtime.coordinator.async_evaluate_control()
        assert not any(
            c.kwargs.get("message")
            for c in runtime.coordinator.history.async_record.await_args_list
        )

    run(runtime, scenario)
