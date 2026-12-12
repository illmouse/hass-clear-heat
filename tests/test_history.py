"""Native activity events and read-only legacy history regressions."""

import asyncio
import importlib
import json
import sys
from copy import deepcopy
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import ClassVar
from uuid import UUID, uuid4

import pytest


@pytest.fixture
def history_module(monkeypatch):
    class Store:
        data: ClassVar = {}
        loads = 0
        writes = 0

        def __init__(self, hass, version, key):
            self.key = key

        async def async_load(self):
            type(self).loads += 1
            await asyncio.sleep(0)
            return deepcopy(self.data.get(self.key))

        async def async_save(self, data):
            type(self).writes += 1
            raise AssertionError("Legacy history must never be written")

    class Context:
        def __init__(self, id=None, parent_id=None, user_id=None):
            self.id = id
            self.parent_id = parent_id
            self.user_id = user_id

    events = []

    def async_log_entry(hass, name, message, **kwargs):
        events.append({"hass": hass, "name": name, "message": message, **kwargs})

    for name in (
        "homeassistant",
        "homeassistant.components",
        "homeassistant.components.logbook",
        "homeassistant.core",
        "homeassistant.helpers",
        "homeassistant.helpers.storage",
    ):
        monkeypatch.setitem(sys.modules, name, ModuleType(name))
    sys.modules["homeassistant.helpers.storage"].Store = Store
    sys.modules["homeassistant.core"].Context = Context
    sys.modules["homeassistant.components.logbook"].async_log_entry = async_log_entry
    package = ModuleType("history_backend_test")
    package.__path__ = [
        str(Path(__file__).parents[1] / "custom_components/clear_heat")
    ]
    monkeypatch.setitem(sys.modules, package.__name__, package)
    for name in ("history", "const"):
        monkeypatch.delitem(sys.modules, f"{package.__name__}.{name}", raising=False)
    module = importlib.import_module(f"{package.__name__}.history")
    return SimpleNamespace(
        History=module.DecisionHistory,
        Store=Store,
        Context=Context,
        events=events,
        storage_key=f"{module.DOMAIN}.history",
        domain=module.DOMAIN,
    )


def test_native_event_preserves_context_and_returns_unique_uuid(history_module):
    async def scenario():
        hass = object()
        history = history_module.History(hass)
        context = history_module.Context(
            id="request", parent_id="parent", user_id="admin"
        )
        data = {"correlation_id": uuid4(), "nested": [1]}
        record_id = await history.async_record(
            "decision",
            "room",
            data,
            context,
            entity_id="climate.room",
            name="Living room",
            message="Heating started",
        )
        assert str(UUID(record_id)) == record_id
        assert history_module.events == [
            {
                "hass": hass,
                "name": "Living room",
                "message": "Heating started",
                "domain": history_module.domain,
                "entity_id": "climate.room",
                "context": context,
            }
        ]
        second_id = await history.async_record("decision", "room", {})
        assert str(UUID(second_id)) == second_id
        assert second_id != record_id
        assert len(history_module.events) == 1
        assert history_module.Store.loads == 0
        assert history_module.Store.writes == 0

    asyncio.run(scenario())


def test_context_dict_reconstructed_with_default_name(history_module):
    async def scenario():
        context = {"id": "request", "parent_id": "parent", "user_id": "admin"}
        await history_module.History(None).async_record(
            "decision",
            "room",
            {},
            context,
            entity_id="climate.room",
            message="Heating stopped",
        )
        event = history_module.events[0]
        assert event["name"] == "ClearHeat"
        assert isinstance(event["context"], history_module.Context)
        assert vars(event["context"]) == context
        assert context == {"id": "request", "parent_id": "parent", "user_id": "admin"}

    asyncio.run(scenario())


def test_native_event_without_context(history_module):
    asyncio.run(
        history_module.History(None).async_record(
            "decision",
            "room",
            {},
            entity_id="climate.room",
            message="Changed",
        )
    )
    assert history_module.events[0]["context"] is None


