"""Publish a validated release once; never repair or overwrite existing objects."""

import json
import os
import subprocess
from pathlib import Path

from release_metadata import VERSION


def should_be_latest(version: str, releases: list[dict]) -> bool:
    """A stable maintenance/backfill release must not demote a newer stable."""
    if "-beta." in version:
        return False
    current = tuple(map(int, version.split(".")))
    for release in releases:
        tag = release["tag_name"].removeprefix("v")
        if (
            not release["draft"]
            and not release["prerelease"]
            and VERSION.fullmatch(tag)
            and "-" not in tag
            and tuple(map(int, tag.split("."))) > current
        ):
            return False
    return True


def verify_existing(existing: dict, metadata: dict, assets: set[str]) -> None:
    """Incomplete or incompatible existing objects require explicit owner action."""
    if (
        existing["draft"]
        or existing["tag_name"] != metadata["tag"]
        or existing["prerelease"] != metadata["prerelease"]
        or existing["name"] != f"ClearHeat {metadata['version']}"
        or existing["body"].strip() != Path("dist/notes.md").read_text().strip()
        or {asset["name"] for asset in existing["assets"]} != assets
    ):
        raise ValueError(
            "Existing release is incomplete or differs; refusing to overwrite"
        )


def verify_tag(tag: str, expected: str) -> None:
    """Refuse a moved or missing tag, including annotated tags."""
    refs = subprocess.check_output(
        [
            "git",
            "ls-remote",
            "origin",
            f"refs/tags/{tag}",
            f"refs/tags/{tag}^{{}}",
        ],
        text=True,
    )
    values = dict(line.split()[::-1] for line in refs.splitlines())
    commit = values.get(f"refs/tags/{tag}^{{}}", values.get(f"refs/tags/{tag}"))
    if commit != expected:
        raise ValueError("Remote tag no longer points to the validated commit")


def main() -> None:
    metadata = json.loads(Path("dist/metadata.json").read_text())
    archive = Path(f"dist/hass-clear-heat-{metadata['version']}.zip")
    checksum = archive.with_suffix(".zip.sha256")
    # Listing failures fail closed; an API/auth error is never treated as absence.
    releases = json.loads(
        subprocess.check_output(
            [
                "gh",
                "api",
                "--paginate",
                "--slurp",
                "repos/{owner}/{repo}/releases?per_page=100",
            ]
        )
    )
    releases = [release for page in releases for release in page]
    verify_tag(metadata["tag"], os.environ["GITHUB_SHA"])
    existing = next(
        (release for release in releases if release["tag_name"] == metadata["tag"]),
        None,
    )
    if existing is not None:
        verify_existing(existing, metadata, {archive.name, checksum.name})
        # Verify existing bytes as well as names; never replace an uploaded asset.
        for path in [archive, checksum]:
            asset = next(
                asset for asset in existing["assets"] if asset["name"] == path.name
            )
            content = subprocess.check_output(
                ["gh", "api", "-H", "Accept: application/octet-stream", asset["url"]]
            )
            if content != path.read_bytes():
                raise ValueError(
                    "Existing release asset differs; refusing to overwrite"
                )
        print("Matching published release already exists; unchanged")
        return
    flags = (
        ["--latest"]
        if should_be_latest(metadata["version"], releases)
        else ["--latest=false"]
    )
    if metadata["prerelease"]:
        flags.append("--prerelease")
    subprocess.run(
        [
            "gh",
            "release",
            "create",
            metadata["tag"],
            "--verify-tag",
            "--title",
            f"ClearHeat {metadata['version']}",
            "--notes-file",
            "dist/notes.md",
            *flags,
            str(archive),
            str(checksum),
        ],
        check=True,
    )
    verify_tag(metadata["tag"], os.environ["GITHUB_SHA"])
    published = json.loads(
        subprocess.check_output(
            ["gh", "api", "repos/{owner}/{repo}/releases/tags/" + metadata["tag"]]
        )
    )
    verify_existing(published, metadata, {archive.name, checksum.name})


if __name__ == "__main__":
    main()
