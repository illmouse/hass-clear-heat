"""Human labels, stable service IDs and room-scoped climate choices."""

import ast
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest


@pytest.fixture
def thermostat():
    # Exercise the entity methods without importing an installed HA runtime.
    tree = ast.parse(Path("custom_components/clear_heat/climate.py").read_text())
    nodes = [node for node in tree.body if isinstance(node, ast.ClassDef)]
    entity = nodes[1]
    entity.bases = []
    keep = {"_preset_labels", "preset_mode", "preset_modes", "async_set_preset_mode"}
    entity.body = [
        node
        for node in entity.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name in keep
    ]
    namespace = {}
    exec(  # noqa: S102 - compile local repository entity methods
        compile(ast.Module(body=nodes, type_ignores=[]), "<climate>", "exec"), namespace
    )
    climate = namespace["RoomThermostat"]()
    room = SimpleNamespace(
        presets={},
        preset_id="none",
        async_set_preset=AsyncMock(),
    )
    room.preset_options = lambda: ["none", *room.presets]
    climate.room = room
    climate._context = object()
    return climate


def test_custom_labels_and_legacy_id_validation(thermostat):
    thermostat.room.presets = {"uuid-1": {"name": "Guest"}, "night": {"name": "Night"}}
    modes = thermostat.preset_modes
    assert json.loads(json.dumps(modes)) == ["none", "Guest", "night"]
    # This is the membership operation used by HA before the entity method.
    assert "uuid-1" in modes
    assert "missing" not in modes
    for value in ("Guest", "uuid-1", "night", "none"):
        assert value in thermostat.preset_modes
        asyncio.run(thermostat.async_set_preset_mode(value))
    assert [
        call.args[0] for call in thermostat.room.async_set_preset.await_args_list
    ] == ["uuid-1", "uuid-1", "night", "none"]


def test_rename_keeps_active_id_and_legacy_service(thermostat):
    thermostat.room.presets = {"uuid-1": {"name": "Guest"}}
    thermostat.room.preset_id = "uuid-1"
    assert thermostat.preset_mode == "Guest"
    thermostat.room.presets["uuid-1"]["name"] = "Holiday"
    assert thermostat.preset_mode == "Holiday"
    assert list(thermostat.preset_modes) == ["none", "Holiday"]
    assert "Guest" not in thermostat.preset_modes
    asyncio.run(thermostat.async_set_preset_mode("Holiday"))
    thermostat.room.async_set_preset.assert_awaited_once_with(
        "uuid-1", context=thermostat._context
    )


def test_duplicate_names_and_reserved_collisions(thermostat):
    thermostat.room.presets = {
        "id1": {"name": "Guest"},
        "id2": {"name": "Guest"},
        "id3": {"name": "none"},
        "id4": {"name": "night"},
        "id5": {"name": "id1"},
        "id6": {"name": "Guest (2)"},
        "night": {"name": "Night"},
    }
    labels = thermostat._preset_labels()
    assert len(set(labels.values())) == len(labels)
    assert labels["none"] == "none"
    assert labels["night"] == "night"
    assert labels["id3"] != "none"
    assert labels["id4"] != "night"
    assert labels["id5"] != "id1"
    for key, label in labels.items():
        asyncio.run(thermostat.async_set_preset_mode(label))
        thermostat.room.async_set_preset.assert_awaited_with(
            key, context=thermostat._context
        )
    original = labels.copy()
    thermostat.room.presets = dict(reversed(list(thermostat.room.presets.items())))
    assert thermostat._preset_labels() == original


def test_room_options_filter_and_none(thermostat):
    thermostat.room.presets = {"id1": {"name": "Home"}, "id2": {"name": "Away"}}
    thermostat.room.preset_options = lambda: ["none", "id1"]
    assert list(thermostat.preset_modes) == ["none", "Home"]
    assert "id2" not in thermostat.preset_modes
    assert thermostat.preset_mode == "none"
