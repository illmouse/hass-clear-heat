"""Trend estimation, residual learning, and adaptive control regressions."""

import importlib
from datetime import UTC

import pytest
from test_backend import backend  # noqa: F401
from test_control import controlled_room, run, runtime  # noqa: F401


@pytest.fixture
def estimator(backend):  # noqa: F811
    module = importlib.import_module(
        backend.room().__class__.__module__.rsplit(".", 1)[0] + ".thermal"
    )
    return module.ThermalEstimator()


def test_irregular_quantized_trend_is_robust_to_spike(estimator):
    for seconds, value in [
        (0, 19),
        (100, 19),
        (260, 19.1),
        (400, 23),
        (610, 19.2),
        (830, 19.3),
        (1100, 19.4),
    ]:
        estimator.observe(seconds, value, "sensor.room")
    assert estimator.trend == pytest.approx(1.3, abs=0.25)
    assert estimator.expected_rise is None


def complete_cycle(estimator, origin):
    estimator.observe(origin, 19, "sensor.room")
    estimator.transition(True, origin, 19)
    for offset, value in [(180, 19.1), (360, 19.2), (540, 19.3)]:
        estimator.observe(origin + offset, value, "sensor.room")
    estimator.transition(False, origin + 540, 19.3)
    for offset, value in [(720, 19.4), (900, 19.5), (1080, 19.5), (1260, 19.4)]:
        estimator.observe(origin + offset, value, "sensor.room")


def test_learns_only_completed_cycles_and_restores_no_live_prediction(estimator):
    complete_cycle(estimator, 0)
    assert len(estimator.inertia_minutes) == 1
    assert estimator.expected_rise is None
    estimator.reset()
    complete_cycle(estimator, 2000)
    assert len(estimator.inertia_minutes) == 2
    assert estimator.expected_rise is not None
    saved = estimator.as_dict()
    estimator.load(saved, "sensor.room")
    assert len(estimator.inertia_minutes) == 2
    assert not estimator.samples
    assert estimator.expected_rise is None
    assert estimator.coast is None
    estimator.observe(4000, 20, "sensor.other")
    assert not estimator.inertia_minutes


def test_unavailable_gap_and_retry_clear_or_preserve_samples(estimator):
    estimator.load(
        {"source": "sensor.room", "inertia_minutes": [10, 12]}, "sensor.room"
    )
    for offset, value in [(0, 19), (180, 19.1), (360, 19.2), (540, 19.3)]:
        estimator.observe(offset, value, "sensor.room")
    assert estimator.expected_rise is not None
    estimator.observe(600, 19.3, "sensor.room", fresh=False)
    assert len(estimator.samples) == 4
    estimator.observe(4200, 19.3, "sensor.room", fresh=False)
    assert not estimator.samples and estimator.expected_rise is None
    estimator.observe(4300, 20, "sensor.room")
    estimator.observe(4400, None, "sensor.room")
    assert not estimator.samples and len(estimator.inertia_minutes) == 2


def test_adaptive_stop_latches_own_and_opportunistic_until_cooldown(runtime):  # noqa: F811
    async def scenario():
        room = controlled_room(runtime, temperature=19.8)
        room.config.estimate_expected_heating = True
        room.config.adaptive_early_stop = True
        room.config.opportunistic_heating = True
        room.config.early_stop_delta = 0.2
        room.own_demand = True
        runtime.coordinator.boiler_entity = "switch.boiler"
        runtime.state("switch.boiler", "on")
        await room.async_reconcile()
        assert room.adaptive_stop_latched
        assert not room.own_demand and not room.heating_allowed
        room.config.early_stop_delta = 0
        runtime.state("sensor.room1", "19.7", unit_of_measurement="°C")
        for _ in range(3):
            await room.async_reconcile()
            assert not room.own_demand and not room.heating_allowed
        saved = runtime.Store.data["clear_heat.room.room1"]
        assert saved["adaptive_stop_latched"]
        assert "thermal_prediction" in saved
        runtime.state("sensor.room1", "19.6", unit_of_measurement="°C")
        await room.async_reconcile()
        assert room.own_demand and room.heating_allowed
        assert not room.adaptive_stop_latched

    run(runtime, scenario)


