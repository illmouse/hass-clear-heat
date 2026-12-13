"""Autonomous room runtime and TRV reconciliation."""

from __future__ import annotations

import asyncio
import math
from copy import deepcopy
from dataclasses import dataclass
from datetime import timedelta
from time import monotonic

from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store

from .const import (
    CONF_OPENING_SENSORS,
    CONF_ROOM_ID,
    CONF_ROOM_NAME,
    CONF_TEMPERATURE_INPUT,
    CONF_TEMPERATURE_SENSOR,
    CONF_THERMOSTATS,
    DOMAIN,
)
from .errors import safe_error
from .models import validate_temperature
from .thermal import ThermalEstimator


@dataclass(slots=True)
class RoomConfig:
    """The bindings of one room thermostat."""

    room_id: str
    name: str
    thermostats: list[str]
    temperature_sensor: str | None
    opening_sensors: list[str]
    temperature_input: str | None = None
    temperature_inputs: list[str] | None = None

    heating_control_enabled: bool = False
    heating_hysteresis: float = 0.4
    early_stop_delta: float = 0.0
    estimate_expected_heating: bool = False
    adaptive_early_stop: bool = False
    thermal_min_interval_minutes: float = 5.0
    opportunistic_heating: bool = False
    working_opening: float = 100.0
    physical_accuracy: float = -0.2
    thermostat_controls: dict | None = None

    @property
    def inputs(self) -> list[str]:
        """Return the configured inputs, including legacy configurations."""
        if self.temperature_inputs is not None:
            return self.temperature_inputs
        return [self.temperature_input] if self.temperature_input else []

    def as_dict(self) -> dict:
        """Return the stored representation."""
        return {
            CONF_ROOM_ID: self.room_id,
            CONF_ROOM_NAME: self.name,
            CONF_THERMOSTATS: list(self.thermostats),
            CONF_TEMPERATURE_SENSOR: self.temperature_sensor,
            CONF_OPENING_SENSORS: list(self.opening_sensors),
            CONF_TEMPERATURE_INPUT: self.temperature_input,
            "temperature_inputs": self.inputs,
            **{
                key: getattr(self, key)
                for key in (
                    "heating_control_enabled",
                    "heating_hysteresis",
                    "early_stop_delta",
                    "estimate_expected_heating",
                    "adaptive_early_stop",
                    "thermal_min_interval_minutes",
                    "opportunistic_heating",
                    "working_opening",
                    "physical_accuracy",
                    "thermostat_controls",
                )
            },
        }

    @classmethod
    def from_dict(cls, data: dict) -> RoomConfig:
        """Build a room configuration from stored data."""
        thermostats = data.get(CONF_THERMOSTATS) or []
        if isinstance(thermostats, str):
            thermostats = [thermostats]
        return cls(
            room_id=data[CONF_ROOM_ID],
            name=data.get(CONF_ROOM_NAME) or data[CONF_ROOM_ID],
            thermostats=list(thermostats),
            temperature_sensor=data.get(CONF_TEMPERATURE_SENSOR),
            opening_sensors=list(data.get(CONF_OPENING_SENSORS) or []),
            temperature_input=data.get(CONF_TEMPERATURE_INPUT),
            temperature_inputs=data.get("temperature_inputs"),
            **{
                key: data[key]
                for key in (
                    "heating_control_enabled",
                    "heating_hysteresis",
                    "early_stop_delta",
                    "estimate_expected_heating",
                    "adaptive_early_stop",
                    "thermal_min_interval_minutes",
                    "opportunistic_heating",
                    "working_opening",
                    "physical_accuracy",
                    "thermostat_controls",
                )
                if key in data
            },
        )


class ControlUnavailable(HomeAssistantError):
    """A control state is temporarily unavailable."""


