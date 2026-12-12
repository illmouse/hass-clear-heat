"""One-time Store transfer via HA APIs; never mutate entries or delete source data."""

import json
from copy import deepcopy
from hashlib import sha256
from types import SimpleNamespace

OLD_DOMAIN = "heating_manager"
NEW_DOMAIN = "clear_heat"


def remap_payload(value, entries, entities):
    """Remap exact references, including dictionary keys, without substring edits."""
    if isinstance(value, str):
        return entries.get(value, entities.get(value, value))
    if isinstance(value, list):
        return [remap_payload(item, entries, entities) for item in value]
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            mapped = entries.get(key, entities.get(key, key))
            if mapped in result:
                raise ValueError("Reference mapping collision")
            result[mapped] = remap_payload(item, entries, entities)
        return result
    return deepcopy(value)


def validate_entries(source, target, mapping):
    """Require a complete bijection and disabled, unloaded matching entries."""
    if set(mapping) != set(source) or set(mapping.values()) != set(target):
        raise ValueError("Entry mapping must cover every source and target entry")
    if len(set(mapping.values())) != len(mapping):
        raise ValueError("Entry mapping must be one-to-one")
    for old_id, new_id in mapping.items():
        old, new = source[old_id], target[new_id]
        if old.domain != OLD_DOMAIN or new.domain != NEW_DOMAIN:
            raise ValueError("Unexpected integration domain")
        for entry in (old, new):
            state = getattr(entry.state, "value", entry.state)
            if not entry.disabled_by or state != "not_loaded":
                raise ValueError(
                    "Every source and target entry must be disabled and unloaded"
                )
        if old.data.get("kind") not in {"room", "manager"} or old.data.get(
            "kind"
        ) != new.data.get("kind"):
            raise ValueError("Only current matching room/manager entries are supported")
        old_bindings = {**old.data, **old.options}
        new_bindings = {**new.data, **new.options}
        for key in set(old_bindings) | set(new_bindings):
            if old_bindings.get(key) != new_bindings.get(key):
                raise ValueError(f"Physical binding changed: {key}")


def pristine_payloads(hass, key, target):
    """Derive exact initial runtime schema from the installed canonical code."""
    if key.endswith(".catalog"):
        return [{"revision": 0, "presets": []}]
    if key.endswith(".schedules"):
        return [{"revision": 0, "bindings": []}]
    if key.endswith(".history"):
        return [{"records": []}]
    from custom_components.clear_heat.manager import RoomController

    entry_id = key.rsplit(".", 1)[-1]
    room = RoomController(hass, target[entry_id], SimpleNamespace())
    room.thermal.load(None, room.config.temperature_sensor)
    initial = room._as_dict()
    with_manager = deepcopy(initial)
    with_manager["catalog_revision"] = 0
    return [initial, with_manager]


