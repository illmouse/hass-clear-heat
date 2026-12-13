"""Scheduler ownership, durable restoration, and weekly conflict regressions."""

import asyncio
import sys
from copy import deepcopy
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from test_backend import backend  # noqa: F401 - shared HA boundary fixture


@pytest.fixture
def scheduled(backend, monkeypatch):  # noqa: F811 - imported pytest fixture
    backend.coordinator.history.async_record = AsyncMock()
    backend.now = datetime(2026, 12, 11, 10, tzinfo=UTC)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return backend.now.astimezone(tz)

    monkeypatch.setattr(
        sys.modules[backend.coordinator.scheduler.__module__], "datetime", Clock
    )
    backend.definitions = {
        entity: {
            day: [{"from": "00:00", "to": "12:00"}]
            for day in (
                "monday",
                "tuesday",
                "wednesday",
                "thursday",
                "friday",
                "saturday",
                "sunday",
            )
        }
        for entity in ("schedule.foo", "schedule.bar")
    }

    async def services(domain, service, data, **kwargs):
        if (domain, service) == ("schedule", "get_schedule"):
            entity = data["entity_id"]
            return {entity: backend.definitions.get(entity)}

    backend.hass.services.async_call.side_effect = services
    return backend


async def setup_room(runtime, baseline_preset="home"):
    room = runtime.room()
    await room.async_load()
    for key, temperature in (("home", 20), ("night", 18), ("away", 15)):
        await runtime.coordinator.async_save_preset(
            key, key.title(), {"room1": temperature}, runtime.coordinator.revision
        )
    await room.async_set_temperature(22)
    if baseline_preset != "none":
        await room.async_set_preset(baseline_preset)
    scheduler = runtime.coordinator.scheduler
    scheduler.bindings = {
        key: {
            "id": key,
            "schedule_entity": entity,
            "preset_id": preset,
            "enabled": True,
        }
        for key, entity, preset in (
            ("first", "schedule.foo", "night"),
            ("second", "schedule.bar", "away"),
        )
    }
    # Exercise selection directly without installing HA event subscriptions.
    scheduler._running = True
    runtime.state("schedule.foo", "off")
    runtime.state("schedule.bar", "off")
    return room, scheduler


def desired(room):
    return {
        "preset_id": room.preset_id,
        "target_temperature": room.target_temperature,
        "manual_temperature": room.manual_temperature,
    }


@pytest.mark.parametrize("baseline_preset", ["none", "home"])
def test_schedule_off_restores_exact_baseline(scheduled, baseline_preset):
    async def scenario():
        room, scheduler = await setup_room(scheduled, baseline_preset)
        baseline = desired(room)
        scheduled.state("schedule.foo", "on")
        await scheduler.async_evaluate()
        assert desired(room) == {
            "preset_id": "night",
            "target_temperature": 18,
            "manual_temperature": 22,
        }
        assert room.schedule_restore == baseline
        assert room.schedule_selection.startswith("first:night:window-v2:")
        scheduled.state("schedule.foo", "off")
        await scheduler.async_evaluate()
        assert desired(room) == baseline
        assert room.hvac_mode == "off"
        assert room.schedule_restore is None
        assert room.schedule_selection is None
        assert scheduler.status == "idle"

    asyncio.run(scenario())


def test_baseline_survives_room_restart(scheduled):
    async def scenario():
        room, scheduler = await setup_room(scheduled)
        baseline = desired(room)
        scheduled.state("schedule.foo", "on")
        await scheduler.async_evaluate()
        restored = scheduled.room()
        await restored.async_load()
        assert restored.schedule_restore == baseline
        assert restored.schedule_selection.startswith("first:night:window-v2:")
        assert restored.target_temperature == 18
        await scheduler.async_evaluate()
        assert restored.schedule_restore == baseline
        scheduled.state("schedule.foo", "off")
        await scheduler.async_evaluate()
        assert desired(restored) == baseline
        assert restored.schedule_restore is None
        assert restored.schedule_selection is None

    asyncio.run(scenario())


def test_sequential_schedules_keep_original_baseline(scheduled):
    async def scenario():
        room, scheduler = await setup_room(scheduled)
        baseline = desired(room)
        scheduled.state("schedule.foo", "on")
        await scheduler.async_evaluate()
        scheduled.state("schedule.foo", "off")
        scheduled.state("schedule.bar", "on")
        await scheduler.async_evaluate()
        assert (room.preset_id, room.target_temperature) == ("away", 15)
        assert room.schedule_selection.startswith("second:away:window-v2:")
        assert room.schedule_restore == baseline
        scheduled.state("schedule.bar", "off")
        await scheduler.async_evaluate()
        assert desired(room) == baseline

    asyncio.run(scenario())


