"""Preset number platform lifecycle with small HA boundary fakes."""

import asyncio
import importlib
import sys
from copy import deepcopy
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock

import pytest


@pytest.fixture
def numbers(monkeypatch):
    class HAError(Exception):
        pass

    class NumberEntity:
        async def async_added_to_hass(self):
            self.platform = SimpleNamespace(domain="number")

        async def async_will_remove_from_hass(self):
            pass

        async def async_remove(self):
            self.removed = True
            await self.async_will_remove_from_hass()

        def async_write_ha_state(self):
            self.writes = getattr(self, "writes", 0) + 1

    entries = {}
    removed = []

    def remove(entity_id):
        removed.append(entity_id)
        del entries[entity_id]

    def update(entity_id, **kwargs):
        entries[entity_id].__dict__.update(kwargs)

    registry = SimpleNamespace(
        async_remove=remove, async_update_entity=update, entries=entries
    )

    async def translations(*args):
        return {}

    modules = {
        "homeassistant": {},
        "homeassistant.components": {},
        "homeassistant.components.number": {
            "NumberEntity": NumberEntity,
            "NumberDeviceClass": SimpleNamespace(TEMPERATURE="temperature"),
            "NumberMode": SimpleNamespace(BOX="box"),
        },
        "homeassistant.const": {
            "EntityCategory": SimpleNamespace(CONFIG="config"),
            "UnitOfTemperature": SimpleNamespace(CELSIUS="C"),
        },
        "homeassistant.exceptions": {"HomeAssistantError": HAError},
        "homeassistant.helpers": {},
        "homeassistant.helpers.translation": {"async_get_translations": translations},
        "homeassistant.helpers.entity_registry": {
            "async_get": lambda hass: registry,
            "async_entries_for_config_entry": lambda registry, entry_id: [
                entry for entry in entries.values() if entry.config_entry_id == entry_id
            ],
        },
        "homeassistant.helpers.device_registry": {"DeviceInfo": dict},
    }
    for name, attrs in modules.items():
        module = ModuleType(name)
        module.__dict__.update(attrs)
        monkeypatch.setitem(sys.modules, name, module)
    package = ModuleType("heating_numbers_test")
    package.__path__ = [
        str(Path(__file__).parents[1] / "custom_components/clear_heat")
    ]
    monkeypatch.setitem(sys.modules, package.__name__, package)
    for name in ("number", "const"):
        monkeypatch.delitem(sys.modules, f"{package.__name__}.{name}", raising=False)
    module = importlib.import_module(f"{package.__name__}.number")
    listeners = []

    def listen(listener):
        listeners.append(listener)
        return lambda: listeners.remove(listener)

    coordinator = SimpleNamespace(
        manager_entry_id="manager",
        presets={
            "night": {"name": "Night time", "temperatures": {"room1": 18, "room2": 19}},
            "away": {"name": "Away", "temperatures": {}},
        },
        async_add_listener=listen,
        async_set_room_preset_temperature=AsyncMock(),
    )
    room = SimpleNamespace(
        entry_id="room1",
        coordinator=coordinator,
        presets=deepcopy(coordinator.presets),
    )
    unload = []
    entry = SimpleNamespace(
        entry_id=room.entry_id, runtime_data=room, async_on_unload=unload.append
    )
    added = []
    hass = SimpleNamespace(
        async_create_task=asyncio.create_task, config=SimpleNamespace(language="en")
    )

    def registered(key, **overrides):
        values = {
            "entity_id": f"number.{key}",
            "unique_id": f"clear_heat_room1_preset_{key}",
            "domain": "number",
            "platform": "clear_heat",
            "config_entry_id": "room1",
            "original_name": key,
            "name": None,
            "disabled_by": None,
        }
        values.update(overrides)
        item = SimpleNamespace(**values)
        entries[item.entity_id] = item
        return item

    async def setup():
        await module.async_setup_entry(hass, entry, added.extend)
        return added[0].preset_platform

    async def settle():
        for _ in range(10):
            await asyncio.sleep(0)

    return SimpleNamespace(
        module=module,
        coordinator=coordinator,
        room=room,
        added=added,
        setup=setup,
        listeners=listeners,
        unload=unload,
        registry=registry,
        registered=registered,
        removed=removed,
        settle=settle,
        HAError=HAError,
    )


def test_native_metadata_missing_legacy_mapping_and_atomic_edit(numbers):
    async def scenario():
        await numbers.setup()
        night, away = numbers.added
        assert night.name == "Preset temperature Night time"
        assert night.native_value == 18
        assert away.native_value is None
        assert night.available and away.available
        assert night._attr_entity_category == "config"
        assert night._attr_device_class == "temperature"
        assert night._attr_native_unit_of_measurement == "C"
        assert (night._attr_native_min_value, night._attr_native_max_value) == (5, 30)
        assert night._attr_native_step == 0.5
        assert night._attr_mode == "box"
        assert night._attr_device_info == {
            "identifiers": {("clear_heat", "room1")}
        }
        await away.async_set_native_value(20.5)
        numbers.coordinator.async_set_room_preset_temperature.assert_awaited_once_with(
            "away", "room1", 20.5
        )
        assert (
            away.native_value is None
        )  # The entity never optimistically edits caches.

    asyncio.run(scenario())