async def async_transfer(
    hass,
    entry_mapping,
    entity_mapping,
    *,
    apply=False,
    store_factory=None,
    pristine_factory=None,
):
    """Preflight all Store writes; retry identical completed writes after interruption."""
    if store_factory is None:
        from homeassistant.helpers.storage import Store

        store_factory = Store
    source = {
        entry.entry_id: entry for entry in hass.config_entries.async_entries(OLD_DOMAIN)
    }
    target = {
        entry.entry_id: entry for entry in hass.config_entries.async_entries(NEW_DOMAIN)
    }
    validate_entries(source, target, entry_mapping)
    if OLD_DOMAIN in hass.data or NEW_DOMAIN in hass.data:
        raise ValueError(
            "Runtime coordinators must be absent; restart after disabling entries"
        )
    registry = None
    if hasattr(hass, "migration_entity_inventory"):
        registry = hass.migration_entity_inventory
    else:
        from homeassistant.helpers import entity_registry as er

        registry = er.async_get(hass).entities.values()
    owned = {entry.entity_id for entry in registry if entry.platform == OLD_DOMAIN}
    if set(entity_mapping) != owned or len(set(entity_mapping.values())) != len(
        entity_mapping
    ):
        raise ValueError(
            "Entity mapping must cover all source siblings without duplicate targets"
        )
    target_owned = {
        entry.entity_id for entry in registry if entry.platform == NEW_DOMAIN
    }
    if not set(entity_mapping.values()).issubset(target_owned):
        raise ValueError("Mapped target entities must exist in the ClearHeat registry")
    keys = [
        (f"{OLD_DOMAIN}.{suffix}", f"{NEW_DOMAIN}.{suffix}", False)
        for suffix in ("catalog", "schedules", "history")
    ]
    keys.extend(
        (f"{OLD_DOMAIN}.room.{old}", f"{NEW_DOMAIN}.room.{new}", True)
        for old, new in entry_mapping.items()
        if source[old].data["kind"] == "room"
    )
    fingerprint = sha256(
        json.dumps(
            {"entries": entry_mapping, "entities": entity_mapping}, sort_keys=True
        ).encode()
    ).hexdigest()
    journal_store = store_factory(hass, 1, f"{NEW_DOMAIN}.migration")
    journal = await journal_store.async_load()
    if journal is not None and journal.get("fingerprint") != fingerprint:
        raise ValueError("Migration journal belongs to a different mapping")
    writes = []
    snapshots = {}
    expected = {}
    pristine_factory = pristine_factory or pristine_payloads
    for old_key, new_key, required in keys:
        data = await store_factory(hass, 1, old_key).async_load()
        existing = await store_factory(hass, 1, new_key).async_load()
        snapshots[new_key] = existing
        if data is None:
            if existing is not None and existing not in pristine_factory(
                hass, new_key, target
            ):
                raise ValueError(
                    f"Target Store contains customized or learned data: {new_key}"
                )
            if required:
                raise ValueError(f"Missing source room state: {old_key}")
            continue
        # Reject references to unknown entry IDs in preset temperature maps.
        presets = (
            data.get("presets", [])
            if old_key.endswith(".catalog")
            else data.get("catalog", {}).values()
        )
        for preset in presets:
            if not set(preset.get("temperatures", {})).issubset(entry_mapping):
                raise ValueError("Preset references an unmapped room entry")
        migrated = remap_payload(data, entry_mapping, entity_mapping)
        target_store = store_factory(hass, 1, new_key)
        existing = await target_store.async_load()
        expected[new_key] = migrated
        snapshots[new_key] = existing
        if existing == migrated:
            continue
        if existing is not None and existing not in pristine_factory(
            hass, new_key, target
        ):
            raise ValueError(
                f"Target Store contains customized or learned data: {new_key}"
            )
        writes.append((new_key, target_store, migrated))
    if (
        journal is not None
        and journal.get("status") != "rolled_back"
        and journal.get("expected") != expected
    ):
        raise ValueError("Source payload changed since migration preparation")
    if apply:
        validate_entries(source, target, entry_mapping)
        # Persist every target snapshot before writing any target payload.
        if journal is None or journal.get("status") == "rolled_back":
            journal = {
                "fingerprint": fingerprint,
                "snapshots": snapshots,
                "expected": expected,
                "status": "prepared",
            }
            await journal_store.async_save(journal)
        elif journal.get("expected") != expected:
            raise ValueError("Source payload changed since migration preparation")
        completed = []
        try:
            for key, store, data in writes:
                # Include a possibly partially failed write in rollback.
                completed.append((key, store))
                await store.async_save(data)
            journal["status"] = "complete"
            await journal_store.async_save(journal)
        except BaseException:
            failures = []
            for key, store in reversed(completed):
                try:
                    previous = journal["snapshots"][key]
                    if previous is None:
                        await store.async_remove()
                    else:
                        await store.async_save(previous)
                except Exception:  # noqa: BLE001 - attempt every independent rollback
                    failures.append(key)
            journal["status"] = "rollback_failed" if failures else "rolled_back"
            journal["rollback_failures"] = failures
            await journal_store.async_save(journal)
            if failures:
                raise ValueError(
                    "Rollback failed for target Stores: " + ", ".join(failures)
                ) from None
            raise
    return {
        "apply": apply,
        "fingerprint": fingerprint,
        "pending_writes": len(writes),
        "entries": dict(entry_mapping),
        "entities": dict(entity_mapping),
    }
