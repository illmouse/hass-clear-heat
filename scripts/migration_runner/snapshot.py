"""Read-only snapshot through Home Assistant runtime and Store APIs."""

from copy import deepcopy

from homeassistant.helpers.storage import Store

DOMAINS = ("heating_manager", "clear_heat")


async def async_snapshot(hass):
    """Capture integration settings and payloads without changing controller state."""
    entries = [
        entry
        for domain in DOMAINS
        for entry in hass.config_entries.async_entries(domain)
    ]
    keys = [
        f"{domain}.{suffix}"
        for domain in DOMAINS
        for suffix in ("catalog", "schedules", "history")
    ]
    keys.extend(
        f"{entry.domain}.room.{entry.entry_id}"
        for entry in entries
        if entry.data.get("kind") == "room"
    )
    stores = {key: await Store(hass, 1, key).async_load() for key in keys}
    runtimes = {}
    for domain in DOMAINS:
        coordinator = hass.data.get(domain)
        if coordinator is None:
            continue
        runtimes[domain] = {
            "catalog": deepcopy(coordinator.snapshot()),
            "schedules": deepcopy(coordinator.scheduler.snapshot()),
            "rooms": {
                entry_id: deepcopy(room._as_dict())
                for entry_id, room in coordinator.rooms.items()
            },
        }
    return {
        "entries": [
            {
                "entry_id": entry.entry_id,
                "domain": entry.domain,
                "title": entry.title,
                "data": dict(entry.data),
                "options": dict(entry.options),
                "version": entry.version,
                "minor_version": entry.minor_version,
                "disabled_by": entry.disabled_by,
                "state": entry.state.value,
            }
            for entry in entries
        ],
        "stores": stores,
        "runtimes": runtimes,
    }
