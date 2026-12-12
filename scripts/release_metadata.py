"""Validate the approved release contract and extract exact changelog notes."""

import argparse
import json
import re
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = re.compile(
    r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-beta\.([1-9][0-9]*))?"
)


def metadata(tag: str, *, root: Path = ROOT) -> dict:
    """Accept stable or beta.N only, matching manifest and a dated changelog."""
    version = json.loads(
        (root / "custom_components/clear_heat/manifest.json").read_text()
    )["version"]
    if VERSION.fullmatch(version) is None:
        raise ValueError("Version must be X.Y.Z or X.Y.Z-beta.N without leading zeros")
    if tag != f"v{version}":
        raise ValueError("Tag must match manifest version")
    sections = re.findall(
        r"^## \[([^\]]+)\](?: - ([^\n]+))?\n(.*?)(?=^## |\Z)",
        (root / "CHANGELOG.md").read_text(),
        re.MULTILINE | re.DOTALL,
    )
    matches = [(day, body.strip()) for name, day, body in sections if name == version]
    if len(matches) != 1:
        raise ValueError("Changelog needs exactly one matching version section")
    day, notes = matches[0]
    try:
        released = date.fromisoformat(day)
    except ValueError as error:
        raise ValueError("Changelog release date must be YYYY-MM-DD") from error
    if released.isoformat() != day or released > date.today():
        raise ValueError(
            "Changelog release date must be canonical and not in the future"
        )
    if not notes or re.search(r"\b(?:TODO|TBD)\b", notes):
        raise ValueError("Release notes must be complete and nonempty")
    return {
        "version": version,
        "tag": tag,
        "prerelease": "-beta." in version,
        "notes": notes,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--notes", type=Path, required=True)
    args = parser.parse_args()
    result = metadata(args.tag)
    args.notes.write_text(result.pop("notes") + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