def test_observation_does_not_change_control_and_prediction_is_persisted(runtime):  # noqa: F811
    async def scenario():
        room = controlled_room(runtime, temperature=19.7)
        room.config.estimate_expected_heating = True
        room.own_demand = True
        room.thermal.load(
            {"source": "sensor.room1", "inertia_minutes": [10, 10]}, "sensor.room1"
        )
        room.thermal.transition(True, 0, 19.4)
        for offset, value in [(0, 19.4), (180, 19.5), (360, 19.6), (540, 19.7)]:
            room.thermal.observe(offset, value, "sensor.room1")
        # Preserve the synthetic clock used for sparse samples.
        room.update_thermal = lambda: None
        await room.async_reconcile()
        assert room.heating_allowed and room.own_demand
        assert room.effective_early_stop_delta == 0
        saved = runtime.Store.data["clear_heat.room.room1"]
        assert saved["thermal_prediction"]["expected_heating_rise"] == pytest.approx(
            1 / 3
        )
        assert room.snapshot()["temperature_trend"] == pytest.approx(2)
        restored = controlled_room(runtime)
        await restored.async_load()
        assert restored.thermal.expected_rise is None
        assert len(restored.thermal.inertia_minutes) == 2

    run(runtime, scenario)


def test_adaptive_delta_bound_and_fixed_fallback(runtime):  # noqa: F811
    room = controlled_room(runtime)
    room.config.adaptive_early_stop = True
    room.config.early_stop_delta = 0.2
    room.update_thermal(now=0)
    assert room.effective_early_stop_delta == 0.2
    room.thermal.load(
        {"source": "sensor.room1", "inertia_minutes": [30, 30]}, "sensor.room1"
    )
    for offset, value in [(0, 18), (180, 18.3), (360, 18.6), (540, 18.9)]:
        room.thermal.observe(offset, value, "sensor.room1")
    room.update_thermal(now=540)
    assert 0 < room.effective_early_stop_delta < room.config.heating_hysteresis


def test_learned_prediction_replaces_fixed_stop_at_normal_entry_point(
    runtime,  # noqa: F811
    monkeypatch,
):
    async def scenario():
        room = controlled_room(runtime, temperature=19.5)
        room.config.estimate_expected_heating = True
        room.config.adaptive_early_stop = True
        room.config.early_stop_delta = 0.05
        room.own_demand = True
        manager = importlib.import_module(room.__class__.__module__)
        monkeypatch.setattr(manager, "monotonic", lambda: 540)
        room.thermal.load(
            {"source": "sensor.room1", "inertia_minutes": [10, 10]}, "sensor.room1"
        )
        for offset, value in [(0, 19.4), (180, 19.5), (360, 19.6)]:
            room.thermal.observe(offset, value, "sensor.room1")
        runtime.state("sensor.room1", "19.7", unit_of_measurement="°C")
        await room.async_reconcile()
        assert room.effective_early_stop_delta == pytest.approx(1 / 3)
        assert room.adaptive_stop_latched
        assert not room.heating_allowed
        restored = controlled_room(runtime, temperature=19.7)
        restored.config.estimate_expected_heating = True
        restored.config.adaptive_early_stop = True
        restored.config.opportunistic_heating = True
        await restored.async_load()
        await restored.async_reconcile()
        assert restored.adaptive_stop_latched
        assert not restored.heating_allowed
        assert restored.thermal.expected_rise is None

    run(runtime, scenario)


def test_room_config_flags_default_false_and_roundtrip(backend):  # noqa: F811
    config = backend.room().config
    assert not config.estimate_expected_heating and not config.adaptive_early_stop
    config.estimate_expected_heating = config.adaptive_early_stop = True
    restored = config.from_dict(config.as_dict())
    assert restored.estimate_expected_heating and restored.adaptive_early_stop


def test_prediction_persistence_retries_after_failed_save(runtime):  # noqa: F811
    from unittest.mock import AsyncMock

    async def scenario():
        room = controlled_room(runtime)
        room.config.estimate_expected_heating = True
        await room.async_load()
        room.hvac_mode = "heat"
        room.target_temperature = 20
        save = room._store.async_save
        room._store.async_save = AsyncMock(side_effect=OSError("disk full"))
        with pytest.raises(OSError):
            await room.async_reconcile()
        assert room.thermal.expected_rise is None
        room._store.async_save = save
        room.hvac_mode = "heat"
        room.target_temperature = 20
        await room.async_reconcile()
        assert runtime.Store.data["clear_heat.room.room1"]["own_demand"]

    run(runtime, scenario)


