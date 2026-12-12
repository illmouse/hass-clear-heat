"""Backend contract regressions with a deliberately small HA boundary fake."""

import asyncio
import importlib
import sys
from copy import deepcopy
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import ClassVar
from unittest.mock import AsyncMock

import pytest


@pytest.fixture
def backend(monkeypatch):
    class HAError(Exception):
        pass

    class Store:
        data: ClassVar = {}
        writes: ClassVar = []

        def __init__(self, hass, version, key):
            self.key = key

        async def async_load(self):
            return deepcopy(self.data.get(self.key))

        async def async_save(self, data):
            self.data[self.key] = deepcopy(data)
            self.writes.append(self.key)

    modules = {
        "homeassistant": {},
        "homeassistant.core": {"callback": lambda fn: fn},
        "homeassistant.exceptions": {"HomeAssistantError": HAError},
        "homeassistant.helpers": {},
        "homeassistant.helpers.storage": {"Store": Store},
        "homeassistant.helpers.event": {
            "async_track_state_change_event": lambda *a: lambda: None,
            "async_track_time_interval": lambda *a: lambda: None,
        },
    }
    for name, attrs in modules.items():
        mod = ModuleType(name)
        mod.__dict__.update(attrs)
        monkeypatch.setitem(sys.modules, name, mod)
    package = ModuleType("heating_backend_test")
    package.__path__ = [
        str(Path(__file__).parents[1] / "custom_components/clear_heat")
    ]
    monkeypatch.setitem(sys.modules, package.__name__, package)
    for name in ("manager", "catalog", "models", "const"):
        monkeypatch.delitem(sys.modules, f"{package.__name__}.{name}", raising=False)
    manager = importlib.import_module(f"{package.__name__}.manager")
    catalog = importlib.import_module(f"{package.__name__}.catalog")
    states = {}
    hass = SimpleNamespace(
        is_running=True,
        config=SimpleNamespace(units=SimpleNamespace(temperature_unit="°C")),
        states=SimpleNamespace(get=states.get),
        services=SimpleNamespace(async_call=AsyncMock()),
    )
    coordinator = catalog.HeatingCoordinator(hass)
    coordinator.manager_entry_id = "manager"

    def room(entry_id="room1"):
        entry = SimpleNamespace(
            entry_id=entry_id,
            options={},
            data={
                "name": "Room",
                "thermostats": ["climate.a", "climate.b"],
                "temperature_sensor": "sensor.room",
                "temperature_inputs": ["number.input"],
            },
        )
        controller = manager.RoomController(hass, entry, coordinator)
        coordinator.rooms[entry_id] = controller
        return controller

    def state(entity, value, **attributes):
        states[entity] = SimpleNamespace(state=value, attributes=attributes)

    return SimpleNamespace(
        room=room,
        coordinator=coordinator,
        hass=hass,
        state=state,
        Store=Store,
        HAError=HAError,
    )


def run(coro):
    return asyncio.run(coro)


def test_manual_saved_once_between_presets_and_restored(backend):
    async def scenario():
        room = backend.room()
        await room.async_load()
        await backend.coordinator.async_save_preset("night", "Night", {"room1": 18}, 0)
        await backend.coordinator.async_save_preset("away", "Away", {"room1": 15}, 1)
        await room.async_set_temperature(21)
        await room.async_set_preset("night")
        await room.async_set_preset("away")
        assert room.manual_temperature == 21
        await room.async_set_preset("none")
        assert (room.preset_id, room.target_temperature) == ("none", 21)

    run(scenario())


def test_set_temperature_matches_preset_and_combined_mode(backend):
    async def scenario():
        room = backend.room()
        await room.async_load()
        await backend.coordinator.async_save_preset("night", "Night", {"room1": 18}, 0)
        await room.async_set_temperature(21)
        await room.async_set_temperature(18, "heat")
        assert (room.preset_id, room.hvac_mode, room.manual_temperature) == (
            "night",
            "heat",
            21,
        )
        await room.async_set_temperature(20)
        assert room.preset_id == "none"

    run(scenario())


def test_off_never_sends_target_or_turns_on(backend):
    async def scenario():
        room = backend.room()
        backend.state("climate.a", "off")
        backend.state("climate.b", "off")
        await room.async_set_temperature(22)
        assert room.hvac_mode == "off"
        backend.hass.services.async_call.assert_not_called()

    run(scenario())


def test_restore_and_cached_catalog_without_manager(backend):
    async def scenario():
        room = backend.room()
        await room.async_load()
        await backend.coordinator.async_save_preset("night", "Night", {"room1": 18}, 0)
        await room.async_set_temperature(21, "heat")
        await room.async_set_preset("night")
        backend.coordinator.manager_entry_id = None
        restored = backend.room()
        await restored.async_load()
        assert (
            restored.hvac_mode,
            restored.target_temperature,
            restored.manual_temperature,
            restored.preset_id,
        ) == ("heat", 18, 21, "night")
        await restored.async_set_preset("none")
        assert restored.target_temperature == 21

    run(scenario())