@pytest.mark.parametrize(
    "kwargs",
    [
        {},
        {"message": "Changed"},
        {"entity_id": "climate.room"},
        {"entity_id": "", "message": "Changed"},
    ],
)
def test_incomplete_event_metadata_does_not_publish(history_module, kwargs):
    record_id = asyncio.run(
        history_module.History(None).async_record(
            "decision",
            "room",
            {},
            **kwargs,
        )
    )
    UUID(record_id)
    assert history_module.events == []
    assert history_module.Store.loads == 0
    assert history_module.Store.writes == 0


@pytest.mark.parametrize("bad_value", [float("nan"), float("inf"), float("-inf")])
def test_invalid_json_never_publishes_or_writes(history_module, bad_value):
    async def scenario():
        history = history_module.History(None)
        with pytest.raises(ValueError):
            await history.async_record(
                "decision",
                "room",
                {"nested": [bad_value]},
                entity_id="climate.room",
                message="Invalid",
            )
        assert history_module.events == []
        assert history_module.Store.loads == 0
        assert (await history.async_query())["records"] == []
        await history.async_flush()
        assert history_module.Store.writes == 0

    asyncio.run(scenario())


@pytest.mark.parametrize("kind,subject", [(None, "room"), ("decision", 1)])
def test_invalid_record_identity_never_publishes(history_module, kind, subject):
    with pytest.raises(TypeError):
        asyncio.run(
            history_module.History(None).async_record(
                kind,
                subject,
                {},
                entity_id="climate.room",
                message="Invalid",
            )
        )
    assert history_module.events == []
    assert history_module.Store.writes == 0


def test_legacy_archive_is_untrimmed_paginated_and_never_written(history_module):
    async def scenario():
        records = [
            {
                "id": str(i),
                "kind": "even" if i % 2 == 0 else "odd",
                "subject": "other" if i == 6 else "room",
                "data": {"nested": [i]},
            }
            for i in range(12)
        ]
        stored = {"records": records}
        history_module.Store.data[history_module.storage_key] = deepcopy(stored)
        history = history_module.History(None, max_entries=2)
        await asyncio.gather(
            history.async_load(), history.async_load(), history.async_query()
        )
        assert history_module.Store.loads == 1
        page = await history.async_query(limit=2, kind="even", subject="room")
        assert [r["id"] for r in page["records"]] == ["10", "8"]
        assert page["next_before"] == "8"
        older = await history.async_query(
            limit=2,
            before=page["next_before"],
            kind="even",
            subject="room",
        )
        assert [r["id"] for r in older["records"]] == ["4", "2"]
        last = await history.async_query(
            limit=2,
            before=older["next_before"],
            kind="even",
            subject="room",
        )
        assert [r["id"] for r in last["records"]] == ["0"]
        assert last["next_before"] is None
        page["records"][0]["data"]["nested"].append(99)
        all_records = await history.async_query()
        assert all_records == {"records": list(reversed(records)), "next_before": None}
        json.dumps(all_records, allow_nan=False)
        assert (await history.async_query(subject="missing"))["records"] == []
        assert (await history.async_query(before="0"))["records"] == []
        with pytest.raises(ValueError, match="expired"):
            await history.async_query(before="missing")
        await history.async_record(
            "decision",
            "room",
            {},
            entity_id="climate.room",
            message="New activity",
        )
        await history.async_flush()
        assert await history.async_query() == all_records
        restored = history_module.History(None, max_entries=1)
        assert await restored.async_query() == all_records
        assert history_module.Store.data[history_module.storage_key] == stored
        assert history_module.Store.writes == 0

    asyncio.run(scenario())


def test_flush_is_noop_without_loading(history_module):
    asyncio.run(history_module.History(None).async_flush())
    assert history_module.Store.loads == 0
    assert history_module.Store.writes == 0


@pytest.mark.parametrize("limit", [0, -1, 501, True, 1.5, "10"])
def test_invalid_query_limit(history_module, limit):
    with pytest.raises(ValueError):
        asyncio.run(history_module.History(None).async_query(limit=limit))
    assert history_module.Store.loads == 0
    assert history_module.Store.writes == 0
