"""Native HA activities and read-only access to the legacy archive."""

from __future__ import annotations

import asyncio
import json
from copy import deepcopy
from typing import Any
from uuid import uuid4

from homeassistant.helpers.storage import Store

from .const import DOMAIN

DEFAULT_MAX_ENTRIES = 5000
MAX_QUERY_LIMIT = 500


class DecisionHistory:
    """Native activity publisher with a read-only legacy archive."""

    def __init__(self, hass, max_entries: int = DEFAULT_MAX_ENTRIES) -> None:
        if (
            isinstance(max_entries, bool)
            or not isinstance(max_entries, int)
            or max_entries < 1
        ):
            raise ValueError("max_entries must be a positive integer")
        self._hass = hass
        self._store = Store(hass, 1, f"{DOMAIN}.history")
        self._records: list[dict[str, Any]] = []
        self._lock = asyncio.Lock()
        self._loaded = False

    async def _async_load_locked(self) -> None:
        if self._loaded:
            return
        stored = await self._store.async_load()
        records = (stored or {}).get("records", [])
        if not isinstance(records, list):
            raise TypeError("Invalid history records")
        self._records = deepcopy(records)

        self._loaded = True

    async def async_load(self) -> None:
        """Load the legacy archive once, including concurrent queries."""
        async with self._lock:
            await self._async_load_locked()

    async def async_record(
        self,
        kind: str,
        subject: str,
        data: Any,
        context=None,
        *,
        entity_id=None,
        name=None,
        message=None,
    ) -> str:
        """Publish transitions through HA; retain UUID correlation."""
        if not isinstance(kind, str) or not isinstance(subject, str):
            raise TypeError("kind and subject must be strings")
        json.dumps(data, default=str, allow_nan=False)
        record_id = str(uuid4())
        if message is not None and entity_id:
            from homeassistant.components.logbook import async_log_entry
            from homeassistant.core import Context

            if isinstance(context, dict):
                context = Context(**context)
            async_log_entry(
                self._hass,
                name or "ClearHeat",
                message,
                domain=DOMAIN,
                entity_id=entity_id,
                context=context,
            )
        return record_id

    async def async_query(
        self,
        limit: int = 100,
        before: str | None = None,
        subject: str | None = None,
        kind: str | None = None,
    ) -> dict[str, Any]:
        """Return detached records plus next_before, without appending or saving."""
        if (
            isinstance(limit, bool)
            or not isinstance(limit, int)
            or not 1 <= limit <= MAX_QUERY_LIMIT
        ):
            raise ValueError(f"limit must be between 1 and {MAX_QUERY_LIMIT}")
        async with self._lock:
            await self._async_load_locked()
            end = len(self._records)
            if before is not None:
                end = next(
                    (
                        index
                        for index, record in enumerate(self._records)
                        if record["id"] == before
                    ),
                    -1,
                )
                if end == -1:
                    raise ValueError("History cursor is unknown or expired")
            matches = [
                record
                for record in reversed(self._records[:end])
                if (subject is None or record["subject"] == subject)
                and (kind is None or record["kind"] == kind)
            ]
            page = matches[:limit]
            return {
                "records": deepcopy(page),
                "next_before": page[-1]["id"] if len(matches) > limit else None,
            }

    async def async_flush(self) -> None:
        """Compatibility hook: legacy history is read-only."""
