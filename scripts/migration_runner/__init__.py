"""Temporary admin-only migration runner. Never distributed with ClearHeat."""

import asyncio

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.helpers.storage import Store

from .handover import handover, rollback
from .prepare import async_prepare
from .snapshot import async_snapshot
from .transfer import async_transfer

_LOCK = asyncio.Lock()


async def async_setup(hass, config):
    """Enable export alone unless maintenance writes are explicitly configured."""
    websocket_api.async_register_command(hass, ws_snapshot)
    if config.get("clear_heat_migration", {}).get("allow_writes", False):
        websocket_api.async_register_command(hass, ws_transfer)
        websocket_api.async_register_command(hass, ws_maintenance)
    return True


@websocket_api.websocket_command(
    {vol.Required("type"): "clear_heat_migration/snapshot"}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_snapshot(hass, connection, msg):
    async with _LOCK:
        result = await async_snapshot(hass)
    connection.send_result(msg["id"], result)


@websocket_api.websocket_command(
    {
        vol.Required("type"): "clear_heat_migration/transfer",
        vol.Required("entries"): {str: str},
        vol.Required("entities"): {str: str},
        vol.Optional("apply", default=False): bool,
        vol.Optional("confirm_backup_and_consumers", default=False): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_transfer(hass, connection, msg):
    if msg["apply"] and not msg["confirm_backup_and_consumers"]:
        connection.send_error(
            msg["id"],
            "confirmation_required",
            "Backup and consumer audit confirmation required",
        )
        return
    try:
        async with _LOCK:
            result = await async_transfer(
                hass, msg["entries"], msg["entities"], apply=msg["apply"]
            )
    except (ValueError, OSError):
        connection.send_error(
            msg["id"],
            "migration_blocked",
            "Preflight or Store transfer failed; inspect mapping, entry states and target stores",
        )
    else:
        connection.send_result(msg["id"], result)


@websocket_api.websocket_command(
    {
        vol.Required("type"): "clear_heat_migration/maintenance",
        vol.Required("operation"): vol.In(("prepare", "handover", "rollback")),
        vol.Required("confirm_backup_and_consumers"): vol.In((True,)),
        vol.Optional("entities", default={}): {str: str},
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_maintenance(hass, connection, msg):
    try:
        async with _LOCK:
            if msg["operation"] == "prepare":
                result = await async_prepare(hass)
            elif msg["operation"] == "handover":
                result = await handover(hass, msg["entities"])
            else:
                for entry in hass.config_entries.async_entries():
                    if entry.domain in ("heating_manager", "clear_heat") and (
                        not entry.disabled_by or entry.state.value != "not_loaded"
                    ):
                        raise ValueError("Disable both controllers before rollback")
                store = Store(hass, 1, "clear_heat.identity_handover")
                result = await store.async_load()
                if result is None:
                    raise ValueError("Missing handover journal")
                await rollback(hass, store, result)
    except (ValueError, OSError) as err:
        connection.send_error(msg["id"], "maintenance_blocked", str(err))
    else:
        connection.send_result(msg["id"], result)