class RoomController:
    """One room, one store, with a cached copy of the preset catalog."""

    def __init__(self, hass, entry, coordinator):
        self.hass = hass
        self.entry_id = entry.entry_id
        self.config = RoomConfig.from_dict(
            {**entry.data, **entry.options, CONF_ROOM_ID: entry.entry_id}
        )
        self.coordinator = coordinator
        self.thermal = ThermalEstimator(self.config.thermal_min_interval_minutes)
        self._thermal_state = None
        self.adaptive_stop_latched = False
        self._adaptive_target = None
        self.effective_early_stop_delta = self.config.early_stop_delta
        self.own_demand = False
        self.heating_allowed = False
        self.startup_reconciliation = False
        self._startup_bindings_pending = not hass.is_running or getattr(
            coordinator, "_startup_reconciliation", False
        )
        self._startup_bindings_deadline = None
        self._startup_bindings_timer = None
        self.decision_reason = "initializing"
        self.decision_id = None
        self._last_decision = None
        self._last_applied_heating = None
        self.entity_id = None
        self.climate = None
        self.hvac_mode = "off"
        self.target_temperature = 18.0
        self.manual_temperature = 18.0
        self.preset_id = "none"
        self.schedule_restore = None
        self.schedule_selection = None
        self.presets = {}
        self.catalog_revision = -1
        self.errors = {}
        self._last_activity_errors = {}
        self.command_status = "idle"
        self.last_forwarded = {}
        self._store = Store(hass, 1, f"{DOMAIN}.room.{entry.entry_id}")
        self._lock = asyncio.Lock()
        self._listeners = []
        self._unsubscribers = []
        self._stopped = False
        self._persisted = None

    async def async_load(self):
        data = await self._store.async_load() or {}
        self.hvac_mode = data.get("hvac_mode", "off")
        if self.hvac_mode not in ("heat", "off"):
            self.hvac_mode = "off"
        self.target_temperature = validate_temperature(
            data.get("target_temperature", 18)
        )
        self.manual_temperature = validate_temperature(
            data.get("manual_temperature", self.target_temperature)
        )
        self.own_demand = bool(data.get("own_demand", False))
        self.thermal.load(data.get("thermal"), self.config.temperature_sensor)
        self.adaptive_stop_latched = bool(data.get("adaptive_stop_latched", False))
        self._adaptive_target = data.get("adaptive_target")
        self.preset_id = data.get("preset_id", "none")
        self.schedule_restore = deepcopy(data.get("schedule_restore"))
        self.schedule_selection = data.get("schedule_selection")
        self.presets = data.get("catalog", {})
        self.catalog_revision = data.get("catalog_revision", -1)
        self._persisted = self._as_dict()
        if self.coordinator.manager_entry_id is not None:
            await self.async_update_catalog(
                self.coordinator.presets, self.coordinator.revision, reconcile=False
            )
        elif self.preset_id != "none" and self.preset_id not in self.presets:
            self.preset_id = "none"

    def _as_dict(self):
        return {
            "own_demand": self.own_demand,
            "thermal": self.thermal.as_dict(),
            "thermal_prediction": self.thermal_diagnostics,
            "adaptive_stop_latched": self.adaptive_stop_latched,
            "adaptive_target": self._adaptive_target,
            "hvac_mode": self.hvac_mode,
            "target_temperature": self.target_temperature,
            "manual_temperature": self.manual_temperature,
            "preset_id": self.preset_id,
            "schedule_restore": deepcopy(self.schedule_restore),
            "schedule_selection": self.schedule_selection,
            "catalog": deepcopy(self.presets),
            "catalog_revision": self.catalog_revision,
        }

    @property
    def thermal_diagnostics(self):
        """Shared snapshot/climate attributes; trend is in degrees C per hour."""
        enabled = (
            self.config.estimate_expected_heating or self.config.adaptive_early_stop
        )
        return {
            "estimate_expected_heating": self.config.estimate_expected_heating,
            "adaptive_early_stop": self.config.adaptive_early_stop,
            **self.thermal.diagnostics(self.temperature if enabled else None),
            **(
                {"thermal_learning_status": "disabled"}
                if not enabled
                else {"thermal_learning_status": "unavailable"}
                if self.hvac_mode != "heat"
                or self.temperature is None
                or (
                    not self.control_usable or self.errors
                    if self.config.heating_control_enabled
                    else not self.available
                )
                else {}
            ),
            "effective_early_stop_delta": self.effective_early_stop_delta,
            "stop_temperature": self.target_temperature
            - self.effective_early_stop_delta,
            "adaptive_stop_latched": self.adaptive_stop_latched,
        }

    def update_thermal(self, now=None):
        """Observe only new reports, never fabricate readings on retries."""
        now = monotonic() if now is None else now
        enabled = (
            self.config.estimate_expected_heating or self.config.adaptive_early_stop
        )
        state = self.hass.states.get(self.config.temperature_sensor)
        # Attribute-only changes are not temperature readings. An unchanged
        # value is eligible only with an explicit, new sensor report timestamp.
        report = (
            self.config.temperature_sensor,
            self.temperature,
            getattr(state, "last_changed", None),
            getattr(state, "last_reported", None),
            dict(state.attributes) if state is not None else {},
        )
        previous = self._thermal_state
        fresh = previous is None or report[:3] != previous[:3]
        if previous is not None and report[3] is not None:
            fresh = fresh or (report[3] != previous[3] and report[4] == previous[4])
        # Reject the phase before observe() can finalize and persist a coast.
        valid = self.hvac_mode == "heat" and (
            self.control_usable and not self.errors
            if self.config.heating_control_enabled
            else self.available
        )
        if enabled and valid:
            self.thermal.observe(
                now,
                self.temperature,
                self.config.temperature_sensor,
                fresh=fresh,
            )
        else:
            self.thermal.reset(
                "collection_disabled"
                if not enabled
                else "mode_off"
                if self.hvac_mode != "heat"
                else "control_unavailable"
            )
        self._thermal_state = report
        delta = self.config.early_stop_delta
        if self.config.adaptive_early_stop:
            if self.thermal.expected_rise is not None:
                delta = self.thermal.expected_rise
            delta = max(0.0, min(delta, self.config.heating_hysteresis * 0.95))
            if self.target_temperature != self._adaptive_target or (
                self.temperature is not None
                and self.temperature
                <= self.target_temperature - self.config.heating_hysteresis
            ):
                self.adaptive_stop_latched = False
            self._adaptive_target = self.target_temperature
            if (
                self.temperature is not None
                and self.temperature >= self.target_temperature - delta
            ):
                self.adaptive_stop_latched = True
        else:
            self.adaptive_stop_latched = False
        self.effective_early_stop_delta = delta
        return now

    async def async_flush(self):
        data = self._as_dict()
        try:
            await self._store.async_save(data)
        except Exception:
            previous = self._persisted
            if previous:
                self.own_demand = previous.get("own_demand", False)
                self.hvac_mode = previous["hvac_mode"]
                self.target_temperature = previous["target_temperature"]
                self.manual_temperature = previous["manual_temperature"]
                self.preset_id = previous["preset_id"]
                self.schedule_restore = deepcopy(previous.get("schedule_restore"))
                self.schedule_selection = previous.get("schedule_selection")
                self.presets = deepcopy(previous["catalog"])
                self.catalog_revision = previous["catalog_revision"]
                self.thermal.load(
                    previous.get("thermal"), self.config.temperature_sensor
                )
                self._thermal_state = None
                self.adaptive_stop_latched = previous.get(
                    "adaptive_stop_latched", False
                )
                self._adaptive_target = previous.get("adaptive_target")
            raise
        self._persisted = data

    def async_add_listener(self, listener):
        self._listeners.append(listener)
        return lambda: (
            self._listeners.remove(listener) if listener in self._listeners else None
        )

    def notify(self):
        for listener in tuple(self._listeners):
            listener()
        self.coordinator.notify()

    @property
    def temperature(self):
        return self._temperature(self.hass.states.get(self.config.temperature_sensor))

    @staticmethod
    def _temperature(state):
        if state is None or state.state in ("unknown", "unavailable"):
            return None
        try:
            value = float(state.state)
            unit = state.attributes.get("unit_of_measurement")
            if unit == "°F":
                value = (value - 32) * 5 / 9
            elif unit != "°C":
                return None
            return value if math.isfinite(value) else None
        except (ValueError, TypeError):
            return None

    @property
    def available(self):
        return any(
            self._available(self.hass.states.get(entity))
            for entity in self.config.thermostats
        )

    @staticmethod
    def _available(state):
        return state is not None and state.state not in ("unknown", "unavailable")

    @property
    def control_usable(self):
        controls = self.config.thermostat_controls or {}
        if not self.config.thermostats:
            return False
        for entity in self.config.thermostats:
            if not self._available(self.hass.states.get(entity)):
                return False
            opening = controls.get(entity, {}).get("opening_entity")
            state = self.hass.states.get(opening) if opening else None
            if not self._available(state):
                return False
            try:
                current = float(state.state)
                minimum = float(state.attributes["min"])
                maximum = float(state.attributes["max"])
                step = float(state.attributes.get("step", 1))
                if (
                    not math.isfinite(step)
                    or step <= 0
                    or not math.isfinite(current)
                    or not minimum <= 0 < self.config.working_opening <= maximum
                ):
                    return False
            except (KeyError, ValueError, TypeError):
                return False
            accuracy = controls.get(entity, {}).get("accuracy_entity")
            if accuracy:
                state = self.hass.states.get(accuracy)
                if not self._available(state):
                    return False
                try:
                    current = float(state.state)
                    minimum = float(state.attributes["min"])
                    maximum = float(state.attributes["max"])
                    if (
                        not math.isfinite(current)
                        or not minimum <= self.config.physical_accuracy <= maximum
                    ):
                        return False
                except (KeyError, ValueError, TypeError):
                    return False
        return True

    @property
    def hvac_action(self):
        if self.hvac_mode == "off":
            return "off"
        if self.config.heating_control_enabled:
            return "heating" if self.heating_allowed else "idle"
        states = [self.hass.states.get(entity) for entity in self.config.thermostats]
        actions = [
            state.attributes.get("hvac_action")
            for state in states
            if self._available(state)
        ]
        if "heating" in actions:
            return "heating"
        return (
            "idle"
            if actions and all(action in ("idle", "off") for action in actions)
            else None
        )

    def preset_options(self):
        return [
            "none",
            *[
                key
                for key, preset in self.presets.items()
                if self.entry_id in preset["temperatures"]
            ],
        ]

    def snapshot(self):
        return {
            "entry_id": self.entry_id,
            "name": self.config.name,
            "entity_id": self.entity_id,
            "temperature": self.temperature,
            "target_temperature": self.target_temperature,
            "hvac_mode": self.hvac_mode,
            "hvac_action": self.hvac_action,
            "preset_mode": self.preset_id,
            "available": self.available,
            "errors": dict(self.errors),
            "command_status": self.command_status,
            "heating_control_enabled": self.config.heating_control_enabled,
            "own_demand": self.own_demand,
            "participation": self.decision_reason,
            "heating_allowed": self.heating_allowed,
            "decision_id": self.decision_id,
            **self.thermal_diagnostics,
            "physical_actions": {
                entity: (
                    self.hass.states.get(entity).attributes.get("hvac_action")
                    if self._available(self.hass.states.get(entity))
                    else None
                )
                for entity in self.config.thermostats
            },
        }

    async def async_snapshot(self):
        return self.snapshot()

    async def async_update_catalog(self, presets, revision, reconcile=True):
        async with self._lock:
            if self._stopped:
                return
            self.presets = deepcopy(presets)
            self.catalog_revision = revision
            if self.preset_id != "none":
                preset = self.presets.get(self.preset_id)
                if preset is None or self.entry_id not in preset["temperatures"]:
                    self.preset_id = "none"
                    self.target_temperature = self.manual_temperature
                else:
                    self.target_temperature = preset["temperatures"][self.entry_id]
            await self.async_flush()
            if reconcile:
                await self._async_reconcile()
            self.notify()

    async def async_set_preset(
        self, preset_id, context=None, *, guard=None, scheduled=False
    ):
        async with self._lock:
            if self._stopped:
                raise HomeAssistantError("room_unavailable")
            if guard is not None and not guard():
                raise HomeAssistantError("schedule_changed")
            previous = {
                "preset_id": self.preset_id,
                "target_temperature": self.target_temperature,
                "manual_temperature": self.manual_temperature,
            }
            if preset_id == "none":
                self.target_temperature = self.manual_temperature
            else:
                preset = self.presets.get(preset_id)
                if preset is None or self.entry_id not in preset["temperatures"]:
                    raise HomeAssistantError("preset_temperature_missing")
                if self.preset_id == "none":
                    self.manual_temperature = self.target_temperature
                self.target_temperature = preset["temperatures"][self.entry_id]
            self.preset_id = preset_id
            capture_baseline = bool(scheduled) and self.schedule_restore is None
            if scheduled:
                if self.schedule_restore is None:
                    self.schedule_restore = previous
                self.schedule_selection = scheduled
            else:
                self.schedule_restore = None
            await self.async_flush()
            await self._async_reconcile(context=context)
            if capture_baseline:
                baseline_name = self.presets.get(previous["preset_id"], {}).get(
                    "name", previous["preset_id"]
                )
                await self.coordinator.history.async_record(
                    "schedule_baseline",
                    self.entry_id,
                    previous,
                    entity_id=self.entity_id,
                    message=f"Перед расписанием сохранены пресет «{baseline_name}» и уставка {previous['target_temperature']:g} °C для последующего возврата.",
                )
            self.notify()

    async def async_adopt_schedule(self, selection, guard):
        """Migrate an application marker without changing desired settings."""
        async with self._lock:
            if self._stopped or not guard():
                raise HomeAssistantError("schedule_changed")
            if self.schedule_selection != selection:
                self.schedule_selection = selection
                await self.async_flush()

    async def async_restore_schedule(self, guard):
        async with self._lock:
            if self._stopped or not guard():
                raise HomeAssistantError("schedule_changed")
            previous = self.schedule_restore
            if previous is None:
                if self.schedule_selection is not None:
                    self.schedule_selection = None
                    await self.async_flush()
                return
            preset_id = previous["preset_id"]
            preset = self.presets.get(preset_id)
            if preset_id != "none" and (
                preset is None or self.entry_id not in preset["temperatures"]
            ):
                preset_id = "none"
            self.preset_id = preset_id
            self.target_temperature = previous["target_temperature"]
            self.manual_temperature = previous["manual_temperature"]
            self.schedule_selection = None
            self.schedule_restore = None
            await self.async_flush()
            await self._async_reconcile()
            preset_name = self.presets.get(preset_id, {}).get("name", preset_id)
            await self.coordinator.history.async_record(
                "schedule_restore",
                self.entry_id,
                previous,
                entity_id=self.entity_id,
                message=f"Расписание завершено или приостановлено: восстановлены пресет «{preset_name}» и уставка {self.target_temperature:g} °C.",
            )
            self.notify()

    async def async_set_temperature(
        self, temperature=None, hvac_mode=None, context=None
    ):
        if hvac_mode is not None and hvac_mode not in ("heat", "off"):
            raise HomeAssistantError("unsupported_hvac_mode")
        value = validate_temperature(temperature) if temperature is not None else None
        async with self._lock:
            if self._stopped:
                raise HomeAssistantError("room_unavailable")
            if hvac_mode is not None:
                self.hvac_mode = hvac_mode
            if value is not None:
                self.schedule_restore = None
                # Match Generic Thermostat: a matching preset remains selected.
                match = next(
                    (
                        key
                        for key, preset in self.presets.items()
                        if preset["temperatures"].get(self.entry_id) == value
                    ),
                    "none",
                )
                if match == "none":
                    self.manual_temperature = value
                elif self.preset_id == "none":
                    self.manual_temperature = self.target_temperature
                self.preset_id = match
                self.target_temperature = value
            await self.async_flush()
            await self._async_reconcile(context=context)
            self.notify()

    def async_start(self):
        tracked = [
            *self.config.thermostats,
            *self.config.inputs,
            *self.config.opening_sensors,
        ]
        for binding in (self.config.thermostat_controls or {}).values():
            tracked.extend(value for value in binding.values() if value)
        if self.config.temperature_sensor:
            tracked.append(self.config.temperature_sensor)
        if tracked:
            self._unsubscribers.append(
                async_track_state_change_event(self.hass, tracked, self._changed)
            )
        self._unsubscribers.append(
            async_track_time_interval(self.hass, self._retry, timedelta(minutes=1))
        )
        self.hass.async_create_task(self.async_reconcile())

    def async_stop(self):
        self._stopped = True
        if self._startup_bindings_timer is not None:
            self._startup_bindings_timer.cancel()
            self._startup_bindings_timer = None
        for unsubscribe in self._unsubscribers:
            unsubscribe()
        self._unsubscribers.clear()

    @callback
    def _changed(self, event):
        if self.config.heating_control_enabled:
            state = event.data.get("new_state")
            self.hass.async_create_task(
                self.coordinator.history.async_record(
                    "observation",
                    self.entry_id,
                    {
                        "entity_id": event.data["entity_id"],
                        "state": state.state if state else None,
                        "attributes": dict(state.attributes) if state else {},
                        "decision_id": self.decision_id,
                    },
                    context=getattr(event, "context", None),
                )
            )
        self.notify()
        # Reconcile on recovery and input/sensor changes; ordinary TRV reports
        # are observed without fighting their in-flight state updates.
        old = event.data.get("old_state")
        if (
            event.data["entity_id"] not in self.config.thermostats
            or not self._available(old)
            or (
                self.config.heating_control_enabled
                and not self._available(event.data.get("new_state"))
            )
        ):
            self.hass.async_create_task(self.async_reconcile())

    @callback
    def _retry(self, _now):
        self.hass.async_create_task(self.async_reconcile())

    async def async_reconcile(self):
        if (
            self.coordinator.manager_entry_id is not None
            and self.catalog_revision != self.coordinator.revision
        ):
            await self.async_update_catalog(
                self.coordinator.presets, self.coordinator.revision
            )
            return
        async with self._lock:
            if not self._stopped:
                await self._async_reconcile()
                self.notify()

    async def _async_reconcile(self, context=None):
        if self._stopped:
            return
        if self.config.heating_control_enabled and (
            not self.hass.is_running or self.coordinator.reloading_entries
        ):
            return
        if self.config.heating_control_enabled:
            await self.coordinator.async_evaluate_control(context=context)
        if (
            not self.config.heating_control_enabled
            and self.config.estimate_expected_heating
        ):
            self.update_thermal()
            self.thermal.transition(
                self.hvac_action == "heating",
                monotonic(),
                self.temperature,
                valid=self.available and self.hvac_mode == "heat",
            )
            if self._as_dict() != self._persisted:
                await self.async_flush()
        self.command_status = "pending"
        self.errors = {}
        if self._startup_bindings_pending and self._startup_bindings_deadline is None:
            self._startup_bindings_deadline = monotonic() + 60
            self._startup_bindings_timer = asyncio.get_running_loop().call_later(
                60, self._retry, None
            )
        waiting_for_bindings = (
            self.config.heating_control_enabled
            and self._startup_bindings_pending
            and monotonic() < self._startup_bindings_deadline
            and self.hvac_mode == "heat"
            and self.temperature is not None
            and self.own_demand
        )
        if waiting_for_bindings:
            controls = self.config.thermostat_controls or {}
            bindings = list(self.config.thermostats)
            for entity in self.config.thermostats:
                control = controls.get(entity, {})
                bindings.extend(
                    value
                    for value in (
                        control.get("opening_entity"),
                        control.get("accuracy_entity"),
                    )
                    if value
                )
            if any(
                not self._available(self.hass.states.get(entity)) for entity in bindings
            ):
                return
        for entity in self.config.thermostats:
            state = self.hass.states.get(entity)
            if not self._available(state):
                self.errors[entity] = "unavailable"
                continue
            try:
                if self.hvac_mode == "off" and state.state != "off":
                    await self._async_call(
                        "climate",
                        "set_hvac_mode",
                        {"entity_id": entity, "hvac_mode": "off"},
                    )
                if self.config.heating_control_enabled:
                    controls = (self.config.thermostat_controls or {}).get(entity, {})
                    opening = controls.get("opening_entity")
                    if not opening:
                        raise HomeAssistantError("opening_binding_missing")
                    # Preserve the physical opening while startup relay state is unresolved.
                    if not self.startup_reconciliation:
                        await self._async_control_number(
                            opening,
                            self.config.working_opening if self.heating_allowed else 0,
                        )
                    if controls.get("accuracy_entity"):
                        await self._async_control_number(
                            controls["accuracy_entity"], self.config.physical_accuracy
                        )
                # Never send a target while off: some TRVs turn on implicitly.
                if self.hvac_mode != "off" and state.state != self.hvac_mode:
                    await self._async_call(
                        "climate",
                        "set_hvac_mode",
                        {"entity_id": entity, "hvac_mode": self.hvac_mode},
                        blocking=True,
                    )
                if self.hvac_mode == "heat":
                    target = self.target_temperature
                    if self.hass.config.units.temperature_unit == "°F":
                        target = target * 9 / 5 + 32
                    if state.attributes.get("temperature") != target:
                        await self._async_call(
                            "climate",
                            "set_temperature",
                            {"entity_id": entity, "temperature": target},
                            blocking=True,
                        )
            except (HomeAssistantError, ValueError, TypeError) as err:
                if waiting_for_bindings and isinstance(err, ControlUnavailable):
                    await self.coordinator.async_evaluate_control(context=context)
                    if (
                        monotonic() < self._startup_bindings_deadline
                        and self.hvac_mode == "heat"
                        and self.temperature is not None
                        and self.own_demand
                    ):
                        return
                self.errors[entity] = safe_error(err)
                if self.config.heating_control_enabled:
                    try:
                        await self._async_call(
                            "climate",
                            "set_hvac_mode",
                            {"entity_id": entity, "hvac_mode": "off"},
                        )
                    except HomeAssistantError as stop_error:
                        self.errors[entity] += (
                            f"; stop_failed: {safe_error(stop_error)}"
                        )
        self._startup_bindings_pending = False
        if self._startup_bindings_timer is not None:
            self._startup_bindings_timer.cancel()
            self._startup_bindings_timer = None
        await self._async_forward_temperature()
        if not self.startup_reconciliation:
            self._last_applied_heating = self.heating_allowed
        self.command_status = (
            "error"
            if self.errors
            else ("pending" if self.startup_reconciliation else "sent")
        )
        if self.errors != self._last_activity_errors:
            await self.coordinator.history.async_record(
                "control_error" if self.errors else "control_recovered",
                self.entry_id,
                dict(self.errors),
                context=context,
                entity_id=self.entity_id,
                name=self.config.name,
                message=("Control error: " + str(self.errors))
                if self.errors
                else "Control recovered",
            )
            self._last_activity_errors = dict(self.errors)

    async def _async_call(self, domain, service, data, blocking=True):
        if not self.config.heating_control_enabled:
            return await self.hass.services.async_call(
                domain, service, data, blocking=blocking
            )
        history = self.coordinator.history
        payload = {
            "decision_id": self.decision_id,
            "domain": domain,
            "service": service,
            "data": data,
        }
        command_id = await history.async_record("command", self.entry_id, payload)
        try:
            await self.hass.services.async_call(
                domain, service, data, blocking=blocking
            )
        except Exception as err:
            await history.async_record(
                "command_error",
                self.entry_id,
                {"command_id": command_id, **payload, "error": safe_error(err)},
            )
            raise
        await history.async_record(
            "command_sent", self.entry_id, {"command_id": command_id, **payload}
        )

    async def _async_control_number(self, entity, value):
        state = self.hass.states.get(entity)
        if not self._available(state):
            raise ControlUnavailable(f"control_unavailable: {entity}")
        minimum = float(state.attributes.get("min", -math.inf))
        maximum = float(state.attributes.get("max", math.inf))
        step = float(state.attributes.get("step", 1))
        if (
            not math.isfinite(value)
            or not math.isfinite(step)
            or not minimum <= value <= maximum
            or step <= 0
        ):
            raise HomeAssistantError(f"control_out_of_range: {entity}")
        if abs(float(state.state) - value) < step / 2:
            return
        await self._async_call(
            "number", "set_value", {"entity_id": entity, "value": value}
        )

    async def _async_forward_temperature(self):
        value = self.temperature
        if value is None:
            return
        for entity in self.config.inputs:
            state = self.hass.states.get(entity)
            if not self._available(state):
                self.errors[entity] = "unavailable"
                continue
            try:
                await self._async_set_temperature_input(entity, state, value)
            except (HomeAssistantError, ValueError, TypeError) as err:
                self.errors[entity] = safe_error(err)

    async def _async_set_temperature_input(self, entity, state, value):
        unit = state.attributes.get("unit_of_measurement")
        if unit == "°F":
            value = value * 9 / 5 + 32
        elif unit != "°C":
            raise ValueError("unsupported_temperature_unit")
        minimum = float(state.attributes.get("min", -math.inf))
        maximum = float(state.attributes.get("max", math.inf))
        step = float(state.attributes.get("step") or 0.01)
        if not math.isfinite(step) or step <= 0 or not minimum <= value <= maximum:
            raise ValueError("temperature_out_of_range")
        origin = minimum if math.isfinite(minimum) else 0
        value = round(origin + round((value - origin) / step) * step, 6)
        if not minimum <= value <= maximum:
            raise ValueError("temperature_out_of_range")
        try:
            if abs(float(state.state) - value) < step / 2:
                return
        except (ValueError, TypeError):
            pass
        await self._async_call(
            "number", "set_value", {"entity_id": entity, "value": value}, blocking=True
        )
        self.last_forwarded[entity] = self.temperature
