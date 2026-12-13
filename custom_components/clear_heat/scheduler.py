"""Serialized preset scheduling using native Home Assistant schedule entities."""

from __future__ import annotations

import asyncio
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store

from .const import DOMAIN
from .errors import safe_error
from .schedule_conflicts import find_conflicts, weekly_intervals


class PresetScheduler:
    """Own durable bindings; never change the native schedules themselves."""

    def __init__(self, coordinator):
        self.coordinator = coordinator
        self.hass = coordinator.hass
        self.bindings = {}
        self.revision = 0
        self._store = Store(self.hass, 1, f"{DOMAIN}.schedules")
        self._lock = asyncio.Lock()
        self._apply_lock = asyncio.Lock()
        self._unsubscribers = []
        self._pending = None
        self._running = False
        self._generation = 0
        self._decision = None
        self._completed_rooms = set()
        self._intervals = {}
        self._reactivated = set()
        self._definition_errors = set()
        self._last_report = None
        self.status = "idle"
        self.errors = []

    async def async_load(self):
        stored = await self._store.async_load() or {}
        self.bindings = {item["id"]: item for item in stored.get("bindings", [])}
        self.revision = stored.get("revision", 0)

    def snapshot(self):
        return {
            "revision": self.revision,
            "bindings": deepcopy(list(self.bindings.values())),
            "status": self.status,
            "errors": list(self.errors),
        }

    async def async_save_binding(
        self, binding_id, schedule_entity, preset_id, enabled, revision
    ):
        if not isinstance(schedule_entity, str) or not schedule_entity.startswith(
            "schedule."
        ):
            raise HomeAssistantError("invalid_schedule")
        async with self._lock:
            self._check_revision(revision)
            if preset_id not in self.coordinator.presets:
                raise HomeAssistantError("preset_not_found")
            if self.hass.states.get(schedule_entity) is None:
                raise HomeAssistantError("invalid_schedule")
            if any(
                item["schedule_entity"] == schedule_entity and key != binding_id
                for key, item in self.bindings.items()
            ):
                raise HomeAssistantError("duplicate_schedule")
            if binding_id is not None and binding_id not in self.bindings:
                raise HomeAssistantError("schedule_not_found")
            updated = deepcopy(self.bindings)
            key = binding_id or uuid4().hex
            updated[key] = {
                "id": key,
                "schedule_entity": schedule_entity,
                "preset_id": preset_id,
                "enabled": bool(enabled),
            }
            await self._async_save(updated)
        return self.snapshot()

    def _check_revision(self, revision):
        if self.coordinator.manager_entry_id is None:
            raise HomeAssistantError("manager_unavailable")
        if revision != self.revision:
            raise HomeAssistantError("version_conflict")

    async def async_delete_binding(self, binding_id, revision):
        async with self._lock:
            self._check_revision(revision)
            if binding_id not in self.bindings:
                raise HomeAssistantError("schedule_not_found")
            updated = deepcopy(self.bindings)
            del updated[binding_id]
            await self._async_save(updated)
        return self.snapshot()

    async def _async_save(self, bindings):
        revision = self.revision + 1
        await self._store.async_save(
            {"revision": revision, "bindings": list(bindings.values())}
        )
        self.bindings, self.revision = bindings, revision
        self._generation += 1
        self.request_evaluation()
        self.coordinator.notify()

    def async_start(self):
        if self._running:
            return
        self._running = True
        self._generation += 1
        self._decision = None
        self._completed_rooms.clear()
        self._unsubscribers = [
            self.hass.bus.async_listen("state_changed", self._state_changed),
            async_track_time_interval(self.hass, self._tick, timedelta(minutes=1)),
        ]
        self.request_evaluation()

    def async_stop(self):
        self._running = False
        self._generation += 1
        for unsubscribe in self._unsubscribers:
            unsubscribe()
        self._unsubscribers.clear()
        if self._pending:
            self._pending.cancel()
            self._pending = None

    @callback
    def _state_changed(self, event):
        entity = event.data.get("entity_id")
        if any(b["schedule_entity"] == entity for b in self.bindings.values()):
            new = event.data.get("new_state")
            if new is not None and new.state == "off":
                self._reactivated.add(entity)
                self._completed_rooms.clear()
            self._generation += 1
            self.request_evaluation()

    @callback
    def _tick(self, _now):
        self.request_evaluation()

    @callback
    def request_evaluation(self):
        if not self._running or self._pending is not None:
            return
        # Batch state events at touching schedule boundaries before choosing.
        self._pending = self.hass.loop.call_later(1, self._dispatch)

    @callback
    def _dispatch(self):
        self._pending = None
        self.hass.async_create_task(self.async_evaluate())

    def _selection(self):
        active, invalid = [], []
        for item in self.bindings.values():
            if not item["enabled"]:
                continue
            state = self.hass.states.get(item["schedule_entity"])
            if state is None or state.state not in ("on", "off"):
                invalid.append(item["schedule_entity"])
            elif item["preset_id"] not in self.coordinator.presets:
                invalid.append(item["schedule_entity"] + ": preset_not_found")
            elif state.state == "on":
                active.append(item["id"])
        invalid.extend(sorted(self._definition_errors))
        if invalid:
            return ("unavailable", tuple(sorted(invalid)))
        if len(active) > 1:
            return ("conflict", tuple(sorted(active)))
        if active:
            item = self.bindings[active[0]]
            return (
                "active",
                item["id"],
                item["preset_id"],
                self._intervals.get(item["schedule_entity"], ""),
            )
        return ("idle",)

    async def _refresh_intervals(self):
        """Identify connected native windows rather than changing next_event attributes."""
        self._definition_errors.clear()
        for item in tuple(self.bindings.values()):
            entity = item["schedule_entity"]
            state = self.hass.states.get(entity)
            if not item["enabled"] or state is None or state.state != "on":
                continue
            try:
                response = await self.hass.services.async_call(
                    "schedule",
                    "get_schedule",
                    {"entity_id": entity},
                    blocking=True,
                    return_response=True,
                )
                definition = (
                    response.get(entity) if isinstance(response, dict) else None
                )
                if not isinstance(definition, dict):
                    raise TypeError("schedule_definition_unavailable")
                blocks = sorted(
                    (day * 86400 + start, day * 86400 + end)
                    for day, start, end in weekly_intervals(definition)
                )
                merged = []
                for start, end in sorted(
                    (start + shift, end + shift)
                    for shift in (-604800, 0, 604800)
                    for start, end in blocks
                ):
                    if merged and start <= merged[-1][1]:
                        merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
                    else:
                        merged.append((start, end))
                now = datetime.now(UTC).astimezone(
                    ZoneInfo(getattr(self.hass.config, "time_zone", "UTC"))
                )
                monday = now.replace(
                    hour=0, minute=0, second=0, microsecond=0
                ) - timedelta(days=now.weekday())
                position = (now - monday).total_seconds()
                found = False
                for start, end in merged:
                    if start <= position < end:
                        found = True
                        token = (
                            "continuous"
                            if end - start >= 604800
                            else (monday + timedelta(seconds=start)).isoformat()
                            + "/"
                            + (monday + timedelta(seconds=end)).isoformat()
                        )
                        self._intervals[entity] = "window-v2:" + token
                        break
                if not found:
                    raise ValueError("schedule_definition_inconsistent")
            except (HomeAssistantError, ValueError, TypeError, KeyError, OSError):
                self._definition_errors.add(entity + ": definition_unavailable")

    def _same_legacy_window(self, previous, decision):
        """Adopt legacy markers without rewriting a manual target."""
        prefix = ":".join(decision[1:3])
        if previous == prefix:
            return True
        if not isinstance(previous, str) or not previous.startswith(prefix + ":"):
            return False
        legacy = previous[len(prefix) + 1 :]
        if legacy.startswith("window-v2:"):
            return False
        try:
            boundary = datetime.fromisoformat(legacy)
            token = decision[3].removeprefix("window-v2:")
            if token == "continuous":
                return True
            start, end = (datetime.fromisoformat(value) for value in token.split("/"))
            return start < boundary <= end
        except (ValueError, TypeError):
            return False

    async def _report(self, key, message, entity):
        if key == self._last_report:
            return
        await self.coordinator.history.async_record(
            "schedule",
            "scheduler",
            {"decision": key},
            entity_id=entity,
            message=message,
        )
        self._last_report = key

    async def async_evaluate(self):
        async with self._apply_lock:
            if (
                not self._running
                or not self.hass.is_running
                or self.coordinator.manager_entry_id is None
                or self.coordinator.reloading_entries
            ):
                return
            generation = self._generation
            await self._refresh_intervals()
            if generation != self._generation or not self._running:
                self.request_evaluation()
                return
            decision = self._selection()
            self.status = decision[0]
            self.errors = []
            if decision != self._decision:
                self._decision = decision
                self._completed_rooms.clear()
            if decision[0] not in ("active", "unavailable"):
                generation = self._generation

                def restore_current():
                    return (
                        self._running
                        and generation == self._generation
                        and self._selection() == decision
                    )

                for room in tuple(self.coordinator.rooms.values()):
                    try:
                        await room.async_restore_schedule(restore_current)
                    except (HomeAssistantError, ValueError, OSError) as err:
                        self.errors.append(f"{room.entry_id}: {safe_error(err)}")
            if decision[0] == "conflict":
                entities = [
                    self.bindings[key]["schedule_entity"] for key in decision[1]
                ]
                await self._report(
                    decision,
                    "Возник конфликт расписаний пресетов: "
                    + ", ".join(entities)
                    + ". Ни один пресет не был применён.",
                    entities[0],
                )
            elif decision[0] == "unavailable":
                self.errors.extend(decision[1])
                await self._report(
                    decision,
                    "Применение расписаний приостановлено: недоступно расписание или пресет: "
                    + ", ".join(decision[1])
                    + ". Ни один пресет не был применён.",
                    next((b["schedule_entity"] for b in self.bindings.values()), None),
                )
            elif decision[0] == "active":
                generation = self._generation

                def current():
                    return (
                        self._running
                        and self.coordinator.manager_entry_id is not None
                        and generation == self._generation
                        and self._selection() == decision
                    )

                for room in tuple(self.coordinator.rooms.values()):
                    if not current():
                        self.request_evaluation()
                        break
                    selection = ":".join(filter(None, decision[1:]))
                    if room.entry_id in self._completed_rooms:
                        continue
                    reactivated = (
                        self.bindings[decision[1]]["schedule_entity"]
                        in self._reactivated
                    )
                    if not reactivated and (
                        room.schedule_selection == selection
                        or self._same_legacy_window(room.schedule_selection, decision)
                    ):
                        try:
                            await room.async_adopt_schedule(selection, current)
                        except (HomeAssistantError, ValueError, OSError) as err:
                            self.errors.append(f"{room.entry_id}: {safe_error(err)}")
                        else:
                            self._completed_rooms.add(room.entry_id)
                        continue
                    try:
                        await room.async_set_preset(
                            decision[2], guard=current, scheduled=selection
                        )
                    except (HomeAssistantError, ValueError, OSError) as err:
                        self.errors.append(f"{room.entry_id}: {safe_error(err)}")
                    else:
                        self._completed_rooms.add(room.entry_id)
                if current() and not self.errors:
                    self._reactivated.discard(
                        self.bindings[decision[1]]["schedule_entity"]
                    )
                if current():
                    item = self.bindings[decision[1]]
                    preset = self.coordinator.presets[item["preset_id"]]
                    report = (decision, tuple(self.errors))
                    message = (
                        f"Расписание {item['schedule_entity']}: пресет «{preset['name']}» применён."
                        if not self.errors
                        else "Ошибка применения пресета по расписанию: "
                        + "; ".join(self.errors)
                    )
                    await self._report(report, message, item["schedule_entity"])
            elif not self.errors:
                self._last_report = None
            if self.errors and decision[0] == "idle":
                entity = next(
                    (b["schedule_entity"] for b in self.bindings.values()), None
                )
                if entity is None:
                    entity = next(
                        (
                            room.entity_id
                            for room in self.coordinator.rooms.values()
                            if room.entity_id
                        ),
                        None,
                    )
                await self._report(
                    (decision, tuple(self.errors)),
                    "Ошибки планировщика пресетов: " + "; ".join(self.errors),
                    entity,
                )
            self.coordinator.notify()

    async def async_diagnostics(self):
        """Read native definitions through their public response service."""
        entities = sorted(
            {b["schedule_entity"] for b in self.bindings.values() if b["enabled"]}
        )
        definitions, unavailable = {}, []
        for entity in entities:
            try:
                result = await self.hass.services.async_call(
                    "schedule",
                    "get_schedule",
                    {"entity_id": entity},
                    blocking=True,
                    return_response=True,
                )
                definition = (result or {}).get(entity)
                if not isinstance(definition, dict):
                    raise TypeError("schedule_definition_unavailable")
                definitions[entity] = definition
            except (HomeAssistantError, ValueError, TypeError):
                unavailable.append(entity)
        try:
            conflicts = find_conflicts(self.bindings.values(), definitions)
        except (ValueError, KeyError, TypeError):
            conflicts = []
            unavailable = entities
        return {
            **self.snapshot(),
            "conflicts": conflicts,
            "unavailable_definitions": unavailable,
        }
