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
        assert len(names) == count == 25
        assert not any(name.endswith(".svg") for name in names)
        assert "custom_components/clear_heat/brand/icon.png" in names
        assert "custom_components/clear_heat/brand/icon@2x.png" in names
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


def test_checksum_and_secret_free_scope(tmp_path):
    import hashlib
    import shutil

    root = tmp_path / "repository"
    component = root / "custom_components/clear_heat"
    shutil.copytree(ROOT / "custom_components/clear_heat", component)
    sentinel = b"SYNTHETIC_SECRET_DO_NOT_SHIP"
    (root / "private-snapshot.json").write_bytes(sentinel)
    (root / "scripts").mkdir()
    (root / "scripts/maintenance.py").write_bytes(sentinel)
    output = tmp_path / "release.zip"
    package.build(output, root=root)
    assert output.with_suffix(".zip.sha256").read_text() == (
        f"{hashlib.sha256(output.read_bytes()).hexdigest()}  release.zip" + chr(10)
    )
    with ZipFile(output) as archive:
        assert all(sentinel not in archive.read(name) for name in archive.namelist())
    (component / ".env").write_bytes(sentinel)
    with pytest.raises(ValueError, match="Unexpected package file"):
        package.build(output, root=root)


def test_reject_directory_symlink(tmp_path):
    import shutil

    root = tmp_path / "repository"
    component = root / "custom_components/clear_heat"
    shutil.copytree(ROOT / "custom_components/clear_heat", component)
    (component / "linked").symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(ValueError, match="Symlinks"):
        package.build(tmp_path / "release.zip", root=root)


def test_source_artwork_is_not_a_runtime_asset(tmp_path):
    import shutil

    assert (ROOT / 'docs/assets/clearheat-icon.svg').is_file()
    root = tmp_path / 'repository'
    component = root / 'custom_components/clear_heat'
    shutil.copytree(ROOT / 'custom_components/clear_heat', component)
    shutil.copy(ROOT / 'docs/assets/clearheat-icon.svg', component / 'brand/icon.svg')
    with pytest.raises(ValueError, match='Unexpected package file: icon.svg'):
        package.build(tmp_path / 'release.zip', root=root)
