"""Disposable real-HA migration exercise. Run in an isolated network namespace."""

import asyncio
import json
import logging
import os
import shutil
import socket
import subprocess
import sys
import tempfile
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def new_hass(config_dir):
    from homeassistant import loader
    from homeassistant.core import HomeAssistant

    logging.basicConfig(level=logging.INFO)
    hass = HomeAssistant(str(config_dir))
    loader.async_setup(hass)
    hass.config.skip_pip = True
    return hass


async def exercise(config_dir):
    from homeassistant import bootstrap
    from homeassistant.config_entries import ConfigEntry, ConfigEntryDisabler
    from homeassistant.helpers import entity_registry as er
    from homeassistant.helpers.storage import Store

    config = {
        "homeassistant": {
            "name": "Disposable ClearHeat",
            "country": "US",
            "latitude": 0,
            "longitude": 0,
            "elevation": 0,
            "time_zone": "UTC",
            "unit_system": "metric",
        },
        "http": {"server_host": "127.0.0.1", "server_port": 18123},
        "recorder": {},
        "api": {},
        "frontend": {},
        "websocket_api": {},
        "clear_heat_migration": {"allow_writes": True},
    }
    hass = await bootstrap.async_from_config_dict(config, hass=new_hass(config_dir))
    assert hass is not None
    await hass.async_start()
    try:
        hass.states.async_set("climate.synthetic_trv", "off", {"temperature": 18})
        hass.states.async_set(
            "sensor.synthetic_temperature",
            "19",
            {"unit_of_measurement": "°C", "device_class": "temperature"},
        )

        async def create(kind, data):
            flow = await hass.config_entries.flow.async_init(
                "clear_heat", context={"source": "user"}
            )
            flow = await hass.config_entries.flow.async_configure(
                flow["flow_id"], {"next_step_id": kind}
            )
            result = await hass.config_entries.flow.async_configure(
                flow["flow_id"], data
            )
            assert result["type"] == "create_entry", result
            await hass.async_block_till_done()
            entry = result["result"]
            assert entry.state.value == "loaded", entry.state
            return entry

        manager = await create("manager", {})
        room = await create(
            "room",
            {
                "name": "Synthetic room",
                "thermostats": ["climate.synthetic_trv"],
                "temperature_sensor": "sensor.synthetic_temperature",
            },
        )
        coordinator = room.runtime_data.coordinator
        await coordinator.async_save_preset(
            "night", "Night", {room.entry_id: 18}, coordinator.revision
        )
        await coordinator.async_save_preset(
            "day", "Day", {room.entry_id: 21}, coordinator.revision
        )
        await hass.async_block_till_done()
        assert await hass.config_entries.async_reload(room.entry_id)
        await hass.async_block_till_done()
        registry = er.async_get(hass)
        targets = list(er.async_entries_for_config_entry(registry, room.entry_id))
        assert len(targets) == 12, targets
        climate = next(
            target for target in targets if target.entity_id.startswith("climate.")
        )
        state = hass.states.get(climate.entity_id)
        assert state is not None
        assert state.attributes["temperature"] == room.runtime_data.target_temperature
        assert state.attributes["current_temperature"] == 19
        assert room.runtime_data.climate.temperature_unit == "°C"
        mapping = {}
        for entry in (manager, room):
            old = ConfigEntry(
                version=entry.version,
                minor_version=entry.minor_version,
                domain="heating_manager",
                title=entry.title,
                data=dict(entry.data),
                options=dict(entry.options),
                source="user",
                unique_id=None,
                discovery_keys={},
                subentries_data=[],
                disabled_by=ConfigEntryDisabler.USER,
            )
            await hass.config_entries.async_add(old)
            mapping[old.entry_id] = entry.entry_id
        from homeassistant.helpers import area_registry, label_registry

        area = area_registry.async_get(hass).async_create("Synthetic room area")
        label = label_registry.async_get(hass).async_create("Synthetic climate")
        entities = {}
        old_room = next(key for key, value in mapping.items() if value == room.entry_id)
        for target in targets:
            source = registry.async_get_or_create(
                target.entity_id.split(".", 1)[0],
                "heating_manager",
                target.unique_id.replace("clear_heat", "heating_manager").replace(
                    room.entry_id, old_room
                ),
                suggested_object_id="legacy_" + target.entity_id.split(".", 1)[1],
                config_entry=hass.config_entries.async_get_entry(old_room),
            )
            registry.async_update_entity(
                source.entity_id,
                area_id=area.id,
                labels={label.label_id},
                name="Preserved override",
                icon="mdi:radiator",
            )
            for domain, options in target.options.items():
                registry.async_update_entity_options(
                    source.entity_id, domain, dict(options)
                )
            entities[source.entity_id] = target.entity_id
        from custom_components.clear_heat_migration.transfer import remap_payload

        payload = remap_payload(
            deepcopy(room.runtime_data._as_dict()),
            {value: key for key, value in mapping.items()},
            {},
        )
        payload.update(
            hvac_mode="off",
            target_temperature=21,
            manual_temperature=20,
            schedule_restore={
                "target_temperature": 19,
                "manual_temperature": 20,
                "preset_id": "none",
            },
        )
        payload["thermal"].update(inertia_minutes=[3, 5], measurements=42)
        source_payloads = {
            "heating_manager.catalog": {
                "revision": 7,
                "presets": [
                    {"preset_id": key, "name": key, "temperatures": {old_room: temp}}
                    for key, temp in (("night", 18), ("day", 21))
                ],
            },
            "heating_manager.schedules": {"revision": 2, "bindings": []},
            "heating_manager.history": {
                "records": [{"id": "synthetic", "subject": old_room}]
            },
            f"heating_manager.room.{old_room}": payload,
        }
        for key, value in source_payloads.items():
            await Store(hass, 1, key).async_save(value)
        for entry in (room, manager):
            await hass.config_entries.async_set_disabled_by(
                entry.entry_id, ConfigEntryDisabler.USER
            )
        await hass.async_block_till_done()
        from custom_components.clear_heat_migration.transfer import pristine_payloads

        room_key = f"clear_heat.room.{room.entry_id}"
        await Store(hass, 1, "clear_heat.catalog").async_save(
            {"revision": 0, "presets": []}
        )
        await Store(hass, 1, room_key).async_save(
            pristine_payloads(hass, room_key, {room.entry_id: room})[0]
        )
        (config_dir / "staging-map.json").write_text(
            json.dumps(
                {
                    "entries": mapping,
                    "entities": entities,
                    "sources": source_payloads,
                    "room": room.entry_id,
                    "manager": manager.entry_id,
                }
            )
        )
        print(
            "PASS native config-flow creation, loaded platforms, registry siblings, disabled entries"
        )
    finally:
        await hass.async_stop()