@pytest.mark.parametrize("command", ["temperature", "preset"])
def test_manual_command_during_schedule_cancels_restoration(scheduled, command):
    async def scenario():
        room, scheduler = await setup_room(scheduled)
        scheduled.state("schedule.foo", "on")
        await scheduler.async_evaluate()
        if command == "temperature":
            await room.async_set_temperature(23)
        else:
            await room.async_set_preset("away")
        manual = desired(room)
        assert room.schedule_restore is None
        await scheduler.async_evaluate()
        assert desired(room) == manual
        scheduled.state("schedule.foo", "off")
        await scheduler.async_evaluate()
        assert desired(room) == manual
        assert room.schedule_selection is None

    asyncio.run(scenario())


@pytest.mark.parametrize("previously_active", [False, True])
def test_conflict_applies_neither_preset_and_restores_baseline(
    scheduled, previously_active
):
    async def scenario():
        room, scheduler = await setup_room(scheduled)
        baseline = desired(room)
        scheduled.state("schedule.foo", "on")
        if previously_active:
            await scheduler.async_evaluate()
        scheduled.state("schedule.bar", "on")
        await scheduler.async_evaluate()
        assert scheduler.status == "conflict"
        assert desired(room) == baseline
        assert room.schedule_restore is None
        assert room.schedule_selection is None

    asyncio.run(scenario())


@pytest.mark.parametrize("invalid_state", ["unavailable", "unknown", None])
@pytest.mark.parametrize("previously_active", [False, True])
def test_unavailable_schedule_fails_closed(scheduled, invalid_state, previously_active):
    async def scenario():
        room, scheduler = await setup_room(scheduled)
        scheduled.state("schedule.foo", "on")
        if previously_active:
            await scheduler.async_evaluate()
        before = desired(room)
        restore = deepcopy(room.schedule_restore)
        marker = room.schedule_selection
        if invalid_state is None:
            scheduler.bindings["second"]["schedule_entity"] = "schedule.missing"
        else:
            scheduled.state("schedule.bar", invalid_state)
        await scheduler.async_evaluate()
        assert scheduler.status == "unavailable"
        assert scheduler.errors == [
            "schedule.missing" if invalid_state is None else "schedule.bar"
        ]
        assert desired(room) == before
        assert room.schedule_restore == restore
        assert room.schedule_selection == marker

    asyncio.run(scenario())


@pytest.mark.parametrize("restoring", [False, True])
def test_room_save_failure_rolls_back_schedule_snapshot_and_target(
    scheduled, restoring
):
    async def scenario():
        room, scheduler = await setup_room(scheduled)
        baseline = desired(room)
        scheduled.state("schedule.foo", "on")
        if restoring:
            await scheduler.async_evaluate()
            scheduled.state("schedule.foo", "off")
        before = deepcopy(room._persisted)
        stored = deepcopy(scheduled.Store.data[room._store.key])
        original_save = room._store.async_save
        room._store.async_save = AsyncMock(side_effect=OSError("disk full"))
        scheduled.hass.services.async_call.reset_mock()
        await scheduler.async_evaluate()
        assert scheduler.errors == ["room1: storage_or_connection_failed"]
        assert room._persisted == before
        assert desired(room) == {key: before[key] for key in desired(room)}
        assert room.schedule_restore == before["schedule_restore"]
        assert room.schedule_selection == before["schedule_selection"]
        assert scheduled.Store.data[room._store.key] == stored
        assert all(
            call.args[:2] == ("schedule", "get_schedule")
            for call in scheduled.hass.services.async_call.await_args_list
        )
        room._store.async_save = original_save
        await scheduler.async_evaluate()
        assert not scheduler.errors
        if restoring:
            assert desired(room) == baseline
            assert room.schedule_restore is None
        else:
            assert room.target_temperature == 18
            assert room.schedule_restore == baseline

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "second_start, expected",
    [
        ("12:00", []),
        (
            "11:30",
            [
                {
                    "first": "first",
                    "second": "second",
                    "day": "monday",
                    "from": 41400,
                    "to": 43200,
                }
            ],
        ),
    ],
)
def test_weekly_diagnostics_distinguish_touching_from_overlap(
    scheduled, second_start, expected
):
    async def scenario():
        _, scheduler = await setup_room(scheduled)
        definitions = {
            "schedule.foo": {"monday": [{"from": "08:00", "to": "12:00"}]},
            "schedule.bar": {"monday": [{"from": second_start, "to": "18:00"}]},
        }

        async def get_schedule(domain, service, data, **kwargs):
            assert (domain, service) == ("schedule", "get_schedule")
            assert kwargs == {"blocking": True, "return_response": True}
            entity = data["entity_id"]
            return {entity: definitions[entity]}

        scheduled.hass.services.async_call.side_effect = get_schedule
        diagnostics = await scheduler.async_diagnostics()
        assert diagnostics["conflicts"] == expected
        assert diagnostics["unavailable_definitions"] == []
        assert scheduled.hass.services.async_call.await_count == 2

    asyncio.run(scenario())


