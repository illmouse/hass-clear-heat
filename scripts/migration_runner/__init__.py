"""Temporary admin-only migration runner. Never distributed with ClearHeat."""

import asyncio

import voluptuous as vol
from homeassistant.components import websocket_api

from .transfer import async_transfer

_LOCK = asyncio.Lock()


async def async_setup(hass, config):
    """Register only when the owner explicitly installs and configures the runner."""
    websocket_api.async_register_command(hass, ws_transfer)
    return True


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
