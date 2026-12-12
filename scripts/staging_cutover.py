"""Disposable address-handover rehearsal; never installed in production."""

from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.storage import Store

METADATA = ("area_id", "labels", "name", "icon", "hidden_by")


def preflight(registry, mapping):
    """Resolve every row and free parking address before any mutation."""
    if len(set(mapping.values())) != len(mapping):
        raise ValueError("Duplicate target")
    if set(mapping) & set(mapping.values()):
        raise ValueError("Source and target overlap")
    moves = []
    for source_id, target_id in mapping.items():
        source = registry.async_get(source_id)
        target = registry.async_get(target_id)
        if source is None or target is None:
            raise ValueError("Missing registry row")
        if source.platform != "heating_manager" or target.platform != "clear_heat":
            raise ValueError("Unexpected platform")
        if source.domain != target.domain:
            raise ValueError("Entity domain mismatch")
        parking = f"{source.domain}.parked_{source.id}"
        if registry.async_get(parking) is not None:
            raise ValueError("Parking address collision")
        moves.append(
            {
                "source_id": source.id,
                "target_id": target.id,
                "original": source_id,
                "temporary": target_id,
                "parking": parking,
                "source_metadata": metadata(source),
                "target_metadata": metadata(target),
            }
        )
    return moves


def metadata(entry):
    values = {key: getattr(entry, key) for key in METADATA}
    values["labels"] = sorted(values["labels"])
    values["options"] = {key: dict(value) for key, value in entry.options.items()}
    return values


def update(registry, entry, address, values):
    values = dict(values)
    values["labels"] = set(values["labels"])
    options = values.pop("options")
    registry.async_update_entity(entry.entity_id, new_entity_id=address, **values)
    for domain in set(entry.options) | set(options):
        registry.async_update_entity_options(address, domain, options.get(domain))


def by_id(registry, registry_id):
    return next(row for row in registry.entities.values() if row.id == registry_id)


async def rollback(hass, store, journal):
    """Use stable row IDs so interrupted per-row progress is recoverable."""
    registry = er.async_get(hass)
    for move in reversed(journal["moves"]):
        target = by_id(registry, move["target_id"])
        if target.entity_id != move["temporary"]:
            occupied = registry.async_get(move["temporary"])
            if occupied is not None:
                raise ValueError("Rollback target address occupied")
            update(registry, target, move["temporary"], move["target_metadata"])
        source = by_id(registry, move["source_id"])
        if source.entity_id != move["original"]:
            occupied = registry.async_get(move["original"])
            if occupied is not None:
                raise ValueError("Rollback source address occupied")
            update(registry, source, move["original"], move["source_metadata"])
    journal["status"] = "rolled_back"
    await store.async_save(journal)


async def handover(hass, mapping, *, interrupt_after=None):
    """Journal before renames; injected interruption leaves recovery work explicit."""
    registry = er.async_get(hass)
    for entry in hass.config_entries.async_entries():
        if entry.domain in {"heating_manager", "clear_heat"} and (
            not entry.disabled_by or entry.state.value != "not_loaded"
        ):
            raise ValueError("Controllers must remain disabled and unloaded")
    if "clear_heat" in hass.data or "heating_manager" in hass.data:
        raise ValueError("Runtime still present")
    store = Store(hass, 1, "clear_heat.identity_handover")
    prior = await store.async_load()
    if prior and prior["status"] == "prepared":
        raise ValueError("Recover interrupted journal first")
    journal = {"status": "prepared", "moves": preflight(registry, mapping)}
    await store.async_save(journal)
    operations = 0
    for move in journal["moves"]:
        source = by_id(registry, move["source_id"])
        update(registry, source, move["parking"], move["source_metadata"])
        operations += 1
        if operations == interrupt_after:
            raise InterruptedError("Synthetic address handover interruption")
        target = by_id(registry, move["target_id"])
        update(registry, target, move["original"], move["source_metadata"])
        operations += 1
        if operations == interrupt_after:
            raise InterruptedError("Synthetic address handover interruption")
    journal["status"] = "complete"
    await store.async_save(journal)
    return journal


async def rehearse(hass, mapping):
    from custom_components.clear_heat_migration.handover import handover, rollback

    registry = er.async_get(hass)
    before = {
        row.id: (row.entity_id, metadata(row)) for row in registry.entities.values()
    }
    source_id, target_id = next(iter(mapping.items()))
    source = registry.async_get(source_id)
    collision = registry.async_get_or_create(
        source.domain,
        "staging_collision",
        "collision",
        suggested_object_id=f"parked_{source.id}",
    )
    try:
        await handover(hass, mapping)
    except ValueError as err:
        assert str(err) == "Parking address collision"
    else:
        raise AssertionError("Collision accepted")
    registry.async_remove(collision.entity_id)
    assert before == {
        row.id: (row.entity_id, metadata(row)) for row in registry.entities.values()
    }
    print("PASS address collision preflight makes no mutations")
    store = Store(hass, 1, "clear_heat.identity_handover")
    for interruption in (1, 2, 3, len(mapping) * 2):
        try:
            await handover(hass, mapping, interrupt_after=interruption)
        except InterruptedError:
            pass
        else:
            raise AssertionError("Interruption not reached")
        journal = await store.async_load()
        assert journal["status"] == "prepared"
        await rollback(hass, store, journal)
        await rollback(hass, store, journal)
        assert before == {
            row.id: (row.entity_id, metadata(row)) for row in registry.entities.values()
        }
    print("PASS interrupted address handovers recover idempotently from Store journal")
    journal = await handover(hass, mapping)
    for move in journal["moves"]:
        target = registry.async_get(move["original"])
        assert target.id == move["target_id"]
        assert metadata(target) == move["source_metadata"], (
            target.entity_id,
            metadata(target),
            move["source_metadata"],
        )
        assert registry.async_get(move["parking"]).id == move["source_id"]
    assert registry.async_get(source_id).entity_id != target_id
    print(f"PASS all {len(mapping)} sibling addresses and labels/areas preserved")


async def verify_restart(hass, mapping):
    registry = er.async_get(hass)
    journal = await Store(hass, 1, "clear_heat.identity_handover").async_load()
    assert journal["status"] == "complete"
    assert len(journal["moves"]) == len(mapping)
    for move in journal["moves"]:
        target = registry.async_get(move["original"])
        assert target.id == move["target_id"]
        assert target.platform == "clear_heat"
        assert metadata(target) == move["source_metadata"], (
            target.entity_id,
            metadata(target),
            move["source_metadata"],
        )
        assert registry.async_get(move["parking"]).id == move["source_id"]
    print("PASS separate-process restart preserves address ownership and metadata")
