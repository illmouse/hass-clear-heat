"""Native configuration forms must explain every displayed option."""

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1] / "custom_components/clear_heat"
ROOM_FIELDS = {
    "name",
    "thermostats",
    "temperature_sensor",
    "temperature_inputs",
    "opening_sensors",
    "heating_control_enabled",
    "opportunistic_heating",
    "heating_hysteresis",
    "early_stop_delta",
    "estimate_expected_heating",
    "adaptive_early_stop",
    "thermal_min_interval_minutes",
    "working_opening",
    "physical_accuracy",
    "thermostat_controls",
}
MANAGER_FIELDS = {"boiler_entity"}
BASIC_FIELDS = {
    "name",
    "thermostats",
    "temperature_sensor",
    "temperature_inputs",
    "opening_sensors",
}


@pytest.mark.parametrize(
    "filename", ["strings.json", "translations/en.json", "translations/ru.json"]
)
def test_native_form_help_covers_every_field(filename):
    document = json.loads((ROOT / filename).read_text())
    for section, step, expected in (
        ("config", "room", ROOM_FIELDS),
        ("config", "manager", MANAGER_FIELDS),
        ("options", "basic", BASIC_FIELDS),
        ("options", "manager", MANAGER_FIELDS),
    ):
        form = document[section]["step"][step]
        assert set(form["data"]) == expected
        assert set(form["data_description"]) == expected
        assert all(
            isinstance(value, str) and value.strip()
            for value in form["data_description"].values()
        )


def test_english_translations_match_source():
    assert json.loads((ROOT / "strings.json").read_text()) == json.loads(
        (ROOT / "translations/en.json").read_text()
    )


@pytest.mark.parametrize(
    "filename", ["strings.json", "translations/en.json", "translations/ru.json"]
)
def test_trv_example_does_not_contain_message_format_placeholders(filename):
    document = json.loads((ROOT / filename).read_text())
    for section, step in (("config", "room"),):
        help_text = document[section]["step"][step]["data_description"][
            "thermostat_controls"
        ]
        assert "{" not in help_text and "}" not in help_text
        assert "climate.trv:" in help_text
        assert "opening_entity: number." in help_text


@pytest.mark.parametrize(
    "filename", ["strings.json", "translations/en.json", "translations/ru.json"]
)
def test_advanced_section_translations(filename):
    form = json.loads((ROOT / filename).read_text())["options"]["step"]["advanced"]
    expected = {
        "heating_control": {
            "heating_control_enabled",
            "heating_hysteresis",
            "early_stop_delta",
            "opportunistic_heating",
        },
        "residual_heat": {"estimate_expected_heating", "adaptive_early_stop", "thermal_min_interval_minutes"},
        "valve_settings": {"working_opening", "physical_accuracy"},
        "thermostat_controls": {"opening_entity", "accuracy_entity"},
    }
    assert set(form["sections"]) == set(expected)
    for key, fields in expected.items():
        group = form["sections"][key]
        assert group["name"].strip()
        assert group["description"].strip()
        assert set(group["data"]) == fields
        assert set(group["data_description"]) == fields
        assert all(value.strip() for value in group["data_description"].values())