@pytest.mark.parametrize("heating_times", [(0, 1080, 2160, 3240), (0, 1080, 1740)])
def test_actual_sparse_cycles_learn_without_phase_mixing(estimator, heating_times):
    for origin in (0, 11000):
        # Prior cooling must not bias the new heating phase.
        for offset, value in [(-3240, 20.3), (-2160, 20), (-1080, 19.7)]:
            estimator.observe(origin + offset, value, "sensor.room")
        estimator.observe(origin, 19.4, "sensor.room")
        estimator.transition(True, origin, 19.4)
        assert len(estimator.samples) == 1
        assert estimator.trend is None
        for index, offset in enumerate(heating_times[1:], 1):
            estimator.observe(origin + offset, 19.4 + index * 0.3, "sensor.room")
        slope = estimator.trend
        assert slope is not None and slope > 0
        stop = origin + heating_times[-1]
        temperature = 19.4 + (len(heating_times) - 1) * 0.3
        estimator.transition(False, stop, temperature)
        assert estimator.coast["slope"] == slope
        assert estimator.trend is None
        estimator.observe(stop + 960, temperature + 0.3, "sensor.room")
        estimator.observe(stop + 2040, temperature, "sensor.room")
        assert estimator.coast is None
        assert len(estimator.inertia_minutes) == (1 if origin == 0 else 2)
        assert 0 < estimator.inertia_minutes[-1] <= 30
    # Two learned cycles yield a prediction on the next heating trend.
    estimator.observe(22000, 19.4, "sensor.room")
    estimator.transition(True, 22000, 19.4)
    estimator.observe(23080, 19.7, "sensor.room")
    estimator.observe(24160, 20, "sensor.room")
    assert estimator.expected_rise == pytest.approx(0.3, abs=0.1)


def test_equal_peak_reports_do_not_delay_coast_completion(estimator):
    for offset, value in [(0, 19.4), (1080, 19.7), (2160, 20)]:
        estimator.observe(offset, value, "sensor.room")
        if offset == 0:
            estimator.transition(True, offset, value)
    estimator.transition(False, 2160, 20)
    estimator.observe(3120, 20.3, "sensor.room")
    estimator.observe(3300, 20.3, "sensor.room")
    assert estimator.coast["peak_at"] == 3120
    estimator.observe(3360, 20, "sensor.room")
    assert len(estimator.inertia_minutes) == 1


def test_report_timestamps_exclude_attributes_and_retries(runtime):  # noqa: F811
    from datetime import datetime, timedelta

    room = controlled_room(runtime)
    room.config.estimate_expected_heating = True
    state = runtime.hass.states.get("sensor.room1")
    clock = datetime(2026, 12, 11, tzinfo=UTC)
    state.last_changed = state.last_updated = state.last_reported = clock
    room.update_thermal(now=0)
    # A new State object with changed attributes is not a sensor sample.
    runtime.state("sensor.room1", "19", unit_of_measurement="°C", battery=99)
    state = runtime.hass.states.get("sensor.room1")
    state.last_changed = clock
    state.last_updated = state.last_reported = clock + timedelta(minutes=18)
    room.update_thermal(now=1080)
    assert len(room.thermal.samples) == 1
    state.last_reported = clock + timedelta(minutes=36)
    room.update_thermal(now=2160)
    assert len(room.thermal.samples) == 2
    room.update_thermal(now=2200)
    assert len(room.thermal.samples) == 2
    state.state = "19.3"
    state.last_changed = state.last_updated = state.last_reported = clock + timedelta(
        minutes=54
    )
    room.update_thermal(now=3240)
    assert len(room.thermal.samples) == 3
    assert room.thermal.trend > 0


def test_sparse_gap_tolerance_and_window(estimator):
    for offset, value in [(0, 19.4), (1080, 19.7), (4320, 20)]:
        estimator.observe(offset, value, "sensor.room")
    assert len(estimator.samples) == 3
    assert estimator.trend > 0
    estimator.observe(5500, 20.3, "sensor.room")
    assert estimator.samples[0][0] == 1080
    estimator.observe(9200, 20.3, "sensor.room", fresh=False)
    assert not estimator.samples


def test_actual_short_cycles_learn_through_reconcile(runtime, monkeypatch):  # noqa: F811
    async def scenario():
        room = controlled_room(runtime, temperature=19.4)
        room.config.estimate_expected_heating = True
        manager = importlib.import_module(room.__class__.__module__)
        catalog = importlib.import_module(runtime.coordinator.__class__.__module__)
        clock = [0]
        monkeypatch.setattr(manager, "monotonic", lambda: clock[0])
        monkeypatch.setattr(catalog, "monotonic", lambda: clock[0])
        for origin in (0, 6000):
            for offset, value in [
                (0, 19.4),
                (1080, 19.7),
                (1740, 20),
                (2700, 20.3),
                (3780, 20),
            ]:
                clock[0] = origin + offset
                runtime.state("sensor.room1", str(value), unit_of_measurement="°C")
                await room.async_reconcile()
            assert len(room.thermal.inertia_minutes) == (1 if origin == 0 else 2)
        saved = runtime.Store.data["clear_heat.room.room1"]
        assert len(saved["thermal"]["inertia_minutes"]) == 2
        for offset, value in [(12000, 19.4), (13080, 19.7), (13740, 20)]:
            clock[0] = offset
            runtime.state("sensor.room1", str(value), unit_of_measurement="°C")
            await room.async_reconcile()
            if offset == 13080:
                # Two heating points provide a preliminary estimate.
                assert room.thermal.expected_rise is not None
        assert room.effective_early_stop_delta == 0
        assert not room.adaptive_stop_latched

    run(runtime, scenario)


