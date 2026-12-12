"""Missing temperature preserves demand memory without permitting heat."""

import importlib

# ruff: noqa: F811 - imported pytest fixture
from unittest.mock import call

import pytest
from test_backend import backend  # noqa: F401 - shared HA boundary fixture
from test_control import controlled_room, run, runtime, switch_calls  # noqa: F401


@pytest.mark.parametrize("previous", [False, True])
@pytest.mark.parametrize("opportunistic", [False, True])
def test_missing_temperature_preserves_only_demand(runtime, previous, opportunistic):
    control = importlib.import_module("heating_backend_test.control")
    result = control.decide("heat", None, 20, previous, 0.4, 0.2, opportunistic)
    assert result.demand is previous
    assert result.heating is False
    assert result.reason == "temperature_unavailable"


@pytest.mark.parametrize("temperature", [None, 19.7])
@pytest.mark.parametrize("previous", [False, True])
@pytest.mark.parametrize(
    ("mode", "stopped", "reason"),
    [
        ("off", False, "user_off"),
        ("off", True, "user_off"),
        ("heat", True, "stop_threshold_reached"),
    ],
)
def test_explicit_stop_clears_demand(
    runtime, temperature, previous, mode, stopped, reason
):
    control = importlib.import_module("heating_backend_test.control")
    result = control.decide(
        mode, temperature, 20, previous, 0.4, 0.2, True, stopped=stopped
    )
    assert result.demand is False
    assert result.heating is False
    assert result.reason == reason


@pytest.mark.parametrize(
    ("previous", "recovered_temperature", "expected"),
    [(True, 19.7, True), (False, 19.7, False), (True, 19.8, False)],
)
def test_room_recovers_using_preserved_hysteresis(
    runtime, previous, recovered_temperature, expected
):
    async def scenario():
        room = controlled_room(runtime, temperature=19 if previous else 20)
        room.config.early_stop_delta = 0.2
        await room.async_reconcile()
        assert room.own_demand is previous
        for unavailable in ("unavailable", "unknown"):
            runtime.state("sensor.room1", unavailable, unit_of_measurement="°C")
            await room.async_reconcile()
            assert room.own_demand is previous
            assert not room.heating_allowed
            assert room.hvac_action == "idle"
            assert room.decision_reason == "temperature_unavailable"
            saved = runtime.Store.data["clear_heat.room.room1"]
            assert saved["own_demand"] is previous
        runtime.state(
            "sensor.room1", str(recovered_temperature), unit_of_measurement="°C"
        )
        await room.async_reconcile()
        assert room.own_demand is expected
        assert room.heating_allowed is expected

    run(runtime, scenario)


def test_missing_temperature_excludes_latched_room_from_boiler(runtime):
    async def scenario():
        room = controlled_room(runtime)
        room.config.opportunistic_heating = True
        runtime.state("switch.boiler", "on")
        await runtime.coordinator.async_configure_boiler("switch.boiler")
        assert room.own_demand and room.heating_allowed
        runtime.hass.services.async_call.reset_mock()
        runtime.state("sensor.room1", "unavailable", unit_of_measurement="°C")
        await runtime.coordinator.async_evaluate_control()
        assert room.own_demand
        assert not room.heating_allowed
        assert switch_calls(runtime) == [
            call("switch", "turn_off", {"entity_id": "switch.boiler"}, blocking=True)
        ]

    run(runtime, scenario)


def test_off_during_temperature_loss_prevents_latched_recovery(runtime):
    async def scenario():
        room = controlled_room(runtime)
        room.config.early_stop_delta = 0.2
        await room.async_reconcile()
        assert room.own_demand
        runtime.state("sensor.room1", "unavailable", unit_of_measurement="°C")
        await room.async_reconcile()
        assert room.own_demand and not room.heating_allowed
        await room.async_set_temperature(hvac_mode="off")
        assert not room.own_demand and not room.heating_allowed
        assert room.decision_reason == "user_off"
        assert not runtime.Store.data["clear_heat.room.room1"]["own_demand"]
        await room.async_set_temperature(hvac_mode="heat")
        assert not room.own_demand and not room.heating_allowed
        runtime.state("sensor.room1", "19.7", unit_of_measurement="°C")
        await room.async_reconcile()
        assert not room.own_demand and not room.heating_allowed
        assert room.decision_reason == "within_hysteresis"

    run(runtime, scenario)