def test_catalog_optimistic_lock_and_separate_stores(backend):
    async def scenario():
        first, second = backend.room(), backend.room("room2")
        await first.async_load()
        await second.async_load()
        outcomes = await asyncio.gather(
            backend.coordinator.async_save_preset("one", "One", {"room1": 20}, 0),
            backend.coordinator.async_save_preset("two", "Two", {}, 0),
            return_exceptions=True,
        )
        assert sum(isinstance(result, Exception) for result in outcomes) == 1
        assert backend.coordinator.revision == 1
        assert set(backend.Store.data) == {
            "clear_heat.catalog",
            "clear_heat.room.room1",
            "clear_heat.room.room2",
        }
        assert first.presets is not second.presets

    run(scenario())


def test_missing_temperature_never_falls_back(backend):
    async def scenario():
        room = backend.room()
        await room.async_load()
        await backend.coordinator.async_save_preset("empty", "Empty", {}, 0)
        with pytest.raises(backend.HAError, match="missing"):
            await room.async_set_preset("empty")
        assert room.preset_id == "none"
        assert "empty" not in room.preset_options()

    run(scenario())


def test_catalog_delete_restores_manual_without_reload(backend):
    async def scenario():
        room = backend.room()
        await room.async_load()
        await backend.coordinator.async_save_preset("night", "Night", {"room1": 18}, 0)
        await room.async_set_temperature(22)
        await room.async_set_preset("night")
        await backend.coordinator.async_delete_preset("night", 1)
        assert (room.preset_id, room.target_temperature) == ("none", 22)

    run(scenario())


def test_actions_aggregate_all_trvs_and_partial_failure_recovers(backend):
    async def scenario():
        room = backend.room()
        backend.state("climate.a", "heat", hvac_action="idle", temperature=20)
        backend.state("climate.b", "heat", hvac_action="heating", temperature=20)
        room.hvac_mode = "heat"
        assert room.hvac_action == "heating"
        backend.state("climate.a", "unavailable")
        await room.async_set_temperature(21)
        assert room.errors == {"climate.a": "unavailable"}
        backend.state("climate.a", "heat", temperature=21, hvac_action="idle")
        await room.async_reconcile()
        assert not room.errors
        assert room.available

    run(scenario())


def test_external_temperature_fahrenheit_and_range(backend):
    async def scenario():
        room = backend.room()
        backend.state("sensor.room", "68", unit_of_measurement="°F")
        backend.state(
            "number.input", "50", unit_of_measurement="°F", min=32, max=104, step=0.5
        )
        await room.async_reconcile()
        assert room.temperature == 20
        backend.hass.services.async_call.assert_any_await(
            "number",
            "set_value",
            {"entity_id": "number.input", "value": 68},
            blocking=True,
        )
        backend.hass.services.async_call.reset_mock()
        backend.state("sensor.room", "200", unit_of_measurement="°F")
        await room.async_reconcile()
        backend.hass.services.async_call.assert_not_called()
        assert room.errors["number.input"] == "temperature_out_of_range"

    run(scenario())


@pytest.mark.parametrize("value", [float("nan"), float("inf"), True, 4, 31])
def test_invalid_target_does_not_change_mode(backend, value):
    room = backend.room()
    with pytest.raises(ValueError):
        run(room.async_set_temperature(value, "heat"))
    assert room.hvac_mode == "off"


def test_reserved_and_duplicate_catalog_keys(backend):
    validate = backend.coordinator._validate
    with pytest.raises(backend.HAError):
        validate([{"preset_id": "none", "name": "Reserved"}])
    with pytest.raises(backend.HAError):
        validate([{"preset_id": "night", "name": "Night"}] * 2)


def test_failed_room_save_rolls_back_desired_state(backend):
    async def scenario():
        room = backend.room()
        await room.async_load()
        await room.async_set_temperature(21)
        room._store.async_save = AsyncMock(side_effect=OSError("disk full"))
        with pytest.raises(OSError):
            await room.async_set_temperature(23, "heat")
        assert (room.target_temperature, room.hvac_mode) == (21, "off")

    run(scenario())


def test_failed_cache_write_preserves_catalog_commit_and_retries(backend):
    async def scenario():
        room = backend.room()
        await room.async_load()
        original = room._store.async_save
        room._store.async_save = AsyncMock(side_effect=OSError("disk full"))
        result = await backend.coordinator.async_save_preset(
            "night", "Night", {"room1": 18}, 0
        )
        assert result["revision"] == 1
        assert room.catalog_revision == 0
        assert "catalog" in room.errors
        room._store.async_save = original
        await room.async_reconcile()
        assert room.catalog_revision == 1
        assert "night" in room.presets

    run(scenario())


def test_failed_catalog_save_never_publishes(backend):
    async def scenario():
        backend.coordinator._store.async_save = AsyncMock(
            side_effect=OSError("disk full")
        )
        with pytest.raises(OSError):
            await backend.coordinator.async_save_preset("night", "Night", {}, 0)
        assert backend.coordinator.revision == 0
        assert not backend.coordinator.presets

    run(scenario())
