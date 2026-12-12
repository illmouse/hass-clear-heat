"""Validated temperatures shared by catalog and room commands."""

import math


def validate_temperature(value):
    if isinstance(value, bool):
        raise ValueError("invalid_temperature")  # noqa: TRY004 - one public validation error
    temperature = float(value)
    if not math.isfinite(temperature) or not 5 <= temperature <= 30:
        raise ValueError("invalid_temperature")
    return temperature
