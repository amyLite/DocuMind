"""Validate local assets before initializing any inference runtime."""

import json
from hashlib import file_digest
from pathlib import Path
from typing import Any

from ..errors import EngineUnavailableError

MANIFEST = Path(__file__).with_name("manifest.json")
if not MANIFEST.exists():  # Editable checkout
    MANIFEST = Path(__file__).resolve().parents[3] / "models/manifest.json"


def metadata(name: str) -> dict[str, Any]:
    entry: dict[str, Any] = json.loads(MANIFEST.read_text(encoding="utf-8"))[name]
    return entry


def verify(name: str, directory: Path) -> None:
    for filename, asset in metadata(name)["files"].items():
        try:
            with (directory / filename).open("rb") as stream:
                checksum = file_digest(stream, "sha256").hexdigest()
        except OSError:
            raise EngineUnavailableError(
                f"Missing {name} asset {filename}. Install the local files in models/manifest.json."
            ) from None
        if checksum != asset["sha256"]:
            raise EngineUnavailableError(f"Checksum mismatch for {name} asset {filename}")
