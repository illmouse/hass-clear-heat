"""Pure room decisions independent of physical TRV reports."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Decision:
    demand: bool
    heating: bool
    reason: str


def decide(
    mode,
    temperature,
    target,
    previous,
    hysteresis,
    early_stop,
    opportunistic,
    stopped=False,
):
    if mode == "off":
        return Decision(False, False, "user_off")
    if stopped:
        return Decision(False, False, "stop_threshold_reached")
    if temperature is None:
        # Preserve hysteresis memory without permitting heat without a reading.
        return Decision(previous, False, "temperature_unavailable")
    stop = target - early_stop
    demand = temperature < stop if previous else temperature <= target - hysteresis
    if demand:
        return Decision(True, True, "own_demand")
    if temperature >= stop:
        return Decision(False, False, "stop_threshold_reached")
    if opportunistic:
        return Decision(False, True, "opportunistic_heating")
    return Decision(False, False, "within_hysteresis")
