"""One-time identity transfer is guarded, complete and retryable."""

import asyncio
import importlib.util
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_backend import backend  # noqa: F401

spec = importlib.util.spec_from_file_location(
    "identity_transfer",
    Path(__file__).parents[1] / "scripts/migration_runner/transfer.py",
)
transfer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(transfer)


@pytest.fixture
def migration():
    def entry(domain, identity):
        return SimpleNamespace(
            domain=domain,
            entry_id=identity,
            disabled_by="user",
            state="not_loaded",
            data={"kind": "room", "temperature_sensor": "sensor.room"},
            options={},
        )

    source, target = entry("heating_manager", "old"), entry("clear_heat", "new")
    data = {
        "heating_manager.catalog": {
            "presets": [{"preset_id": "night", "temperatures": {"old": 18}}]
        },
        "heating_manager.schedules": {
            "bindings": [{"schedule_entity": "schedule.night", "preset_id": "night"}]
        },
        "heating_manager.history": {
            "records": [{"subject": "old", "entity_id": "climate.room"}]
        },
        "heating_manager.room.old": {
            "catalog": {},
            "thermal": {"cycles": [1, 2]},
            "schedule_restore": {"target_temperature": 20},
        },
    }

    class Store:
        def __init__(self, hass, version, key):
            self.key = key

        async def async_load(self):
            return deepcopy(data.get(self.key))

        async def async_save(self, value):
            data[self.key] = deepcopy(value)

        async def async_remove(self):
            data.pop(self.key, None)

    registry = [
        SimpleNamespace(platform="heating_manager", entity_id="climate.room"),
        SimpleNamespace(platform="clear_heat", entity_id="climate.room_new"),
    ]
    hass = SimpleNamespace(
        data={},
        config_entries=SimpleNamespace(
            async_entries=lambda domain: (
                [source] if domain == "heating_manager" else [target]
            )
        ),
        migration_entity_inventory=registry,
    )
    return SimpleNamespace(
        hass=hass, source=source, target=target, data=data, store=Store
    )


def perform(migration, **kwargs):
    return asyncio.run(
        transfer.async_transfer(
            migration.hass,
            {"old": "new"},
            {"climate.room": "climate.room_new"},
            store_factory=migration.store,
            pristine_factory=lambda hass, key, target: (
                transfer.pristine_payloads(hass, key, target)
                if not key.startswith("clear_heat.room.")
                else []
            ),
            **kwargs,
        )
    )


def test_transfer_dry_run_and_retry_preserve_all_state(migration):
    original = deepcopy(migration.data)
    assert perform(migration)["pending_writes"] == 4
    assert migration.data == original
    assert perform(migration, apply=True)["pending_writes"] == 4
    assert perform(migration, apply=True)["pending_writes"] == 0
    assert migration.data["clear_heat.catalog"]["presets"][0]["temperatures"] == {
        "new": 18
    }
    assert migration.data["clear_heat.room.new"]["thermal"] == {"cycles": [1, 2]}
    assert migration.data["clear_heat.history"]["records"][0]["subject"] == "new"
    for key, value in original.items():
        assert migration.data[key] == value


@pytest.mark.parametrize(
    "failure",
    [
        "loaded",
        "runtime",
        "target_exists",
        "missing_room",
        "unmapped_preset",
        "missing_entity",
    ],
)
def test_transfer_preflight_never_writes_on_failure(migration, failure):
    if failure == "loaded":
        migration.source.state = "loaded"
    if failure == "runtime":
        migration.hass.data["heating_manager"] = object()
    if failure == "target_exists":
        migration.data["clear_heat.catalog"] = {"presets": []}
    if failure == "missing_room":
        del migration.data["heating_manager.room.old"]
    if failure == "unmapped_preset":
        migration.data["heating_manager.catalog"]["presets"][0]["temperatures"][
            "other"
        ] = 18
    if failure == "missing_entity":
        migration.hass.migration_entity_inventory.append(
            SimpleNamespace(platform="heating_manager", entity_id="sensor.sibling")
        )
    before = deepcopy(migration.data)
    with pytest.raises(ValueError):
        perform(migration, apply=True)
    assert migration.data == before


