"""Learning diagnostics registry policy without a live Home Assistant."""

import ast
import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.mark.parametrize("enabled", [False, True])
@pytest.mark.parametrize("disabled_by", [None, "integration", "user"])
def test_learning_registry_policy(enabled, disabled_by):
    source = Path(__file__).parents[1] / "custom_components/clear_heat/sensor.py"
    tree = ast.parse(source.read_text())
    setup = next(node for node in tree.body if isinstance(node, ast.AsyncFunctionDef))
    entries = {
        key: SimpleNamespace(disabled_by=disabled_by)
        for key in ("thermal_measurements", "thermal_learning_status")
    }
    updates = []
    registry = SimpleNamespace(
        async_get_entity_id=lambda domain, platform, unique: unique.rsplit("room_", 1)[
            1
        ],
        async_get=entries.get,
        async_update_entity=lambda entity, **kwargs: updates.append(
            (entity, kwargs["disabled_by"])
        ),
    )
    namespace = {
        "DOMAIN": "clear_heat",
        "er": SimpleNamespace(
            async_get=lambda hass: registry,
            RegistryEntryDisabler=SimpleNamespace(INTEGRATION="integration"),
        ),
        "RoomSensor": lambda room, key: key,
    }
    exec(  # noqa: S102 - trusted local setup function
        compile(ast.Module(body=[setup], type_ignores=[]), str(source), "exec"),
        namespace,
    )
    room = SimpleNamespace(
        config=SimpleNamespace(
            estimate_expected_heating=enabled, adaptive_early_stop=False
        )
    )
    added = []
    asyncio.run(
        namespace["async_setup_entry"](
            None, SimpleNamespace(runtime_data=room, entry_id="room"), added.extend
        )
    )
    assert len(added) == len(set(added))
    assert set(entries) <= set(added)
    expected = "integration" if not enabled and disabled_by is None else None
    should_update = (not enabled and disabled_by is None) or (
        enabled and disabled_by == "integration"
    )
    assert (
        updates == [(key, expected) for key in entries]
        if should_update
        else updates == []
    )
