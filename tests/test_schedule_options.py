"""Native schedule binding options entry points."""

import asyncio
from unittest.mock import AsyncMock

from test_backend import backend  # noqa: F401
from test_native_options import manager_flow, native, seed_presets  # noqa: F401


def test_schedule_binding_saved_without_options_reload(native):  # noqa: F811
    async def scenario():
        await seed_presets(native)
        native.backend.state("schedule.night", "off")
        flow = manager_flow(native)
        menu = await flow.async_step_presets()
        assert "schedules" in menu["menu_options"]
        form = await flow.async_step_schedule_add()
        assert form["step_id"] == "schedule_add"
        result = await flow.async_step_schedule_add(
            {
                "schedule_entity": "schedule.night",
                "preset_id": "night",
                "enabled": True,
            }
        )
        assert result == {"type": "abort", "reason": "schedule_saved"}
        scheduler = native.backend.coordinator.scheduler
        assert len(scheduler.bindings) == 1
        key = next(iter(scheduler.bindings))
        await flow.async_step_schedule_edit({"binding_id": key})
        confirmation = await flow.async_step_schedule_values({"delete": True})
        assert confirmation["step_id"] == "schedule_delete"
        assert key in scheduler.bindings
        result = await flow.async_step_schedule_delete({"confirm": True})
        assert result["reason"] == "schedule_deleted"
        assert not scheduler.bindings
        assert native.backend.hass.states.get("schedule.night") is not None

    asyncio.run(scenario())


def test_schedule_definition_diagnostics(native):  # noqa: F811
    async def scenario():
        scheduler = native.backend.coordinator.scheduler
        scheduler.bindings = {
            key: {
                "id": key,
                "schedule_entity": "schedule." + key,
                "preset_id": "night",
                "enabled": True,
            }
            for key in ("a", "b")
        }
        native.backend.hass.services.async_call = AsyncMock(
            side_effect=[
                {"schedule.a": {"monday": [{"from": "08:00", "to": "10:00"}]}},
                {"schedule.b": {"monday": [{"from": "09:00", "to": "11:00"}]}},
            ]
        )
        flow = manager_flow(native)
        result = await flow.async_step_schedule_conflicts()
        assert "09:00" in result["description_placeholders"]["conflicts"]
        assert "schedule.a" in result["description_placeholders"]["conflicts"]
        call = native.backend.hass.services.async_call.call_args
        assert call.kwargs["return_response"] is True

    asyncio.run(scenario())
