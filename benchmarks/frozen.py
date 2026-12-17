"""Release inputs are explicit, content-addressed and independent of local uploads."""

import json
from hashlib import sha256
from pathlib import Path

from .manifest import FIXTURES, ROOT, Case, load_manifest

LOCK = ROOT / "evaluation-v1.json"
STATEMENTS = ("statement", "statement_reverse", "statement_gap")


def inputs(cases: list[Case]) -> list[Path]:
    return [
        ROOT / "manifest.csv",
        ROOT / "rows.csv",
        *(case.path for case in cases),
        *(FIXTURES / f"{name}.pdf" for name in STATEMENTS),
        *(FIXTURES / f"{name}.json" for name in ("clean", "paid", "conflict", "statements")),
        FIXTURES / "rotated.png",
    ]


def fingerprint(paths: list[Path]) -> dict[str, str]:
    result = {}
    for path in paths:
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Missing or linked evaluation input: {path.name}")
        result[path.relative_to(ROOT.parent).as_posix()] = sha256(path.read_bytes()).hexdigest()
    return result


def verify() -> list[Case]:
    cases = load_manifest()
    locked = json.loads(LOCK.read_text(encoding="utf-8"))
    actual = fingerprint(inputs(cases))
    if actual != locked["files"] or locked["version"] != 1:
        raise ValueError("Frozen evaluation inputs changed. Review the v1 corpus before scoring.")
    return cases


if __name__ == "__main__":
    digest = sha256(LOCK.read_bytes()).hexdigest()
    print(f"Verified evaluation v1: {len(inputs(verify()))} inputs, {digest}")
