"""Explicit, separate setup for external model files. Scanning never calls this module."""

import argparse
import hashlib
from pathlib import Path
from urllib.request import urlopen

from .models import metadata, verify


def install(engine: str, directory: Path) -> None:
    if engine not in ("paddle", "tesseract"):
        raise ValueError("RapidOCR weights ship with its Python wheel")
    for name, asset in metadata(engine)["files"].items():
        path = directory / name
        if path.exists():
            continue
        with urlopen(asset["url"], timeout=60) as response:
            data = response.read(32_000_001)
        if hashlib.sha256(data).hexdigest() != asset["sha256"]:
            raise ValueError(f"Checksum mismatch for {name}")
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as target:
            target.write(data)
    verify(engine, directory)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=["paddle", "tesseract"])
    args = parser.parse_args()
    directory = Path("models") / args.engine
    install(args.engine, directory)
    print(f"Verified {args.engine} assets in {directory}")


if __name__ == "__main__":
    main()
