"""Native menus must not register the removed custom panel or mutation API."""

import ast
import json
from pathlib import Path

ROOT = Path(__file__).parents[1] / "custom_components/clear_heat"


def test_removed_panel_has_no_runtime_registration():
    lifecycle = (ROOT / "__init__.py").read_text()
    assert "from .panel" not in lifecycle
    assert "async_register_panel" not in lifecycle
    assert not (ROOT / "panel.py").exists()
    assert not (ROOT / "frontend/panel.js").exists()
    dependencies = json.loads((ROOT / "manifest.json").read_text())["dependencies"]
    assert "frontend" in dependencies
    assert "panel_custom" not in dependencies


def test_only_legacy_history_websocket_is_registered():
    module = ast.parse((ROOT / "websocket.py").read_text())
    handlers = [
        node.name
        for node in module.body
        if isinstance(node, ast.AsyncFunctionDef) and node.name.startswith("ws_")
    ]
    assert handlers == ["ws_history"]
    setup = next(
        node
        for node in module.body
        if getattr(node, "name", None) == "async_setup_websocket"
    )
    assert [
        node.args[1].id
        for node in ast.walk(setup)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "async_register_command"
    ] == ["ws_history"]