async def transfer_phase(config_dir):
    import aiohttp
    from homeassistant import bootstrap
    from homeassistant.helpers.storage import Store

    data = json.loads((config_dir / "staging-map.json").read_text())
    hass = await bootstrap.async_from_config_dict(
        {
            "http": {"server_host": "127.0.0.1", "server_port": 18123},
            "recorder": {},
            "api": {},
            "websocket_api": {},
            "clear_heat_migration": {"allow_writes": True},
        },
        hass=new_hass(config_dir),
    )
    await hass.async_start()
    try:
        assert "clear_heat" not in hass.data
        from custom_components.clear_heat_migration.transfer import async_transfer

        await async_transfer(hass, data["entries"], data["entities"])
        user = await hass.auth.async_create_user(
            "Synthetic admin", group_ids=["system-admin"]
        )
        refresh = await hass.auth.async_create_refresh_token(
            user, client_id="http://127.0.0.1:18123/"
        )
        token = hass.auth.async_create_access_token(refresh)
        async with aiohttp.ClientSession() as session:  # noqa: SIM117
            async with session.ws_connect("http://127.0.0.1:18123/api/websocket") as ws:
                await ws.receive_json()
                await ws.send_json({"type": "auth", "access_token": token})
                assert (await ws.receive_json())["type"] == "auth_ok"
                snapshots = {
                    key.replace("heating_manager", "clear_heat").replace(
                        next(
                            k for k, v in data["entries"].items() if v == data["room"]
                        ),
                        data["room"],
                    ): None
                    for key in data["sources"]
                }
                for key in snapshots:
                    snapshots[key] = await Store(hass, 1, key).async_load()
                await ws.send_json({"id": 1, "type": "clear_heat_migration/snapshot"})
                captured = await ws.receive_json()
                assert captured["success"], captured
                exported = captured["result"]
                assert len(exported["entries"]) == 4
                for key, value in data["sources"].items():
                    assert exported["stores"][key] == value
                print("PASS authenticated read-only full settings and Store export")
                original_save = Store.async_save
                failed = False

                async def fail_once(store, payload):
                    nonlocal failed
                    if store.key == "clear_heat.schedules" and not failed:
                        failed = True
                        raise OSError("Synthetic staging write failure")
                    await original_save(store, payload)

                Store.async_save = fail_once
                try:
                    await ws.send_json(
                        {
                            "id": 2,
                            "type": "clear_heat_migration/transfer",
                            "entries": data["entries"],
                            "entities": data["entities"],
                            "apply": True,
                            "confirm_backup_and_consumers": True,
                        }
                    )
                    result = await ws.receive_json()
                    assert not result["success"], result
                    assert failed
                finally:
                    Store.async_save = original_save
                for key, expected in snapshots.items():
                    assert await Store(hass, 1, key).async_load() == expected
                journal = await Store(hass, 1, "clear_heat.migration").async_load()
                assert journal["status"] == "rolled_back", journal
                print(
                    "PASS authenticated partial-write failure restores actual Store snapshots"
                )
                for index, apply in enumerate((False, True, True), 3):
                    await ws.send_json(
                        {
                            "id": index,
                            "type": "clear_heat_migration/transfer",
                            "entries": data["entries"],
                            "entities": data["entities"],
                            "apply": apply,
                            "confirm_backup_and_consumers": apply,
                        }
                    )
                    result = await ws.receive_json()
                    assert result["success"], result
                    assert result["result"]["pending_writes"] == (
                        0 if index == 5 else 4
                    ), result
        for key, expected in data["sources"].items():
            assert await Store(hass, 1, key).async_load() == expected
        print("PASS authenticated runner dry-run/apply/retry and source preservation")
        transferred = await Store(
            hass, 1, f"clear_heat.room.{data['room']}"
        ).async_load()
        assert transferred["schedule_restore"]["target_temperature"] == 19
        from staging_cutover import rehearse

        await rehearse(hass, data["entities"])
        for entry_id in (data["manager"], data["room"]):
            await hass.config_entries.async_set_disabled_by(entry_id, None)
        await hass.async_block_till_done()
        room = hass.config_entries.async_get_entry(data["room"])
        assert room.state.value == "loaded", room.state
        assert room.runtime_data.manual_temperature == 20
        assert list(room.runtime_data.thermal.inertia_minutes) == [3, 5]
        assert room.runtime_data.thermal.measurements == 42
        print("PASS cutover restored desired state and learned counters")
    finally:
        await hass.async_stop()


