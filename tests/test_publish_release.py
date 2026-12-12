"""Publication is immutable, exact-code, and never demotes newer stable releases."""

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
spec = importlib.util.spec_from_file_location(
    "publish_release", ROOT / "scripts/publish_release.py"
)
publish = importlib.util.module_from_spec(spec)
spec.loader.exec_module(publish)
sys.path.pop(0)


@pytest.mark.parametrize(
    "version,expected",
    [("0.6.0-beta.1", False), ("0.5.1", False), ("0.6.0", True), ("0.7.0", True)],
)
def test_latest_policy(version, expected):
    assert (
        publish.should_be_latest(
            version, [{"tag_name": "v0.6.0", "draft": False, "prerelease": False}]
        )
        is expected
    )


@pytest.mark.parametrize("annotated", [False, True])
def test_tag_peeling(monkeypatch, annotated):
    lines = "abc refs/tags/v0.6.0"
    if annotated:
        lines += chr(10) + "def refs/tags/v0.6.0^{}"
    monkeypatch.setattr(
        publish.subprocess, "check_output", lambda *args, **kwargs: lines
    )
    publish.verify_tag("v0.6.0", "def" if annotated else "abc")
    with pytest.raises(ValueError, match="validated commit"):
        publish.verify_tag("v0.6.0", "moved")


def test_existing_release_contract(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("dist").mkdir()
    Path("dist/notes.md").write_text("Notes")
    metadata = {"tag": "v0.6.0", "version": "0.6.0", "prerelease": False}
    existing = {
        "tag_name": "v0.6.0",
        "name": "ClearHeat 0.6.0",
        "body": "Notes",
        "prerelease": False,
        "draft": False,
        "assets": [{"name": "release.zip"}],
    }
    publish.verify_existing(existing, metadata, {"release.zip"})
    for key, value in [
        ("draft", True),
        ("prerelease", True),
        ("assets", []),
        ("body", "Other notes"),
        ("name", "Other title"),
    ]:
        with pytest.raises(ValueError, match="refusing to overwrite"):
            publish.verify_existing({**existing, key: value}, metadata, {"release.zip"})


def test_pr_validation_uses_matching_fork_and_head():
    workflow = (ROOT / ".github/workflows/validate.yml").read_text()
    assert (
        workflow.count("ref: ${{ github.event.pull_request.head.sha || github.sha }}")
        == 2
    )
    assert (
        workflow.count(
            "repository: ${{ github.event.pull_request.head.repo.full_name || github.repository }}"
        )
        == 2
    )
    assert (
        "REPOSITORY_REF: ${{ github.event.pull_request.head.sha || github.sha }}"
        in workflow
    )
    assert "pull_request_target" not in workflow
    assert "contents: write" not in workflow


@pytest.mark.parametrize(
    "mode", ["new", "existing", "draft", "different_asset", "api_error"]
)
def test_publish_entrypoint(tmp_path, monkeypatch, mode):
    import json
    import subprocess

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_SHA", "abc")
    Path("dist").mkdir()
    metadata = {"version": "0.6.0-beta.1", "tag": "v0.6.0-beta.1", "prerelease": True}
    Path("dist/metadata.json").write_text(json.dumps(metadata))
    Path("dist/notes.md").write_text("Notes")
    archive = Path("dist/hass-clear-heat-0.6.0-beta.1.zip")
    checksum = archive.with_suffix(".zip.sha256")
    archive.write_bytes(b"archive")
    checksum.write_bytes(b"checksum")
    existing = {
        "tag_name": metadata["tag"],
        "name": "ClearHeat 0.6.0-beta.1",
        "body": "Notes",
        "prerelease": True,
        "draft": mode == "draft",
        "assets": [
            {"name": archive.name, "url": "archive"},
            {"name": checksum.name, "url": "checksum"},
        ],
    }
    creates = []

    def output(args, **kwargs):
        if args[0] == "git":
            return f"abc refs/tags/{metadata['tag']}"
        if "--paginate" in args:
            if mode == "api_error":
                raise subprocess.CalledProcessError(1, args)
            return json.dumps([[] if mode == "new" else [existing]])
        if args[-1] == "archive":
            return b"different" if mode == "different_asset" else archive.read_bytes()
        if args[-1] == "checksum":
            return checksum.read_bytes()
        return json.dumps(existing)

    monkeypatch.setattr(publish.subprocess, "check_output", output)
    monkeypatch.setattr(
        publish.subprocess, "run", lambda args, **kwargs: creates.append(args)
    )
    if mode in {"draft", "different_asset", "api_error"}:
        with pytest.raises((ValueError, subprocess.CalledProcessError)):
            publish.main()
        assert not creates
    else:
        publish.main()
        assert len(creates) == (1 if mode == "new" else 0)
        if creates:
            assert "--prerelease" in creates[0]
            assert "--latest=false" in creates[0]
            assert "--verify-tag" in creates[0]


def test_publication_is_serialized_across_tags():
    workflow = (ROOT / ".github/workflows/release.yml").read_text()
    assert "group: clearheat-publish" in workflow
    assert "needs: [tests, validation]" in workflow
