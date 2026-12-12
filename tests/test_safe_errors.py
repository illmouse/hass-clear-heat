"""Synthetic credentials must not escape service and archive boundaries."""

import ast
import asyncio
import importlib
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from test_backend import backend  # noqa: F401
from test_control import controlled_room, run, runtime  # noqa: F401

SECRET = "synthetic-publication-secret-42"
MESSAGE = f"HTTP 401 https://example.invalid/?api_key={SECRET}"


def test_room_service_and_stop_errors_are_safe(runtime):  # noqa: F811
    async def scenario():
        room = controlled_room(runtime)
        room.entity_id = "climate.room"
        runtime.hass.services.async_call.side_effect = runtime.HAError(MESSAGE)
        await room.async_reconcile()
        assert room.command_status == "error"
        assert room.errors["climate.room1"] == (
            "operation_failed; stop_failed: operation_failed"
        )
        assert SECRET not in repr(room.errors)
        assert SECRET not in repr(
            runtime.coordinator.history.async_record.call_args_list
        )

    run(runtime, scenario)


def test_forwarding_errors_keep_local_validation_and_hide_provider_text(backend):  # noqa: F811
    async def scenario():
        room = backend.room()
        backend.state("sensor.room", "19", unit_of_measurement="°C")
        backend.state("number.input", "18", unit_of_measurement="°C", min=0, max=50)
        backend.hass.services.async_call.side_effect = backend.HAError(MESSAGE)
        await room._async_forward_temperature()
        assert room.errors == {"number.input": "operation_failed"}
        backend.state("number.input", "18", unit_of_measurement="kelvin")
        await room._async_forward_temperature()
        assert room.errors["number.input"] == "unsupported_temperature_unit"

    asyncio.run(scenario())


def test_boiler_activity_does_not_expose_provider_secret(runtime):  # noqa: F811
    async def scenario():
        coordinator = runtime.coordinator
        coordinator.boiler_entity = "switch.boiler"
        runtime.state("switch.boiler", "off")
        runtime.hass.services.async_call.side_effect = runtime.HAError(MESSAGE)
        await coordinator._async_boiler_command(True)
        assert coordinator.boiler_error == "operation_failed"
        assert SECRET not in repr(coordinator.history.async_record.call_args_list)

    run(runtime, scenario)


def test_apply_preset_retains_partial_results_without_secret(backend):  # noqa: F811
    async def scenario():
        room = backend.room()
        room.async_set_preset = AsyncMock(side_effect=backend.HAError(MESSAGE))
        result = await backend.coordinator.async_apply_preset(
            "night", ["room1", "missing"]
        )
        assert [item["error"] for item in result] == [
            "operation_failed",
            "room_unavailable",
        ]
        assert SECRET not in repr(result)

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "message,expected",
    [
        (MESSAGE, "operation_failed"),
        (
            "History cursor is unknown or expired",
            "History cursor is unknown or expired",
        ),
    ],
)
def test_archive_execute_only_exposes_safe_reasons(backend, message, expected):  # noqa: F811
    # Exercise the actual wrapper without importing HA's decorator machinery.
    path = Path(__file__).parents[1] / "custom_components/clear_heat/websocket.py"
    tree = ast.parse(path.read_text())
    fn = next(node for node in tree.body if getattr(node, "name", None) == "_execute")
    safe = importlib.import_module("heating_backend_test.errors").safe_error
    namespace = {
        "DOMAIN": "clear_heat",
        "HomeAssistantError": backend.HAError,
        "vol": SimpleNamespace(Invalid=ValueError),
        "safe_error": safe,
    }
    exec(compile(ast.Module(body=[fn], type_ignores=[]), str(path), "exec"), namespace)  # noqa: S102
    connection = SimpleNamespace(send_error=Mock(), send_result=Mock())
    hass = SimpleNamespace(data={"clear_heat": backend.coordinator})
    asyncio.run(
        namespace["_execute"](
            hass, connection, {"id": 1}, AsyncMock(side_effect=backend.HAError(message))
        )
    )
    connection.send_error.assert_called_once_with(1, "operation_failed", expected)
    assert SECRET not in repr(connection.send_error.call_args)


def test_catalog_propagation_failure_does_not_expose_secret(backend):  # noqa: F811
    async def scenario():
        room = backend.room()
        await room.async_load()
        room.async_update_catalog = AsyncMock(side_effect=OSError(MESSAGE))
        await backend.coordinator.async_save_preset("night", "Night", {"room1": 18}, 0)
        assert room.errors["catalog"] == "storage_or_connection_failed"
        assert SECRET not in repr(room.errors)

    asyncio.run(scenario())