def test_cached_startup_without_manager_and_manager_return(numbers):
    async def scenario():
        numbers.coordinator.manager_entry_id = None
        numbers.coordinator.presets = {}
        platform = await numbers.setup()
        night = numbers.added[0]
        assert (
            night.name == "Preset temperature Night time" and night.native_value == 18
        )
        assert not night.available
        before = deepcopy(numbers.room.presets)
        with pytest.raises(numbers.HAError, match="manager_unavailable"):
            await night.async_set_native_value(21)
        numbers.coordinator.async_set_room_preset_temperature.assert_not_called()
        assert numbers.room.presets == before
        await night.async_added_to_hass()
        numbers.coordinator.manager_entry_id = "manager"
        numbers.coordinator.presets = deepcopy(before)
        platform.changed()
        await numbers.settle()
        assert night.available
        numbers.unload[0]()

    asyncio.run(scenario())


def test_rename_updates_live_and_disabled_registry_without_identity_change(numbers):
    async def scenario():
        registered = numbers.registered("night", name="User name")
        disabled = numbers.registered("away", disabled_by="user")
        platform = await numbers.setup()
        night = numbers.added[0]
        await night.async_added_to_hass()
        identity = night._attr_unique_id
        numbers.coordinator.presets["night"]["name"] = "Evening"
        numbers.coordinator.presets["night"]["temperatures"]["room1"] = 22
        numbers.coordinator.presets["away"]["name"] = "Holiday"
        for listener in numbers.listeners:
            listener()
            listener()
        await numbers.settle()
        assert night.name == registered.original_name == "Preset temperature Evening"
        assert disabled.original_name == "Preset temperature Holiday"
        assert registered.name == "User name"
        assert night.native_value == 22 and night.writes > 0
        assert night._attr_unique_id == identity
        assert len(numbers.added) == 2
        platform.stop()
        assert not numbers.listeners

    asyncio.run(scenario())


def test_prune_previous_disabled_entries_safely_scoped(numbers):
    async def scenario():
        numbers.registered("deleted", disabled_by="user")
        numbers.registered("other_room", config_entry_id="room2")
        numbers.registered("other_platform", platform="other")
        numbers.registered("sensor", domain="sensor")
        numbers.registered("other_number", unique_id="clear_heat_room1_other")
        await numbers.setup()
        assert numbers.removed == ["number.deleted"]

    asyncio.run(scenario())


def test_delete_while_add_is_pending_and_recreate(numbers):
    async def scenario():
        platform = await numbers.setup()
        night = numbers.added[0]
        del numbers.coordinator.presets["night"]
        platform.changed()
        await numbers.settle()
        # HA completes the previously scheduled add after the delete notification.
        numbers.registered("night")
        await night.async_added_to_hass()
        await numbers.settle()
        assert night.removed
        assert "night" not in platform.entities
        assert "number.night" in numbers.removed
        numbers.coordinator.presets["night"] = {"name": "New night", "temperatures": {}}
        platform.changed()
        platform.changed()
        await numbers.settle()
        assert len(numbers.added) == 3
        assert numbers.added[-1].name == "Preset temperature New night"
        platform.stop()

    asyncio.run(scenario())


def test_notification_during_remove_uses_latest_catalog_and_unload_stops_tasks(numbers):
    async def scenario():
        platform = await numbers.setup()
        night = numbers.added[0]
        await night.async_added_to_hass()
        await numbers.settle()
        entered, release = asyncio.Event(), asyncio.Event()
        original_remove = night.async_remove

        async def remove():
            entered.set()
            await release.wait()
            numbers.coordinator.presets["night"] = {
                "name": "Restored",
                "temperatures": {},
            }
            platform.changed()
            await original_remove()

        night.async_remove = remove
        del numbers.coordinator.presets["night"]
        platform.changed()
        await entered.wait()
        release.set()
        await numbers.settle()
        assert len(numbers.added) == 3
        assert platform.entities["night"].name == "Preset temperature Restored"
        platform.changed()
        task = platform.task
        numbers.unload[0]()
        await numbers.settle()
        assert task.cancelled()
        assert not numbers.listeners
        platform.changed()
        assert len(numbers.added) == 3

    asyncio.run(scenario())


def test_disabled_delete_recreate_and_cache_cannot_prune_unknown_entries(numbers):
    async def scenario():
        numbers.coordinator.manager_entry_id = None
        numbers.coordinator.presets = {}
        numbers.registered("newer_than_cache", disabled_by="user")
        platform = await numbers.setup()
        assert not numbers.removed
        numbers.coordinator.presets = deepcopy(numbers.room.presets)
        numbers.coordinator.manager_entry_id = "manager"
        numbers.registered("night", disabled_by="user")
        del numbers.coordinator.presets["night"]
        platform.changed()
        await numbers.settle()
        assert "night" not in platform.entities
        numbers.coordinator.presets["night"] = {"name": "Back", "temperatures": {}}
        platform.changed()
        await numbers.settle()
        assert len(numbers.added) == 3
        assert numbers.added[-1].name == "Preset temperature Back"
        platform.stop()

    asyncio.run(scenario())
