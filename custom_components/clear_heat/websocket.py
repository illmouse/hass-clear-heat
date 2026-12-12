"""Read-only admin API for the legacy history archive."""

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError

from .const import DOMAIN
from .errors import safe_error
from .history import MAX_QUERY_LIMIT


@callback
def async_setup_websocket(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_history)


async def _execute(hass, connection, msg, operation) -> None:
    try:
        runtime = hass.data.get(DOMAIN)
        if runtime is None or runtime.manager_entry_id is None:
            raise HomeAssistantError("manager_unavailable")
        result = await operation(runtime)
    except (HomeAssistantError, ValueError, vol.Invalid) as err:
        connection.send_error(msg["id"], "operation_failed", safe_error(err))
    else:
        connection.send_result(msg["id"], result)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/history",
        vol.Optional("limit", default=100): vol.All(
            int, vol.Range(min=1, max=MAX_QUERY_LIMIT)
        ),
        vol.Optional("before"): str,
        vol.Optional("subject"): str,
        vol.Optional("kind"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_history(hass, connection, msg) -> None:
    await _execute(
        hass,
        connection,
        msg,
        lambda runtime: runtime.history.async_query(
            limit=msg.get("limit", 100),
            before=msg.get("before"),
            subject=msg.get("subject"),
            kind=msg.get("kind"),
        ),
    )