def test_new_schedule_interval_after_restart_captures_manual_baseline(scheduled):
    async def scenario():
        room, scheduler = await setup_room(scheduled)
        scheduled.state("schedule.foo", "on", next_event="2026-12-11T12:00:00+00:00")
        await scheduler.async_evaluate()
        await room.async_set_temperature(23)
        manual = desired(room)
        assert room.schedule_restore is None
        old_selection = room.schedule_selection

        # HA was stopped across the off boundary and the next interval's start.
        restored = scheduled.room()
        await restored.async_load()
        scheduled.now = datetime(2026, 12, 12, 10, tzinfo=UTC)
        scheduled.state("schedule.foo", "on", next_event="2026-12-12T12:00:00+00:00")
        scheduler._decision = None
        scheduler._completed_rooms.clear()
        await scheduler.async_evaluate()
        assert restored.target_temperature == 18
        assert restored.schedule_restore == manual
        assert restored.schedule_selection != old_selection
        scheduled.state("schedule.foo", "off")
        await scheduler.async_evaluate()
        assert desired(restored) == manual

    asyncio.run(scenario())


def test_linking_active_schedule_preserves_existing_preset(scheduled):
    async def scenario():
        room, scheduler = await setup_room(scheduled, "none")
        # An external automation selected night before integration handover.
        await room.async_set_preset("night")
        before_handover = desired(room)
        scheduled.state("schedule.foo", "on")
        await scheduler.async_evaluate()
        assert room.schedule_restore == before_handover
        scheduled.state("schedule.foo", "off")
        await scheduler.async_evaluate()
        assert desired(room) == before_handover
        records = scheduled.coordinator.history.async_record.await_args_list
        assert any(call.args[0] == "schedule_restore" for call in records)
        # A fresh interval must capture the user's corrected manual baseline.
        await room.async_set_preset("none")
        manual = desired(room)
        scheduled.state("schedule.foo", "on")
        await scheduler.async_evaluate()
        scheduled.state("schedule.foo", "off")
        await scheduler.async_evaluate()
        assert desired(room) == manual
        assert room.preset_id == "none"

    asyncio.run(scenario())


@pytest.mark.parametrize("blip", ["unknown", "unavailable"])
@pytest.mark.parametrize("restart", [False, True])
def test_manual_survives_midnight_attributes_and_blip(scheduled, blip, restart):
    async def scenario():
        room, scheduler = await setup_room(scheduled)
        scheduled.definitions["schedule.foo"] = {
            "friday": [{"from": "22:00", "to": "24:00"}],
            "saturday": [{"from": "00:00", "to": "12:00"}],
        }
        scheduled.now = datetime(2026, 12, 11, 23, tzinfo=UTC)
        scheduled.state("schedule.foo", "on", next_event="midnight")
        await scheduler.async_evaluate()
        marker = room.schedule_selection
        await room.async_set_temperature(23)
        scheduled.now = datetime(2026, 12, 12, 1, tzinfo=UTC)
        scheduled.state("schedule.foo", blip)
        await scheduler.async_evaluate()
        if restart:
            room = scheduled.room()
            await room.async_load()
            scheduler._decision = None
            scheduler._completed_rooms.clear()
            scheduler._intervals.clear()
        scheduled.state("schedule.foo", "on", next_event="noon", unrelated=42)
        await scheduler.async_evaluate()
        assert room.target_temperature == 23
        assert room.schedule_selection == marker
        scheduled.state("schedule.foo", "off")
        await scheduler.async_evaluate()
        scheduled.now = datetime(2026, 12, 18, 23, tzinfo=UTC)
        scheduled.state("schedule.foo", "on")
        await scheduler.async_evaluate()
        assert room.target_temperature == 18

    asyncio.run(scenario())


