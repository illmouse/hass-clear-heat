"""Build a deterministic manual-install ZIP without publishing anything."""

import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
DOMAIN = "clear_heat"


def build(output: Path, *, root: Path = ROOT, tag: str | None = None) -> int:
    """Archive the complete component tree, excluding generated Python caches."""
    component = root / "custom_components" / DOMAIN
    manifest = json.loads((component / "manifest.json").read_text())
    if manifest["domain"] != DOMAIN:
        raise ValueError("Manifest domain does not match component directory")
    if tag is not None and tag != f"v{manifest['version']}":
        raise ValueError("Tag must match the manifest version with a v prefix")
    required = [
        "__init__.py",
        "config_flow.py",
        "strings.json",
        "translations/en.json",
        "translations/ru.json",
        "frontend/flow-help.js",
        "brand/icon.png",
        "brand/icon@2x.png",
        "brand/icon.svg",
    ]
    for name in required:
        if not (component / name).is_file():
            raise ValueError(f"Missing runtime asset: {name}")
    files = sorted(
        path
        for path in component.rglob("*")
        if path.is_file()
        and "__pycache__" not in path.parts
        and path.suffix not in {".pyc", ".pyo"}
    )
    for path in component.rglob("*"):
        if path.is_symlink():
            raise ValueError(f"Symlinks are not permitted: {path.name}")
    for path in files:
        if path.suffix not in {".py", ".json", ".js", ".png", ".svg"} or any(
            part.startswith(".") for part in path.relative_to(component).parts
        ):
            raise ValueError(f"Unexpected package file: {path.name}")
        if path.suffix == ".json":
            json.loads(path.read_text())
    output = output.resolve()
    if output.is_relative_to(component.resolve()):
        raise ValueError("Output must be outside the component directory")
    output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        for path in files:
            info = ZipInfo(path.relative_to(root).as_posix(), (1980, 1, 1, 0, 0, 0))
            info.compress_type = ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, path.read_bytes())
    with ZipFile(output) as archive:
        if archive.testzip() is not None or len(archive.namelist()) != len(files):
            raise ValueError("ZIP integrity verification failed")
    checksum = hashlib.sha256(output.read_bytes()).hexdigest()
    output.with_suffix(output.suffix + ".sha256").write_text(
        f"{checksum}  {output.name}" + chr(10)
    )
    return len(files)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--tag", help="Optional approved tag; checked against manifest")
    args = parser.parse_args()
    count = build(args.output, tag=args.tag)
    print(f"Packaged and verified {count} files: {args.output}")


if __name__ == "__main__":
    main()
