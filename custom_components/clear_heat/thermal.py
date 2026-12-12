"""Bounded, sample-based room trend and residual-heat estimation."""

from __future__ import annotations

import math
from collections import deque
from datetime import UTC, datetime
from statistics import median


class ThermalEstimator:
    """Learn coast-down inertia; never restore live samples or in-flight cycles."""

    def __init__(self, min_interval_minutes=5.0):
        self.min_interval_seconds = min_interval_minutes * 60
        self.last_measurement_at = None
        self.measurements = 0
        self.last_cycle_result = None
        self.last_cycle_reason = None
        self.source = None
        self.inertia_minutes = deque(maxlen=5)
        self.reset()

    def record_result(self, result, reason):
        self.last_cycle_result = result
        self.last_cycle_reason = reason

    def reset(self, reason=None):
        if reason is not None and (self.heating or self.coast is not None):
            self.record_result("interrupted", reason)
        self.samples = deque(maxlen=192)
        self.heating = False
        self.started = None
        self.coast = None
        self.trend = None
        self.expected_rise = None

    def load(self, data, source):
        self.source = source
        self.inertia_minutes.clear()
        if isinstance(data, dict) and data.get("source") == source:
            values = data.get("inertia_minutes")
            for value in values[-5:] if isinstance(values, list) else []:
                if (
                    isinstance(value, (int, float))
                    and not isinstance(value, bool)
                    and math.isfinite(value)
                    and 0 <= value <= 30
                ):
                    self.inertia_minutes.append(float(value))
        count = (
            data.get("measurements", 0)
            if isinstance(data, dict) and data.get("source") == source
            else 0
        )
        self.measurements = (
            count
            if isinstance(count, int) and not isinstance(count, bool) and count >= 0
            else 0
        )
        self.last_cycle_result = None
        matching = isinstance(data, dict) and data.get("source") == source
        self.last_measurement_at = data.get("last_measurement_at") if matching else None
        self.last_cycle_result = data.get("last_cycle_result") if matching else None
        self.last_cycle_reason = (
            data.get("last_cycle_reason", "restarted") if matching else "source_changed"
        )
        self.reset()

    def as_dict(self):
        return {
            "source": self.source,
            "inertia_minutes": list(self.inertia_minutes),
            "measurements": self.measurements,
            "last_measurement_at": self.last_measurement_at,
            "last_cycle_result": self.last_cycle_result,
            "last_cycle_reason": self.last_cycle_reason,
        }

    def observe(self, now, temperature, source, *, fresh=True):
        if source != self.source:
            self.source = source
            self.inertia_minutes.clear()
            self.last_measurement_at = None
            self.measurements = 0
            self.reset("source_changed")
        if temperature is None or not math.isfinite(temperature):
            self.reset("invalid_temperature")
            return
        # Supported quantized sensors can report only every 18-20 minutes.
        # Allow a missing report and retain a full 90-minute phase window.
        if self.samples and (
            now < self.samples[-1][0] or now - self.samples[-1][0] > 3600
        ):
            self.reset("clock_reset" if now < self.samples[-1][0] else "sensor_gap")
        if fresh and (not self.samples or now - self.samples[-1][0] >= 30):
            self.samples.append((now, temperature))
            self.measurements += 1
            self.last_measurement_at = datetime.now(UTC).isoformat()
            while self.samples and now - self.samples[0][0] > 5400:
                self.samples.popleft()
            self._observe_coast(now, temperature)
        self.trend = self._trend()
        self.expected_rise = (
            max(0.0, self.trend) * median(self.inertia_minutes) / 60
            if self.trend is not None and len(self.inertia_minutes) >= 2
            else None
        )

    def _trend(self):
        if (
            len(self.samples) < 2
            or self.samples[-1][0] - self.samples[0][0] < self.min_interval_seconds
        ):
            return None
        # Theil-Sen resists isolated spikes; long pairs span quantized plateaus.
        slopes = [
            (right[1] - left[1]) * 3600 / (right[0] - left[0])
            for index, left in enumerate(self.samples)
            for right in list(self.samples)[index + 1 :]
            if right[0] - left[0] >= self.min_interval_seconds
        ]
        return max(-6.0, min(6.0, median(slopes))) if slopes else None

    def _observe_coast(self, now, temperature):
        if self.coast is None:
            return
        coast = self.coast
        coast["count"] += 1
        if temperature > coast["peak"]:
            coast["peak"] = temperature
            coast["peak_at"] = now
        if now - coast["stop_at"] > 5400:
            self.record_result("rejected", "coast_timeout")
            self.coast = None
        elif (
            coast["count"] >= 2
            and now - coast["stop_at"] >= 300
            and now - coast["peak_at"] >= 180
            and temperature <= coast["peak"] - 0.05
        ):
            rise = coast["peak"] - coast["stop_temperature"]
            inertia = rise / coast["slope"] * 60
            if 0 <= rise <= 2 and 0 <= inertia <= 30:
                self.inertia_minutes.append(inertia)
                self.record_result("accepted", "completed")
            else:
                self.record_result(
                    "rejected",
                    "rise_out_of_range"
                    if not 0 <= rise <= 2
                    else "inertia_out_of_range",
                )
            self.coast = None

    def transition(self, heating, now, temperature, *, valid=True):
        """Track requested heat only while temperature and actuators are usable."""
        if not valid or temperature is None:
            self.reset("control_unavailable" if not valid else "invalid_temperature")
            return
        if heating == self.heating:
            return
        if heating:
            if self.coast is not None:
                self.record_result("interrupted", "restarted_heating")
            self.started = now
            self.coast = None
        elif (
            self.started is not None
            and now - self.started >= 300
            and self.trend is not None
            and self.trend >= 0.05
        ):
            self.coast = {
                "stop_at": now,
                "stop_temperature": temperature,
                "peak": temperature,
                "peak_at": now,
                "slope": self.trend,
                "count": 0,
            }
        else:
            reason = (
                "short_heating"
                if self.started is None or now - self.started < 300
                else "insufficient_points"
                if len(self.samples) < 2
                else "insufficient_span"
                if self.trend is None
                else "non_positive_trend"
            )
            self.record_result("rejected", reason)
        # Keep the boundary reading, but never mix cooling and heating slopes.
        # The stop slope has already been saved independently in coast.
        latest = self.samples[-1] if self.samples else None
        self.samples.clear()
        if latest is not None and 0 <= now - latest[0] <= 60:
            self.samples.append(latest)
        self.trend = None
        self.expected_rise = None
        self.heating = heating

    def diagnostics(self, temperature):
        return {
            "thermal_measurements": self.measurements,
            "thermal_last_measurement_at": self.last_measurement_at,
            "thermal_learning_status": (
                "collecting_heating"
                if self.heating
                else "waiting_for_cooldown"
                if self.coast is not None
                and self.coast["peak"] > self.coast["stop_temperature"]
                else "waiting_for_peak"
                if self.coast is not None
                else "idle"
            ),
            "thermal_last_cycle_result": self.last_cycle_result,
            "thermal_last_cycle_reason": self.last_cycle_reason,
            "thermal_trend_quality": "insufficient"
            if self.trend is None
            else "two_point"
            if len(self.samples) == 2
            else "multi_point",
            "thermal_min_interval_minutes": self.min_interval_seconds / 60,
            "temperature_trend": self.trend,
            "expected_heating_rise": self.expected_rise,
            "expected_temperature": (
                temperature + self.expected_rise
                if temperature is not None and self.expected_rise is not None
                else None
            ),
            "learned_inertia_minutes": (
                median(self.inertia_minutes) if self.inertia_minutes else None
            ),
            "learned_heating_cycles": len(self.inertia_minutes),
            "thermal_sample_count": len(self.samples),
        }
