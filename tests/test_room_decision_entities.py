"""Decision entity contracts at the Home Assistant boundary."""

import asyncio
import importlib
import sys
from types import ModuleType, SimpleNamespace

import pytest
from test_backend import backend  # noqa: F401
from test_control import controlled_room, run, runtime  # noqa: F401


@pytest.fixture
def sensors(monkeypatch, runtime):  # noqa: F811
    class BinarySensorEntity:
        _attr_entity_registry_enabled_default = True
        _attr_entity_category = None
        _attr_device_class = None

        def async_on_remove(self, callback):
            self.remove = callback

        def async_write_ha_state(self):
            self.writes += 1

    for name, attrs in {
        "homeassistant.components": {},
        "homeassistant.components.binary_sensor": {
            "BinarySensorEntity": BinarySensorEntity,
            "BinarySensorDeviceClass": SimpleNamespace(WINDOW="window"),
        },
        "homeassistant.helpers.device_registry": {"DeviceInfo": lambda **kw: kw},
    }.items():
        module = ModuleType(name)
        module.__dict__.update(attrs)
        monkeypatch.setitem(sys.modules, name, module)
    monkeypatch.delitem(
        sys.modules, "heating_backend_test.binary_sensor", raising=False
    )
    return importlib.import_module("heating_backend_test.binary_sensor")


def test_setup_identity_defaults_and_subscription(runtime, sensors):  # noqa: F811
    async def scenario():
        room = controlled_room(runtime)
        entities = []
        await sensors.async_setup_entry(
            runtime.hass, SimpleNamespace(runtime_data=room), entities.extend
        )
        assert len(entities) == 3
        request, guest = entities[1:]
        for entity, key in [
            (request, "boiler_request"),
            (guest, "opportunistic_heating"),
        ]:
            assert entity._attr_unique_id == f"clear_heat_room1_{key}"
            assert entity._attr_device_info == entities[0]._attr_device_info
            assert entity._attr_entity_registry_enabled_default
            assert entity._attr_entity_category is None
            assert entity._attr_device_class is None
            entity.writes = 0
            await entity.async_added_to_hass()
            runtime.coordinator.notify()
            assert entity.writes == 1
            entity.remove()
        room.config.name = "Renamed"
        assert (
            sensors.RoomDecisionSensor(room, "boiler_request")._attr_unique_id
            == request._attr_unique_id
        )

    run(runtime, scenario)


def test_unknown_priority_and_unavailable(runtime, sensors):  # noqa: F811
    room = controlled_room(runtime)
    coordinator = runtime.coordinator
    entity = sensors.RoomDecisionSensor(room, "boiler_request")
    assert entity.available and entity.is_on is None
    coordinator.boiler_entity = "switch.boiler"
    coordinator.room_decisions = {room.entry_id: (True, False)}
    assert entity.is_on is True
    for attr, value in [
        ("manager_entry_id", None),
        ("boiler_entity", None),
        ("reloading_entries", 1),
        ("_startup_reconciliation", True),
        ("room_decisions", None),
    ]:
        old = getattr(coordinator, attr)
        setattr(coordinator, attr, value)
        assert entity.is_on is None
        room.hvac_mode = "off"
        assert entity.is_on is False
        room.hvac_mode = "heat"
        setattr(coordinator, attr, old)
    room.config.heating_control_enabled = False
    assert entity.is_on is False
    room.async_stop()
    assert not entity.available


