"""Weekly half-open interval comparisons for native HA schedules."""

from datetime import time
from itertools import combinations

WEEKDAYS = (
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
)


def seconds(value):
    """Accept HA times and serialized 24:00 end boundaries."""
    if value == time.max or str(value) == "23:59:59.999999":
        return 86400
    if hasattr(value, "hour"):
        return (
            value.hour * 3600
            + value.minute * 60
            + value.second
            + value.microsecond / 1000000
        )
    parts = str(value).split(":")
    if len(parts) not in (2, 3):
        raise ValueError("invalid_schedule_time")
    hour, minute = int(parts[0]), int(parts[1])
    second = float(parts[2]) if len(parts) == 3 else 0
    if not (0 <= hour <= 24 and 0 <= minute < 60 and 0 <= second < 60):
        raise ValueError("invalid_schedule_time")
    if hour == 24 and (minute or second):
        raise ValueError("invalid_schedule_time")
    return hour * 3600 + minute * 60 + second


def weekly_intervals(schedule):
    """Return validated local-wall-clock intervals, not UTC timestamps."""
    intervals = []
    for day, name in enumerate(WEEKDAYS):
        for block in schedule.get(name, []):
            start, end = seconds(block["from"]), seconds(block["to"])
            if not 0 <= start < end <= 86400:
                raise ValueError("invalid_schedule_interval")
            intervals.append((day, start, end))
    return intervals


def find_conflicts(bindings, definitions):
    """Report every overlap; adjacent end/start boundaries are allowed."""
    enabled = [item for item in bindings if item["enabled"]]
    conflicts = []
    for first, second in combinations(enabled, 2):
        left = definitions.get(first["schedule_entity"])
        right = definitions.get(second["schedule_entity"])
        if left is None or right is None:
            continue
        for day, start, end in weekly_intervals(left):
            for other_day, other_start, other_end in weekly_intervals(right):
                if day == other_day and max(start, other_start) < min(end, other_end):
                    conflicts.append(
                        {
                            "first": first["id"],
                            "second": second["id"],
                            "day": WEEKDAYS[day],
                            "from": max(start, other_start),
                            "to": min(end, other_end),
                        }
                    )
    return conflicts
