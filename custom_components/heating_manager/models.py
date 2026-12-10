"""Data models for the Heating Manager integration."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .const import CONF_PRESET_HIDDEN, CONF_PRESET_ID, CONF_PRESET_NAME, CONF_PRESET_TEMPERATURES


@dataclass(slots=True)
class Preset:
    """A global preset: a name plus one target temperature per room."""

    preset_id: str
    name: str
    hidden: bool = False
    temperatures: dict[str, float] = field(default_factory=dict)

    def temperature_for(self, room_id: str, fallback: float | None = None) -> float | None:
        """Return the target for a room or the fallback when the preset has none."""
        return self.temperatures.get(room_id, fallback)

    def as_dict(self) -> dict[str, Any]:
        """Return the stored representation."""
        return {
            CONF_PRESET_ID: self.preset_id,
            CONF_PRESET_NAME: self.name,
            CONF_PRESET_HIDDEN: self.hidden,
            CONF_PRESET_TEMPERATURES: dict(self.temperatures),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Preset:
        """Build a preset from stored data."""
        return cls(
            preset_id=data[CONF_PRESET_ID],
            name=data[CONF_PRESET_NAME],
            hidden=bool(data.get(CONF_PRESET_HIDDEN, False)),
            temperatures={
                room_id: float(value)
                for room_id, value in data.get(CONF_PRESET_TEMPERATURES, {}).items()
            },
        )