def test_remapping_rejects_key_collision():
    with pytest.raises(ValueError, match="collision"):
        transfer.remap_payload({"old": 1, "new": 2}, {"old": "new"}, {})


def test_initialized_pristine_target_is_accepted(migration):
    migration.data["clear_heat.catalog"] = {"revision": 0, "presets": []}
    assert perform(migration, apply=True)["pending_writes"] == 4
    assert migration.data["clear_heat.catalog"]["presets"][0]["temperatures"] == {
        "new": 18
    }


def test_customized_target_rejected(migration):
    migration.data["clear_heat.catalog"] = {"revision": 1, "presets": []}
    before = deepcopy(migration.data)
    with pytest.raises(ValueError, match="customized"):
        perform(migration, apply=True)
    assert migration.data == before


def test_partial_write_failure_rolls_back_and_retry_succeeds(migration):
    migration.data["clear_heat.catalog"] = {"revision": 0, "presets": []}
    original = deepcopy(migration.data)
    save = migration.store.async_save
    failed = False

    async def failing_save(store, value):
        nonlocal failed
        if store.key == "clear_heat.schedules" and not failed:
            failed = True
            raise OSError("synthetic disk failure")
        await save(store, value)

    migration.store.async_save = failing_save
    with pytest.raises(OSError):
        perform(migration, apply=True)
    assert migration.data["clear_heat.catalog"] == original["clear_heat.catalog"]
    assert "clear_heat.schedules" not in migration.data
    assert migration.data["clear_heat.migration"]["status"] == "rolled_back"
    perform(migration, apply=True)
    assert migration.data["clear_heat.migration"]["status"] == "complete"
    for key, value in original.items():
        if key.startswith("heating_manager"):
            assert migration.data[key] == value


def test_mapping_fingerprint_rejects_other_session(migration):
    migration.data["clear_heat.migration"] = {"fingerprint": "other"}
    with pytest.raises(ValueError, match="different mapping"):
        perform(migration, apply=True)


def test_enabled_entry_rejected(migration):
    migration.target.disabled_by = None
    with pytest.raises(ValueError, match="disabled"):
        perform(migration, apply=True)


def test_failed_rollback_is_reported(migration):
    migration.data["clear_heat.catalog"] = {"revision": 0, "presets": []}
    save = migration.store.async_save

    async def failing_save(store, value):
        if store.key == "clear_heat.schedules":
            raise OSError("write failed")
        if store.key == "clear_heat.catalog" and value == {
            "revision": 0,
            "presets": [],
        }:
            raise OSError("rollback failed")
        await save(store, value)

    migration.store.async_save = failing_save
    with pytest.raises(ValueError, match="Rollback failed"):
        perform(migration, apply=True)
    assert migration.data["clear_heat.migration"]["status"] == "rollback_failed"
    assert migration.data["clear_heat.migration"]["rollback_failures"] == [
        "clear_heat.catalog"
    ]


def test_changed_source_after_success_is_rejected(migration):
    perform(migration, apply=True)
    migration.data["heating_manager.room.old"]["thermal"] = {"cycles": [3]}
    with pytest.raises(ValueError):
        perform(migration, apply=True)


def test_pristine_room_payload_uses_canonical_runtime_schema(backend, monkeypatch):  # noqa: F811
    import sys

    room = backend.room()
    module = sys.modules[type(room).__module__]
    monkeypatch.setitem(sys.modules, "custom_components.clear_heat.manager", module)
    entry = SimpleNamespace(
        entry_id="room1",
        data={
            "kind": "room",
            "name": "Room",
            "thermostats": ["climate.a"],
            "temperature_sensor": "sensor.room",
        },
        options={},
    )
    payloads = transfer.pristine_payloads(
        backend.hass, "clear_heat.room.room1", {"room1": entry}
    )
    assert payloads[0]["hvac_mode"] == "off"
    assert payloads[0]["target_temperature"] == 18
    assert payloads[0]["thermal"]["source"] == "sensor.room"
    assert payloads[0]["catalog_revision"] == -1
    assert payloads[1]["catalog_revision"] == 0
