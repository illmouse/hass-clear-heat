"""Native target creation with existing lifecycle control inhibition."""

from homeassistant.config_entries import ConfigEntryDisabler
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.storage import Store
from homeassistant.setup import async_setup_component

from .transfer import validate_entries


async def async_prepare(hass):
    """Create disabled targets; never dispatch room commands during preparation."""
    source = {
        e.entry_id: e for e in hass.config_entries.async_entries("heating_manager")
    }
    if not source or any(
        not e.disabled_by or e.state.value != "not_loaded" for e in source.values()
    ):
        raise ValueError("All legacy entries must be disabled and unloaded")
    if "heating_manager" in hass.data:
        raise ValueError("Restart after disabling legacy controllers first")
    for entry in source.values():
        if entry.data.get("kind") == "room" and not {**entry.data, **entry.options}.get(
            "heating_control_enabled"
        ):
            raise ValueError(
                "Preparation requires enabled independent control inhibition"
            )
    journal_store = Store(hass, 1, "clear_heat.preparation")
    journal = await journal_store.async_load() or {"entries": {}}
    mapping = journal["entries"]
    existing = {e.entry_id for e in hass.config_entries.async_entries("clear_heat")}
    if existing != set(mapping.values()):
        raise ValueError("Unjournaled target entries require review")
    if not await async_setup_component(hass, "clear_heat", {}):
        raise ValueError("ClearHeat component setup failed")
    coordinator = hass.data["clear_heat"]
    coordinator.reloading_entries += 1
    try:
        for old_id, old in source.items():
            if old_id in mapping:
                new = hass.config_entries.async_get_entry(mapping[old_id])
                await hass.config_entries.async_set_disabled_by(
                    new.entry_id, ConfigEntryDisabler.USER
                )
                hass.config_entries.async_update_entry(
                    new, data=dict(old.data), options=dict(old.options)
                )
                continue
            kind = old.data["kind"]
            flow = await hass.config_entries.flow.async_init(
                "clear_heat", context={"source": "user"}
            )
            flow = await hass.config_entries.flow.async_configure(
                flow["flow_id"], {"next_step_id": kind}
            )
            merged = {**old.data, **old.options}
            merged.pop("kind", None)
            if kind == "manager":
                merged = {}
            result = await hass.config_entries.flow.async_configure(
                flow["flow_id"], merged
            )
            if result["type"] != "create_entry":
                raise ValueError("Native creation rejected saved configuration")
            new = result["result"]
            mapping[old_id] = new.entry_id
            await journal_store.async_save(journal)
            await hass.config_entries.async_set_disabled_by(
                new.entry_id, ConfigEntryDisabler.USER
            )
            hass.config_entries.async_update_entry(
                new, data=dict(old.data), options=dict(old.options)
            )
        target = {
            e.entry_id: e for e in hass.config_entries.async_entries("clear_heat")
        }
        validate_entries(source, target, mapping)
        registry = er.async_get(hass)
        entity_mapping = {}
        for row in list(registry.entities.values()):
            if row.platform != "heating_manager":
                continue
            new_entry = target[mapping[row.config_entry_id]]
            unique_id = row.unique_id.replace(
                "heating_manager_", "clear_heat_", 1
            ).replace(row.config_entry_id, new_entry.entry_id, 1)
            new_id = registry.async_get_entity_id(row.domain, "clear_heat", unique_id)
            if new_id is None:
                siblings = er.async_entries_for_config_entry(
                    registry, new_entry.entry_id
                )
                device_id = next(item.device_id for item in siblings if item.device_id)
                new_id = registry.async_get_or_create(
                    row.domain,
                    "clear_heat",
                    unique_id,
                    config_entry=new_entry,
                    device_id=device_id,
                    suggested_object_id="clearheat_migration_" + row.id,
                ).entity_id
            entity_mapping[row.entity_id] = new_id
        journal["entities"] = entity_mapping
        await journal_store.async_save(journal)
        return journal
    finally:
        for entry in hass.config_entries.async_entries("clear_heat"):
            if not entry.disabled_by:
                await hass.config_entries.async_set_disabled_by(
                    entry.entry_id, ConfigEntryDisabler.USER
                )
        coordinator.reloading_entries -= 1
