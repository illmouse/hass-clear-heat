"""Exercise production preparation with synthetic actuators in isolated HA."""

import asyncio
import shutil
import tempfile
from pathlib import Path

from stage_migration import ROOT, new_hass


async def exercise(directory):
    from homeassistant import bootstrap
    from homeassistant.config_entries import ConfigEntry, ConfigEntryDisabler
    from homeassistant.helpers import entity_registry as er

    hass = await bootstrap.async_from_config_dict(
        {
            "recorder": {},
            "websocket_api": {},
            "clear_heat_migration": {"allow_writes": True},
        },
        hass=new_hass(directory),
    )
    await hass.async_start()
    try:
        hass.states.async_set("climate.synthetic_trv", "heat", {"temperature": 22})
        hass.states.async_set(
            "sensor.synthetic_temperature", "19", {"unit_of_measurement": "°C"}
        )
        hass.states.async_set(
            "number.synthetic_opening", "50", {"min": 0, "max": 100, "step": 1}
        )
        settings = {
            "name": "Synthetic",
            "thermostats": ["climate.synthetic_trv"],
            "temperature_sensor": "sensor.synthetic_temperature",
            "heating_control_enabled": True,
            "thermostat_controls": {
                "climate.synthetic_trv": {"opening_entity": "number.synthetic_opening"}
            },
        }
        entries = []
        for kind in ("manager", "room"):
            entry = ConfigEntry(
                version=2,
                minor_version=1,
                domain="heating_manager",
                title=kind,
                data={"kind": kind, **(settings if kind == "room" else {})},
                options={"show_sidebar": False} if kind == "manager" else {},
                source="user",
                unique_id=None,
                discovery_keys={},
                subentries_data=[],
                disabled_by=ConfigEntryDisabler.USER,
            )
            await hass.config_entries.async_add(entry)
            entries.append(entry)
        registry = er.async_get(hass)
        registry.async_get_or_create(
            "climate",
            "heating_manager",
            "heating_manager_" + entries[1].entry_id,
            config_entry=entries[1],
            suggested_object_id="synthetic_old",
        )
        from custom_components.clear_heat_migration.prepare import async_prepare

        calls = []

        async def service_call(self, *args, **kwargs):
            calls.append((args, kwargs))

        service_registry = type(hass.services)
        original_call = service_registry.async_call
        service_registry.async_call = service_call
        try:
            result = await async_prepare(hass)
            await hass.async_block_till_done()
            assert len(result["entries"]) == 2
            assert len(result["entities"]) == 1
            assert not calls, calls
            assert all(
                e.disabled_by for e in hass.config_entries.async_entries("clear_heat")
            )
            assert await async_prepare(hass) == result
            assert not calls, calls
        finally:
            service_registry.async_call = original_call
        print(
            "PASS native preparation and retry preserve bindings without actuator calls"
        )
    finally:
        await hass.async_stop()


def main():
    import os
    import socket

    if os.environ.get("CLEARHEAT_ISOLATED") != "1" or [
        name for _, name in socket.if_nameindex()
    ] != ["lo"]:
        raise SystemExit("Isolated loopback namespace required")
    with tempfile.TemporaryDirectory(prefix="clearheat-prepare-") as name:
        directory = Path(name)
        components = directory / "custom_components"
        components.mkdir()
        shutil.copytree(
            ROOT / "custom_components/clear_heat", components / "clear_heat"
        )
        shutil.copytree(
            ROOT / "scripts/migration_runner", components / "clear_heat_migration"
        )
        asyncio.run(exercise(directory))


if __name__ == "__main__":
    main()
