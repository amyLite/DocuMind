"""Check preview archives against the checkout, then export the schema and checksums."""

import argparse
import json
import tarfile
import tomllib
import zipfile
from email.parser import BytesParser
from hashlib import sha256
from pathlib import Path

from documind_extract import ScanResult

from .frozen import LOCK, fingerprint, inputs, verify
from .manifest import ROOT


def check_archives(wheel: Path, source: Path) -> None:
    project = tomllib.loads((ROOT.parent / "pyproject.toml").read_text())["project"]
    stem = f"documind_extract-{project['version']}"
    if (
        project["name"] != "documind-extract"
        or source.name != f"{stem}.tar.gz"
        or wheel.name != f"{stem}-py3-none-any.whl"
    ):
        raise ValueError(
            "Release filenames must match the distribution and version in pyproject.toml"
        )
    expected = fingerprint(inputs(verify()) + [LOCK, ROOT.parent / "models/manifest.json"])
    with tarfile.open(source) as archive:
        for entry in archive:
            if entry.isdir():
                continue
            prefix, _, name = entry.name.partition("/")
            if (
                not entry.isfile()
                or prefix != source.name.removesuffix(".tar.gz")
                or ".." in Path(name).parts
            ):
                raise ValueError(f"Unsafe source member: {entry.name}")
            if name in expected:
                data = archive.extractfile(entry)
                if data is None or sha256(data.read()).hexdigest() != expected.pop(name):
                    raise ValueError(f"Source differs from checkout: {name}")
            elif not name.endswith(".py") and name not in {
                ".gitignore",
                "PKG-INFO",
                "LICENSE",
                "README.md",
                "PYPI.md",
                "SECURITY.md",
                "CONTRIBUTING.md",
                "docs/release.md",
                "pyproject.toml",
                "src/documind_extract/py.typed",
            }:
                raise ValueError(f"Unexpected source member: {name}")
    if expected:
        raise ValueError(f"Missing source files: {sorted(expected)}")

    with zipfile.ZipFile(wheel) as package:
        sdk = ROOT.parent / "src/documind_extract"
        files = {p.relative_to(sdk.parent).as_posix(): p for p in sdk.rglob("*.py")}
        files["documind_extract/py.typed"] = sdk / "py.typed"
        files["documind_extract/ocr/manifest.json"] = ROOT.parent / "models/manifest.json"
        dist_info = wheel.name.removesuffix("-py3-none-any.whl") + ".dist-info/"
        metadata = BytesParser().parsebytes(package.read(dist_info + "METADATA"))
        if metadata["Name"] != project["name"] or metadata["Version"] != project["version"]:
            raise ValueError("Incorrect wheel metadata")
        for name in package.namelist():
            if name.removeprefix(dist_info) in {
                "METADATA",
                "entry_points.txt",
                "RECORD",
                "WHEEL",
                "licenses/LICENSE",
            } and name.startswith(dist_info):
                continue
            if name not in files or package.read(name) != files.pop(name).read_bytes():
                raise ValueError(f"Unexpected wheel content: {name}")
        if files:
            raise ValueError(f"Missing SDK files: {sorted(files)}")


def build_installer(wheel: Path) -> Path:
    """Ship the verified SDK and a standard-library bootstrap in a single Python zipapp."""
    output = wheel.with_name("documind-setup.pyz")
    with zipfile.ZipFile(wheel) as sdk:
        bootstrap = sdk.read("documind_extract/installer.py")
    with zipfile.ZipFile(output, "w") as bundle:
        bundle.writestr("__main__.py", bootstrap + b"\nmain(archive=Path(sys.argv[0]))\n")
        bundle.write(wheel, wheel.name)
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--openapi", type=Path, help="Include a freshly generated API schema")
    args = parser.parse_args()
    directory: Path = args.directory
    (wheel,) = directory.glob("*.whl")
    (source,) = directory.glob("*.tar.gz")
    check_archives(wheel, source)
    schema = directory / "scan-result.schema.json"
    schema.write_text(
        json.dumps(ScanResult.model_json_schema(mode="serialization"), indent=2) + "\n"
    )
    files = [wheel, source, schema, build_installer(wheel)]
    if args.openapi:
        spec = json.loads(args.openapi.read_bytes())
        if "post" not in spec["paths"]["/v1/scan"]:
            raise ValueError("Missing scan endpoint")
        api = directory / "openapi.json"
        api.write_text(json.dumps(spec, indent=2) + "\n")
        files.append(api)
    checksums = directory / "SHA256SUMS"
    checksums.write_text(
        "".join(f"{sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in files)
    )
    print(f"Verified SDK and frozen corpus. Wrote {checksums}")


if __name__ == "__main__":
    main()
