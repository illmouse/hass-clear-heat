"""Release archives include runtime assets and reject mismatched tags."""

import importlib.util
import json
from pathlib import Path
from zipfile import ZipFile

import pytest

ROOT = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location(
    "release_package", ROOT / "scripts/package_release.py"
)
package = importlib.util.module_from_spec(spec)
spec.loader.exec_module(package)


def test_release_package_is_complete_and_deterministic(tmp_path):
    first, second = tmp_path / "first.zip", tmp_path / "second.zip"
    version = json.loads(
        (ROOT / "custom_components/clear_heat/manifest.json").read_text()
    )["version"]
    count = package.build(first, tag=f"v{version}")
    package.build(second)
    assert first.read_bytes() == second.read_bytes()
    with ZipFile(first) as archive:
        names = archive.namelist()
        assert len(names) == count
        assert all(
            name.startswith("custom_components/clear_heat/") for name in names
        )
        assert not any("__pycache__" in name or name.endswith(".pyc") for name in names)
        assert "custom_components/clear_heat/frontend/flow-help.js" in names
        assert (
            archive.read("custom_components/clear_heat/manifest.json")
            == (ROOT / "custom_components/clear_heat/manifest.json").read_bytes()
        )


def test_release_package_rejects_mismatched_tag(tmp_path):
    with pytest.raises(ValueError, match="Tag must match"):
        package.build(tmp_path / "release.zip", tag="v999.0.0")


def test_release_package_rejects_missing_asset(tmp_path):
    root = tmp_path / "repository"
    component = root / "custom_components/clear_heat"
    component.mkdir(parents=True)
    (component / "manifest.json").write_text(
        json.dumps({"domain": "clear_heat", "version": "0.5.0"})
    )
    with pytest.raises(ValueError, match="Missing runtime asset"):
        package.build(tmp_path / "release.zip", root=root)
