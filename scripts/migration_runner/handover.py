"""Journaled reversible address handover using supported HA registries."""

from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.storage import Store

METADATA = ("area_id", "labels", "name", "icon", "hidden_by")
DEVICE_METADATA = ("area_id", "labels", "name_by_user")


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
    devices = dr.async_get(hass)
    for move in journal.get("devices", []):
        devices.async_update_device(move["target_id"], **move["target_metadata"])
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
    moves = preflight(registry, mapping)
    devices = dr.async_get(hass)
    device_moves = {}
    for move in moves:
        source = by_id(registry, move["source_id"])
        target = by_id(registry, move["target_id"])
        if source.device_id and target.device_id:
            old = devices.async_get(source.device_id)
            new = devices.async_get(target.device_id)
            device_moves[new.id] = {
                "target_id": new.id,
                "source_metadata": {key: getattr(old, key) for key in DEVICE_METADATA},
                "target_metadata": {key: getattr(new, key) for key in DEVICE_METADATA},
            }
            for values in (
                device_moves[new.id]["source_metadata"],
                device_moves[new.id]["target_metadata"],
            ):
                values["labels"] = sorted(values["labels"])
    journal = {
        "status": "prepared",
        "moves": moves,
        "devices": list(device_moves.values()),
    }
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
    for move in journal["devices"]:
        devices.async_update_device(move["target_id"], **move["source_metadata"])
    journal["status"] = "complete"
    await store.async_save(journal)
    return journal
