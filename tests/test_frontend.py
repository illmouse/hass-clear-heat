"""Frontend asset registration uses HA's supported APIs without a panel."""

import asyncio
import importlib.util
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, Mock

ROOT = Path(__file__).parents[1] / "custom_components/clear_heat"


def test_register_native_flow_extension(monkeypatch):
    add_url = Mock()
    for name, attributes in {
        "homeassistant.components.frontend": {"add_extra_js_url": add_url},
        "homeassistant.components.http": {"StaticPathConfig": lambda *args: args},
    }.items():
        module = ModuleType(name)
        module.__dict__.update(attributes)
        monkeypatch.setitem(sys.modules, name, module)
    spec = importlib.util.spec_from_file_location("flow_help_assets", ROOT / "frontend.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    hass = SimpleNamespace(
        async_add_executor_job=AsyncMock(side_effect=lambda job: job()),
        http=SimpleNamespace(async_register_static_paths=AsyncMock()),
    )
    asyncio.run(module.async_setup_frontend(hass))
    url = add_url.call_args.args[1]
    assert url.startswith("/clear_heat/flow-help-")
    assert url.endswith(".js")
    hass.http.async_register_static_paths.assert_awaited_once_with(
        [(url, str(ROOT / "frontend/flow-help.js"), True)]
    )
    add_url.assert_called_once_with(hass, url)


def test_extension_registered_from_integration_setup():
    lifecycle = (ROOT / "__init__.py").read_text()
    assert "await async_setup_frontend(hass)" in lifecycle


def test_http_dependency_declared_for_static_paths():
    import json

    manifest = json.loads((ROOT / "manifest.json").read_text())
    assert "http" in manifest["dependencies"]


def test_config_entry_only_schema_uses_home_assistant_validator():
    import ast

    tree = ast.parse((ROOT / "__init__.py").read_text())
    assert any(
        isinstance(node, ast.ImportFrom)
        and node.module == "homeassistant.helpers"
        and any(
            alias.name == "config_validation" and alias.asname == "cv"
            for alias in node.names
        )
        for node in tree.body
    )
    assignment = next(
        node
        for node in tree.body
        if isinstance(node, ast.Assign)
        and any(
            isinstance(target, ast.Name) and target.id == "CONFIG_SCHEMA"
            for target in node.targets
        )
    )
    validator = Mock(return_value=object())
    namespace = {
        "cv": SimpleNamespace(config_entry_only_config_schema=validator),
        "DOMAIN": "clear_heat",
    }
    exec(  # noqa: S102 - trusted local schema assignment
        compile(ast.Module(body=[assignment], type_ignores=[]), "schema", "exec"),
        namespace,
    )
    validator.assert_called_once_with("clear_heat")
    assert namespace["CONFIG_SCHEMA"] is validator.return_value
