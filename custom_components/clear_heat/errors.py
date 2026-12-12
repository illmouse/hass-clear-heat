"""Safe diagnostics for failures crossing integration boundaries."""

import re

# Preserve local validation reasons, never arbitrary provider exception text.
_SAFE_REASONS = frozenset(
    {
        "opening_binding_missing",
        "room_unavailable",
        "schedule_changed",
        "preset_temperature_missing",
        "unsupported_hvac_mode",
        "unsupported_temperature_unit",
        "temperature_out_of_range",
        "preset_not_found",
        "invalid_temperature",
        "manager_unavailable",
        "History cursor is unknown or expired",
    }
)
_CONTROL_REASON = re.compile(
    r"(?:control_unavailable|control_out_of_range): number\.[a-z0-9_]+"
)


def safe_error(err: Exception) -> str:
    """Keep known reasons or a bounded category without URLs, keys or tracebacks."""
    message = str(err)
    if message in _SAFE_REASONS or _CONTROL_REASON.fullmatch(message):
        return message
    if isinstance(err, (ValueError, TypeError)):
        return "invalid_value"
    if isinstance(err, OSError):
        return "storage_or_connection_failed"
    return "operation_failed"