async def restart_phase(config_dir):
    from homeassistant import bootstrap

    data = json.loads((config_dir / "staging-map.json").read_text())
    hass = await bootstrap.async_from_config_dict(
        {
            "http": {"server_host": "127.0.0.1", "server_port": 18123},
            "recorder": {},
            "frontend": {},
            "websocket_api": {},
        },
        hass=new_hass(config_dir),
    )
    await hass.async_start()
    try:
        await hass.async_block_till_done()
        room = hass.config_entries.async_get_entry(data["room"])
        assert room.state.value == "loaded", room.state
        assert room.runtime_data.manual_temperature == 20
        assert list(room.runtime_data.thermal.inertia_minutes) == [3, 5]
        assert room.runtime_data.thermal.measurements == 42
        assert room.runtime_data.target_temperature == 19
        assert room.runtime_data.schedule_restore is None
        from staging_cutover import verify_restart

        await verify_restart(hass, data["entities"])
        print("PASS separate-process restart preserves learned and desired state")
    finally:
        await hass.async_stop()


def main():
    if os.environ.get("CLEARHEAT_ISOLATED") != "1" or [
        name for _, name in socket.if_nameindex()
    ] != ["lo"]:
        raise SystemExit("A loopback-only network namespace is required")
    if len(sys.argv) == 3:
        asyncio.run(
            {"create": exercise, "transfer": transfer_phase, "restart": restart_phase}[
                sys.argv[1]
            ](Path(sys.argv[2]))
        )
        return
    with tempfile.TemporaryDirectory(prefix="clearheat-staging-") as directory:
        config_dir = Path(directory)
        components = config_dir / "custom_components"
        components.mkdir()
        shutil.copytree(
            ROOT / "custom_components/clear_heat", components / "clear_heat"
        )
        shutil.copytree(
            ROOT / "scripts/migration_runner", components / "clear_heat_migration"
        )
        for phase in ("create", "transfer", "restart"):
            subprocess.run([sys.executable, __file__, phase, directory], check=True)


if __name__ == "__main__":
    main()
