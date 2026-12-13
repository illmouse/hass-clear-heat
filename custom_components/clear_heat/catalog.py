"""Single-writer preset catalog and integration-wide room registry."""

from __future__ import annotations

import asyncio
import re
from copy import deepcopy
from datetime import timedelta
from time import monotonic
from uuid import uuid4

from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store

from .const import DOMAIN
from .control import decide
from .errors import safe_error
from .history import DecisionHistory
from .models import validate_temperature
from .scheduler import PresetScheduler


class HeatingCoordinator:
    """Own the catalog; room controllers only write their own stores."""

    def __init__(self, hass):
        self.hass = hass
        self.rooms = {}
        self.history = DecisionHistory(hass)
        self.scheduler = PresetScheduler(self)
        self.boiler_entity = None
        self.boiler_error = None
        self._control_lock = asyncio.Lock()
        self.room_decisions = None
        self._decision_generation = 0
        self.reloading_entries = 0
        self._startup_reconciliation = not hass.is_running
        self._startup_deadline = None
        self._startup_timer = None
        self._last_boiler_decision = None
        self._boiler_decision_id = None
        self._boiler_unsubscribe = None
        self._boiler_retry_unsubscribe = None
        self._boiler_last_command = None
        self._boiler_last_command_time = 0.0
        self.manager_entry_id = None
        self.presets = {}
        self.revision = 0
        self._store = Store(hass, 1, f"{DOMAIN}.catalog")
        self._lock = asyncio.Lock()
        self._listeners = []

    async def async_load(self):
        await self.history.async_load()
        await self.scheduler.async_load()
        data = await self._store.async_load() or {}
        self.presets = self._validate(data.get("presets", []))
        self.revision = int(data.get("revision", 0))

    @staticmethod
    def _validate(presets):
        result = {}
        for raw in presets:
            key = raw.get("preset_id", raw.get("key"))
            name = raw.get("name", "").strip()
            if (
                not isinstance(key, str)
                or not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", key)
                or key == "none"
            ):
                raise HomeAssistantError("invalid_preset_key")
            if key in result:
                raise HomeAssistantError("duplicate_preset_key")
            if not name:
                raise HomeAssistantError("invalid_name")
            temperatures = {
                room_id: validate_temperature(value)
                for room_id, value in raw.get("temperatures", {}).items()
            }
            result[key] = {"preset_id": key, "name": name, "temperatures": temperatures}
        return result

    def async_add_listener(self, listener):
        self._listeners.append(listener)
        return lambda: (
            self._listeners.remove(listener) if listener in self._listeners else None
        )

    def notify(self):
        for listener in tuple(self._listeners):
            listener()

    def invalidate_room_decisions(self):
        self._decision_generation += 1
        if self.room_decisions is not None:
            self.room_decisions = None
            self.notify()

    def snapshot(self):
        return {
            "revision": self.revision,
            "presets": deepcopy(list(self.presets.values())),
            "rooms": [room.snapshot() for room in self.rooms.values()],
            "manager_available": self.manager_entry_id is not None,
            "boiler": {
                "entity_id": self.boiler_entity,
                "state": (
                    self.hass.states.get(self.boiler_entity).state
                    if self.boiler_entity and self.hass.states.get(self.boiler_entity)
                    else None
                ),
                "error": self.boiler_error,
                "decision_id": self._boiler_decision_id,
            },
        }

    async def async_snapshot(self):
        return self.snapshot()

    async def _async_mutate(self, revision, change):
        async with self._lock:
            if self.manager_entry_id is None:
                raise HomeAssistantError("manager_unavailable")
            if revision is not None and revision != self.revision:
                raise HomeAssistantError("version_conflict")
            updated = deepcopy(self.presets)
            change(updated)
            updated = self._validate(list(updated.values()))
            next_revision = self.revision + 1
            await self._store.async_save(
                {"revision": next_revision, "presets": list(updated.values())}
            )
            self.presets, self.revision = updated, next_revision
            self.scheduler.request_evaluation()
            # Keep propagation ordered with catalog commits, without reloading entries.
            rooms = tuple(self.rooms.values())
            results = await asyncio.gather(
                *(room.async_update_catalog(updated, next_revision) for room in rooms),
                return_exceptions=True,
            )
            for room, result in zip(rooms, results, strict=True):
                if isinstance(result, Exception):
                    room.errors["catalog"] = safe_error(result)
            self.notify()
            return self.snapshot()

    async def async_save_preset(self, preset_id, name, temperatures, revision):
        preset = next(
            iter(
                self._validate(
                    [
                        {
                            "preset_id": preset_id,
                            "name": name,
                            "temperatures": temperatures,
                        }
                    ]
                ).values()
            )
        )
        return await self._async_mutate(
            revision, lambda values: values.update({preset_id: preset})
        )

    def configured_rooms(self):
        return {
            entry.entry_id: {**entry.data, **entry.options}.get("name", entry.title)
            for entry in self.hass.config_entries.async_entries(DOMAIN)
            if entry.data.get("kind") == "room"
        }

    async def async_create_preset(self, name, revision):
        return await self.async_save_preset(
            uuid4().hex, name, dict.fromkeys(self.configured_rooms(), 18.0), revision
        )

    async def async_rename_preset(self, preset_id, name, revision):
        def rename(values):
            if preset_id not in values:
                raise HomeAssistantError("preset_not_found")
            values[preset_id]["name"] = name

        return await self._async_mutate(revision, rename)

    async def async_set_room_preset_temperatures(
        self, entry_id, temperatures, revision
    ):
        def update(values):
            for preset_id, temperature in temperatures.items():
                if preset_id not in values:
                    raise HomeAssistantError("preset_not_found")
                values[preset_id]["temperatures"][entry_id] = validate_temperature(
                    temperature
                )

        return await self._async_mutate(revision, update)

    async def async_set_room_preset_temperature(self, preset_id, entry_id, temperature):
        # Merge independent number writes against the catalog under its lock.
        return await self.async_set_room_preset_temperatures(
            entry_id, {preset_id: temperature}, None
        )

    async def async_delete_preset(self, preset_id, revision):
        def delete(values):
            if preset_id not in values:
                raise HomeAssistantError("preset_not_found")
            del values[preset_id]

        return await self._async_mutate(revision, delete)

    async def async_catalog_upsert(self, preset, expected_version):
        return await self.async_save_preset(
            preset.get("key", preset.get("preset_id")),
            preset["name"],
            preset["temperatures"],
            expected_version,
        )

    async def async_catalog_delete(self, key, expected_version):
        return await self.async_delete_preset(key, expected_version)

    async def async_apply_preset(self, preset_id, entry_ids, context=None):
        results = []
        for entry_id in dict.fromkeys(entry_ids):
            room = self.rooms.get(entry_id)
            try:
                if room is None:
                    raise HomeAssistantError("room_unavailable")
                await room.async_set_preset(preset_id, context=context)
                results.append(
                    {
                        "entry_id": entry_id,
                        "success": not room.errors,
                        "errors": dict(room.errors),
                    }
                )
            except (HomeAssistantError, ValueError) as err:
                results.append(
                    {"entry_id": entry_id, "success": False, "error": safe_error(err)}
                )
        return results

    async def async_configure_boiler(self, entity):
        self.invalidate_room_decisions()
        if self.boiler_entity and self.boiler_entity != entity:
            await self._async_boiler_command(False)
        if self._boiler_unsubscribe:
            self._boiler_unsubscribe()
            self._boiler_unsubscribe = None
        if self._boiler_retry_unsubscribe:
            self._boiler_retry_unsubscribe()
            self._boiler_retry_unsubscribe = None
        self.invalidate_room_decisions()
        self.boiler_entity = entity
        if entity:
            self._boiler_retry_unsubscribe = async_track_time_interval(
                self.hass, self._retry_boiler, timedelta(minutes=1)
            )
            from homeassistant.helpers.event import async_track_state_change_event

            self._boiler_unsubscribe = async_track_state_change_event(
                self.hass, [entity], self._boiler_changed
            )
        await self.async_evaluate_control()

    async def async_release_boiler(self):
        self.invalidate_room_decisions()
        if self._startup_timer is not None:
            self._startup_timer.cancel()
            self._startup_timer = None
        # Unload must not alter a switch owned by another integration.
        if self._boiler_unsubscribe:
            self._boiler_unsubscribe()
            self._boiler_unsubscribe = None
        if self._boiler_retry_unsubscribe:
            self._boiler_retry_unsubscribe()
            self._boiler_retry_unsubscribe = None
        self.boiler_entity = None
        self.boiler_error = None

    @callback
    def _finish_startup_reconciliation(self):
        self._startup_timer = None
        self._startup_reconciliation = False
        self.hass.async_create_task(self.async_evaluate_control())

    @callback
    def _retry_boiler(self, _now):
        self.hass.async_create_task(self.async_evaluate_control())

    @callback
    def _boiler_changed(self, event):
        state = event.data.get("new_state")
        # A fresh post-start report resolves the initial snapshot, including off.
        if self.hass.is_running and state is not None and state.state in ("on", "off"):
            self._startup_reconciliation = False
        self.hass.async_create_task(
            self.history.async_record(
                "observation",
                "boiler",
                {
                    "entity_id": event.data.get("entity_id"),
                    "state": state.state if state else None,
                    "decision_id": self._boiler_decision_id,
                },
                context=getattr(event, "context", None),
            )
        )
        self.hass.async_create_task(self.async_evaluate_control())

    async def _async_boiler_command(self, enabled, context=None):
        entity = self.boiler_entity
        if not entity:
            return
        state = self.hass.states.get(entity)
        wanted = "on" if enabled else "off"
        if state is None or state.state == "unavailable":
            self.boiler_error = "unavailable"
            return
        if state.state == wanted:
            self.boiler_error = None
            return
        command = (entity, wanted)
        now = monotonic()
        if (
            command == self._boiler_last_command
            and now - self._boiler_last_command_time < 5
        ):
            return
        self._boiler_last_command = command
        self._boiler_last_command_time = now
        payload = {
            "decision_id": self._boiler_decision_id,
            "entity_id": entity,
            "desired": wanted,
        }
        command_id = await self.history.async_record("command", "boiler", payload)
        try:
            await self.hass.services.async_call(
                "switch",
                "turn_" + wanted,
                {"entity_id": entity},
                blocking=True,
                **({"context": context} if context is not None else {}),
            )
        except HomeAssistantError as err:
            self.boiler_error = safe_error(err)
            await self.history.async_record(
                "command_error",
                "boiler",
                {**payload, "command_id": command_id, "error": safe_error(err)},
                context=context,
                entity_id=entity,
                name="ClearHeat",
                message=f"Boiler command failed ({wanted}): {safe_error(err)}",
            )
        else:
            self.boiler_error = None
            await self.history.async_record(
                "command_sent", "boiler", {**payload, "command_id": command_id}
            )

    async def async_evaluate_control(self, context=None):
        # This method is called with a room lock held: never acquire room locks here.
        async with self._control_lock:
            self.invalidate_room_decisions()
            if not self.hass.is_running or self.reloading_entries:
                return
            generation = self._decision_generation
            room_registry = dict(self.rooms)
            boiler_entity = self.boiler_entity
            manager_entry_id = self.manager_entry_id
            decisions = {}
            rooms = [
                r
                for r in self.rooms.values()
                if r.config.heating_control_enabled and not r._stopped
            ]
            own = {}
            for room in rooms:
                room.update_thermal()
                before = room.own_demand
                result = decide(
                    room.hvac_mode,
                    room.temperature,
                    room.target_temperature,
                    before,
                    room.config.heating_hysteresis,
                    room.effective_early_stop_delta,
                    False,
                    stopped=room.adaptive_stop_latched,
                )
                room.own_demand = result.demand
                if room._persisted != room._as_dict():
                    await room.async_flush()
                own[room.entry_id] = (result, before)
            eligible = [
                r for r in rooms if own[r.entry_id][0].heating and r.control_usable
            ]
            state = (
                self.hass.states.get(self.boiler_entity) if self.boiler_entity else None
            )
            observed_on = bool(state and state.state == "on")
            if self._startup_reconciliation:
                if self._startup_deadline is None:
                    # One existing control retry period bounds unresolved startup state.
                    self._startup_deadline = monotonic() + 60
                    self._startup_timer = asyncio.get_running_loop().call_later(
                        60, self._finish_startup_reconciliation
                    )
                if (
                    observed_on
                    or monotonic() >= self._startup_deadline
                    or not self.boiler_entity
                ):
                    self._startup_reconciliation = False
            if not self._startup_reconciliation and self._startup_timer is not None:
                self._startup_timer.cancel()
                self._startup_timer = None
            boiler_decision = (
                self.boiler_entity,
                bool(eligible),
                tuple(r.entry_id for r in eligible),
                observed_on,
            )
            if boiler_decision != self._last_boiler_decision:
                self._boiler_decision_id = await self.history.async_record(
                    "decision",
                    "boiler",
                    {"before": self._last_boiler_decision, "after": boiler_decision},
                    context=context,
                    entity_id=self.boiler_entity,
                    name="ClearHeat",
                    message=(
                        "Boiler heat requested by: "
                        + ", ".join(r.config.name for r in eligible)
                        if eligible
                        else "No boiler heat required: no independent room requests"
                    )
                    if (
                        self._last_boiler_decision is None
                        or boiler_decision[:3] != self._last_boiler_decision[:3]
                    )
                    else None,
                )
                self._last_boiler_decision = boiler_decision
            if self.boiler_entity:
                await self._async_boiler_command(bool(eligible), context=context)
            for room in rooms:
                base, before = own[room.entry_id]
                participate = (
                    room.config.opportunistic_heating
                    and observed_on
                    and room.control_usable
                )
                result = decide(
                    room.hvac_mode,
                    room.temperature,
                    room.target_temperature,
                    base.demand,
                    room.config.heating_hysteresis,
                    room.effective_early_stop_delta,
                    participate,
                    stopped=room.adaptive_stop_latched,
                )
                allowed = result.heating and room.control_usable
                reason = result.reason if room.control_usable else "control_unavailable"
                request = room in eligible
                opportunistic = allowed and reason == "opportunistic_heating"
                if (
                    not request
                    and room.config.opportunistic_heating
                    and reason == "within_hysteresis"
                    and (state is None or state.state not in ("on", "off"))
                ):
                    opportunistic = None
                decisions[room.entry_id] = (request, opportunistic)
                was_pending = room.startup_reconciliation
                room.startup_reconciliation = (
                    self._startup_reconciliation
                    and room.config.opportunistic_heating
                    and reason == "within_hysteresis"
                    and room.control_usable
                )
                if (
                    room.config.estimate_expected_heating
                    or room.config.adaptive_early_stop
                ):
                    room.thermal.transition(
                        allowed,
                        monotonic(),
                        room.temperature,
                        valid=room.control_usable
                        and not room.errors
                        and room.hvac_mode == "heat",
                    )
                details = {
                    "temperature": room.temperature,
                    "target": room.target_temperature,
                    "mode": room.hvac_mode,
                    "previous_demand": before,
                    "demand": base.demand,
                    "heating": allowed,
                    "reason": reason,
                    "hysteresis": room.config.heating_hysteresis,
                    "early_stop_delta": room.effective_early_stop_delta,
                    **room.thermal_diagnostics,
                    "opportunistic": room.config.opportunistic_heating,
                    "boiler_observed_on": observed_on,
                    "control_usable": room.control_usable,
                    "startup_reconciliation": room.startup_reconciliation,
                }
                changed = was_pending != room.startup_reconciliation or (
                    room.heating_allowed,
                    room.decision_reason,
                ) != (
                    allowed,
                    reason,
                )
                if details != room._last_decision:
                    room.decision_id = await self.history.async_record(
                        "decision",
                        room.entry_id,
                        {"before": room._last_decision, "after": details},
                        context=context,
                        entity_id=room.entity_id,
                        name=room.config.name,
                        message=(
                            {
                                "own_demand": "Independent heat request",
                                "opportunistic_heating": "Joining heat from the running boiler",
                                "stop_threshold_reached": "Heating stopped: stop threshold reached",
                                "within_hysteresis": "Waiting within hysteresis",
                                "user_off": "Heating disabled",
                                "temperature_unavailable": "Heating stopped: temperature unavailable",
                                "control_unavailable": "Heating stopped: TRV control unavailable",
                            }[reason]
                            + f"; temperature {room.temperature} C, target {room.target_temperature} C"
                        )
                        if changed
                        else None,
                    )
                    room._last_decision = details
                room.heating_allowed, room.decision_reason = allowed, reason
                if changed:
                    room.notify()
                    self.hass.async_create_task(room.async_reconcile())
            if (
                generation == self._decision_generation
                and room_registry == self.rooms
                and boiler_entity == self.boiler_entity
                and manager_entry_id == self.manager_entry_id
                and not self.reloading_entries
            ):
                self.room_decisions = decisions
            self.notify()
