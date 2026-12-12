"""Regression coverage for native adaptive options without an HA installation."""

import ast
import math
from pathlib import Path
from types import SimpleNamespace

import pytest


def option_functions():
    source = (
        Path(__file__).parents[1] / "custom_components/clear_heat/config_flow.py"
    )
    tree = ast.parse(source.read_text())
    functions = [
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef)
        and node.name in ("_control_errors", "_normalized")
    ]
    namespace = {"math": math}
    exec(  # noqa: S102 - trusted local functions only
        compile(ast.Module(body=functions, type_ignores=[]), str(source), "exec"),
        namespace,
    )
    return namespace


@pytest.mark.parametrize(
    "control,estimate", [(False, False), (False, True), (True, False)]
)
def test_adaptive_requires_estimation_and_control(control, estimate):
    validate = option_functions()["_control_errors"]
    assert validate(
        None,
        {
            "adaptive_early_stop": True,
            "estimate_expected_heating": estimate,
            "heating_control_enabled": control,
        },
    ) == {"adaptive_early_stop": "adaptive_requires_estimation"}


def test_observation_alone_is_allowed():
    validate = option_functions()["_control_errors"]
    assert validate(None, {"estimate_expected_heating": True}) == {}


def test_adaptive_settings_round_trip():
    normalize = option_functions()["_normalized"]
    result = normalize(
        {
            "name": "Room",
            "thermostats": ["climate.room"],
            "temperature_sensor": "sensor.room",
            "estimate_expected_heating": True,
            "adaptive_early_stop": True,
            "early_stop_delta": 0.2,
        }
    )
    assert result["estimate_expected_heating"] is True
    assert result["adaptive_early_stop"] is True
    assert result["early_stop_delta"] == 0.2


def test_adaptive_still_validates_fallback_offset():
    validate = option_functions()["_control_errors"]
    assert validate(
        SimpleNamespace(),
        {
            "heating_control_enabled": True,
            "estimate_expected_heating": True,
            "adaptive_early_stop": True,
            "early_stop_delta": 0.4,
            "heating_hysteresis": 0.4,
        },
    ) == {"early_stop_delta": "invalid_thresholds"}


@pytest.mark.parametrize(
    "value", [0, 31, -1, True, None, "5", float("nan"), float("inf")]
)
def test_invalid_interval_even_without_control(value):
    assert option_functions()["_control_errors"](
        None, {"thermal_min_interval_minutes": value}
    ) == {"thermal_min_interval_minutes": "invalid_interval"}


@pytest.mark.parametrize("value", [1, 5, 15, 30])
def test_valid_interval_without_control(value):
    assert (
        option_functions()["_control_errors"](
            None, {"thermal_min_interval_minutes": value}
        )
        == {}
    )