def test_overlapping_reload_keeps_subscribed_decision_unknown(runtime, sensors):  # noqa: F811
    from unittest.mock import AsyncMock

    from test_boiler_lifecycle import options_callback

    async def scenario():
        room = controlled_room(runtime)
        coordinator = runtime.coordinator
        runtime.state("switch.boiler", "on")
        coordinator.boiler_entity = "switch.boiler"
        runtime.hass.data = {"clear_heat": coordinator}
        await coordinator.async_evaluate_control()
        entity = sensors.RoomDecisionSensor(room, "boiler_request")
        observed = []
        entity.async_write_ha_state = lambda: observed.append(entity.is_on)
        await entity.async_added_to_hass()
        assert entity.is_on is True
        entered = [asyncio.Event(), asyncio.Event()]
        release = [asyncio.Event(), asyncio.Event()]

        async def reload(entry_id):
            index = int(entry_id)
            entered[index].set()
            await release[index].wait()
            return True

        runtime.hass.config_entries = SimpleNamespace(
            async_reload=AsyncMock(side_effect=reload)
        )
        callback = options_callback()
        tasks = [
            asyncio.create_task(
                callback(
                    runtime.hass,
                    SimpleNamespace(entry_id=str(index), data={"kind": "room"}),
                )
            )
            for index in range(2)
        ]
        await asyncio.gather(*(event.wait() for event in entered))
        assert entity.is_on is None and observed[-1] is None
        release[0].set()
        await tasks[0]
        assert coordinator.reloading_entries == 1 and entity.is_on is None
        release[1].set()
        await tasks[1]
        assert coordinator.reloading_entries == 0 and entity.is_on is True
        assert observed[-1] is True
        entity.remove()

    run(runtime, scenario)


def test_rebind_and_release_invalidate_subscribed_decision(runtime, sensors):  # noqa: F811

    async def scenario():
        room = controlled_room(runtime)
        coordinator = runtime.coordinator
        runtime.state("switch.old", "on")
        runtime.state("switch.new", "off")
        await coordinator.async_configure_boiler("switch.old")
        entity = sensors.RoomDecisionSensor(room, "boiler_request")
        observed = []
        entity.async_write_ha_state = lambda: observed.append(entity.is_on)
        await entity.async_added_to_hass()
        assert entity.is_on is True
        entered, release = asyncio.Event(), asyncio.Event()
        original = coordinator._async_boiler_command

        async def blocked_command(on, *args, **kwargs):
            if not on:
                entered.set()
                await release.wait()
            return await original(on, *args, **kwargs)

        coordinator._async_boiler_command = blocked_command
        runtime.state("sensor.room1", "20", unit_of_measurement="°C")
        task = asyncio.create_task(coordinator.async_configure_boiler("switch.new"))
        await entered.wait()
        assert entity.is_on is None and observed[-1] is None
        release.set()
        await task
        assert entity.is_on is False and observed[-1] is False
        await coordinator.async_release_boiler()
        assert entity.is_on is None and observed[-1] is None
        await coordinator.async_configure_boiler("switch.new")
        assert entity.is_on is False and observed[-1] is False
        entity.remove()

    run(runtime, scenario)


def test_relay_unknown_notifies_opportunistic_entity(runtime, sensors):  # noqa: F811
    async def scenario():
        room = controlled_room(runtime, temperature=19.8)
        room.config.opportunistic_heating = True
        coordinator = runtime.coordinator
        runtime.state("switch.boiler", "off")
        coordinator.boiler_entity = "switch.boiler"
        await coordinator.async_evaluate_control()
        entity = sensors.RoomDecisionSensor(room, "opportunistic_heating")
        observed = []
        entity.async_write_ha_state = lambda: observed.append(entity.is_on)
        await entity.async_added_to_hass()
        assert entity.is_on is False
        before = (room.decision_reason, room.heating_allowed)
        old = runtime.hass.states.get("switch.boiler")
        runtime.state("switch.boiler", "unknown")
        coordinator._boiler_changed(
            SimpleNamespace(
                data={
                    "entity_id": "switch.boiler",
                    "old_state": old,
                    "new_state": runtime.hass.states.get("switch.boiler"),
                }
            )
        )
        while runtime.tasks:
            tasks, runtime.tasks = runtime.tasks, []
            await asyncio.gather(*tasks)
        assert (room.decision_reason, room.heating_allowed) == before
        assert entity.is_on is None and observed and observed[-1] is None
        entity.remove()

    run(runtime, scenario)