@pytest.mark.parametrize("controlled", [True, False])
@pytest.mark.parametrize("invalid", [None, "off", "unavailable", "command_error"])
def test_coast_completion_requires_valid_room_before_observation(
    runtime,  # noqa: F811
    monkeypatch,
    controlled,
    invalid,
):
    if not controlled and invalid == "command_error":
        pytest.skip("Observation-only rooms do not depend on control commands")

    async def scenario():
        room = controlled_room(runtime, temperature=19.9)
        room.config.heating_control_enabled = controlled
        room.config.estimate_expected_heating = True
        room.thermal.load(
            {"source": "sensor.room1", "inertia_minutes": [10]}, "sensor.room1"
        )
        room.thermal.observe(0, 19, "sensor.room1")
        room.thermal.transition(True, 0, 19)
        for seconds, value in [(180, 19.3), (360, 19.6), (540, 19.9)]:
            room.thermal.observe(seconds, value, "sensor.room1")
        room.thermal.transition(False, 540, 19.9)
        room.thermal.observe(720, 20.1, "sensor.room1")
        assert room.thermal.coast is not None
        if invalid == "off":
            room.hvac_mode = "off"
        elif invalid == "unavailable":
            entity = "number.room1_opening" if controlled else "climate.room1"
            runtime.state(entity, "unavailable")
        elif invalid == "command_error":
            room.errors = {"climate.room1": "command failed"}
        manager = importlib.import_module(room.__class__.__module__)
        monkeypatch.setattr(manager, "monotonic", lambda: 1080)
        await room.async_reconcile()
        expected = 1 if invalid else 2
        assert len(room.thermal.inertia_minutes) == expected
        saved = runtime.Store.data["clear_heat.room.room1"]
        assert len(saved["thermal"]["inertia_minutes"]) == expected
        assert room.thermal.inertia_minutes[0] == 10
        if invalid:
            assert room.thermal.coast is None
            assert room.thermal.expected_rise is None

    run(runtime, scenario)


@pytest.mark.parametrize("minutes", [1, 5, 15, 30])
def test_configured_interval_controls_two_point_trend(estimator, minutes):
    estimator.min_interval_seconds = minutes * 60
    estimator.observe(0, 19, "sensor.room")
    estimator.observe(minutes * 60 - 1, 19.1, "sensor.room")
    assert estimator.trend is None
    estimator.observe(minutes * 60 + 30, 19.2, "sensor.room")
    assert estimator.trend is not None


def test_counter_persistence_and_source_reset(estimator):
    estimator.observe(0, 19, "sensor.room")
    estimator.observe(60, 19, "sensor.room", fresh=False)
    estimator.observe(10, 19.1, "sensor.room")
    assert estimator.measurements == 1
    estimator.observe(300, 19.2, "sensor.room")
    assert estimator.measurements == 2
    timestamp = estimator.last_measurement_at
    assert timestamp.endswith("+00:00")
    estimator.record_result("accepted", "completed")
    estimator.load(estimator.as_dict(), "sensor.room")
    assert estimator.measurements == 2
    assert estimator.last_measurement_at == timestamp
    assert estimator.last_cycle_result == "accepted"
    assert not estimator.samples
    estimator.observe(600, 20, "sensor.other")
    assert estimator.measurements == 1
    assert not estimator.inertia_minutes


def test_learning_phase_and_interruption_reason(estimator):
    estimator.observe(0, 19, "sensor.room")
    estimator.transition(True, 0, 19)
    assert estimator.diagnostics(19)["thermal_learning_status"] == "collecting_heating"
    estimator.observe(300, 19.2, "sensor.room")
    estimator.transition(False, 300, 19.2)
    assert estimator.diagnostics(19.2)["thermal_learning_status"] == "waiting_for_peak"
    estimator.observe(600, 19.3, "sensor.room")
    assert (
        estimator.diagnostics(19.3)["thermal_learning_status"] == "waiting_for_cooldown"
    )
    estimator.transition(True, 600, 19.3)
    assert estimator.last_cycle_reason == "restarted_heating"
    estimator.reset("collection_disabled")
    assert estimator.last_cycle_result == "interrupted"
    assert estimator.last_cycle_reason == "collection_disabled"
    estimator.reset("control_unavailable")
    assert estimator.last_cycle_reason == "collection_disabled"