def test_off_on_batched_reapplies_once_despite_partial_failure(scheduled):
    async def scenario():
        room, scheduler = await setup_room(scheduled)
        second = scheduled.room("room2")
        await second.async_load()
        second.presets["night"]["temperatures"]["room2"] = 18
        scheduled.state("schedule.foo", "on")
        await scheduler.async_evaluate()
        await room.async_set_temperature(23)
        scheduler.request_evaluation = lambda: None
        for value in ("off", "unknown", "on"):
            scheduled.state("schedule.foo", value)
            scheduler._state_changed(
                SimpleNamespace(
                    data={
                        "entity_id": "schedule.foo",
                        "new_state": scheduled.hass.states.get("schedule.foo"),
                    }
                )
            )
        save = second._store.async_save
        second._store.async_save = AsyncMock(side_effect=OSError("full"))
        await scheduler.async_evaluate()
        assert room.target_temperature == 18
        assert scheduler.errors
        await room.async_set_temperature(24)
        second._store.async_save = save
        await scheduler.async_evaluate()
        assert not scheduler.errors
        assert room.target_temperature == 24
        assert second.target_temperature == 18

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "legacy", ["first:night", "first:night:2026-12-11T12:00:00+00:00"]
)
def test_legacy_marker_migrates_without_applying_preset(scheduled, legacy):
    async def scenario():
        room, scheduler = await setup_room(scheduled)
        room.schedule_selection = legacy
        await room.async_set_temperature(23)
        scheduled.state("schedule.foo", "on")
        await scheduler.async_evaluate()
        assert room.target_temperature == 23
        assert "window-v2:" in room.schedule_selection
        assert room._persisted["schedule_selection"] == room.schedule_selection

    asyncio.run(scenario())


def test_definition_read_failure_keeps_manual_and_sends_no_device_commands(scheduled):
    async def scenario():
        room, scheduler = await setup_room(scheduled)
        scheduled.state("schedule.foo", "on")
        await scheduler.async_evaluate()
        await room.async_set_temperature(23)
        marker = room.schedule_selection
        scheduled.definitions["schedule.foo"] = None
        scheduled.hass.services.async_call.reset_mock()
        await scheduler.async_evaluate()
        assert scheduler.status == "unavailable"
        assert room.target_temperature == 23
        assert room.schedule_selection == marker
        assert all(
            call.args[:2] == ("schedule", "get_schedule")
            for call in scheduled.hass.services.async_call.await_args_list
        )

    asyncio.run(scenario())


def test_touching_week_boundary_is_one_window(scheduled):
    async def scenario():
        room, scheduler = await setup_room(scheduled)
        scheduled.definitions["schedule.foo"] = {
            "sunday": [{"from": "22:00", "to": "24:00"}],
            "monday": [{"from": "00:00", "to": "12:00"}],
        }
        scheduled.now = datetime(2026, 12, 13, 23, tzinfo=UTC)
        scheduled.state("schedule.foo", "on")
        await scheduler.async_evaluate()
        marker = room.schedule_selection
        await room.async_set_temperature(23)
        scheduled.now = datetime(2026, 12, 14, 1, tzinfo=UTC)
        scheduler._decision = None
        scheduler._completed_rooms.clear()
        await scheduler.async_evaluate()
        assert room.target_temperature == 23
        assert room.schedule_selection == marker

    asyncio.run(scenario())


def test_definition_change_during_read_does_not_apply_stale_choice(scheduled):
    async def scenario():
        room, scheduler = await setup_room(scheduled)
        before = desired(room)
        scheduled.state("schedule.foo", "on")
        scheduler.request_evaluation = lambda: None
        original = scheduled.hass.services.async_call.side_effect

        async def changed(*args, **kwargs):
            result = await original(*args, **kwargs)
            scheduler._generation += 1
            return result

        scheduled.hass.services.async_call.side_effect = changed
        await scheduler.async_evaluate()
        assert desired(room) == before
        assert room.schedule_selection is None

    asyncio.run(scenario())
