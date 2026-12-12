"""Release version parsing and notes must agree before publication."""

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location(
    "release_metadata", ROOT / "scripts/release_metadata.py"
)
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


def fixture(root, version, notes="### Added", heading=None):
    component = root / "custom_components/clear_heat"
    component.mkdir(parents=True, exist_ok=True)
    (component / "manifest.json").write_text(json.dumps({"version": version}))
    (root / "CHANGELOG.md").write_text(
        chr(10).join(
            [
                "## [Unreleased]",
                "",
                heading or f"## [{version}] - 2026-12-12",
                "",
                notes,
                "",
            ]
        )
    )


@pytest.mark.parametrize(
    "version,beta",
    [
        ("0.6.0-beta.1", True),
        ("0.6.0-beta.12", True),
        ("0.6.0", False),
        ("1.0.0", False),
    ],
)
def test_version_and_notes(tmp_path, version, beta):
    fixture(tmp_path, version, "Exact notes")
    result = release.metadata(f"v{version}", root=tmp_path)
    assert result["prerelease"] is beta
    assert result["notes"] == "Exact notes"


@pytest.mark.parametrize(
    "version",
    [
        "v0.6.0",
        "0.6",
        "00.6.0",
        "0.6.0-beta.0",
        "0.6.0-beta.01",
        "0.6.0-rc.1",
        "0.6.0+build",
        "0.6.0;echo bad",
    ],
)
def test_reject_invalid_version(tmp_path, version):
    fixture(tmp_path, version)
    with pytest.raises(ValueError, match="Version must"):
        release.metadata(f"v{version}", root=tmp_path)


def test_tag_mismatch(tmp_path):
    fixture(tmp_path, "0.6.0")
    with pytest.raises(ValueError, match="Tag must match"):
        release.metadata("v0.6.1", root=tmp_path)


@pytest.mark.parametrize(
    "heading,notes",
    [
        ("## [0.6.1] - 2026-12-12", "Notes"),
        ("## [0.6.0] - 2099-01-01", "Notes"),
        ("## [0.6.0] - invalid", "Notes"),
        ("## [0.6.0] - 2026-12-12", ""),
        ("## [0.6.0] - 2026-12-12", "TODO"),
    ],
)
def test_invalid_changelog(tmp_path, heading, notes):
    fixture(tmp_path, "0.6.0", notes, heading)
    with pytest.raises(ValueError):
        release.metadata("v0.6.0", root=tmp_path)


def test_duplicate_changelog_section(tmp_path):
    fixture(tmp_path, "0.6.0")
    changelog = tmp_path / "CHANGELOG.md"
    changelog.write_text(changelog.read_text() * 2)
    with pytest.raises(ValueError, match="exactly one"):
        release.metadata("v0.6.0", root=tmp_path)
