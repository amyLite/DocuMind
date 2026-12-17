"""Load the allowlisted synthetic corpus, never user documents or directory globs."""

import csv
import re
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FIXTURES = ROOT.parent / "tests/fixtures/synthetic"
CRITICAL = ("invoice_id", "supplier", "issue_date", "currency", "total")
MONEY = ("subtotal", "tax", "total", "amount_paid", "balance_due")


@dataclass(frozen=True)
class Case:
    id: str
    layout: str
    split: str
    quality: str
    pages: int
    locale: str | None
    fields: dict[str, str]
    rows: tuple[tuple[str, Decimal], ...]

    @property
    def path(self) -> Path:
        return FIXTURES / f"{self.id}.pdf"


def load_manifest() -> list[Case]:
    rows: dict[str, list[tuple[str, Decimal]]] = defaultdict(list)
    with (ROOT / "rows.csv").open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            rows[row["id"]].append((row["description"], Decimal(row["amount"])))

    cases = []
    ids: set[str] = set()
    splits: dict[str, str] = {}
    with (ROOT / "manifest.csv").open(encoding="utf-8", newline="") as stream:
        for record in csv.DictReader(stream):
            name, layout, split = record["id"], record["layout"], record["split"]
            if not re.fullmatch("[a-z_]+", name) or name in ids:
                raise ValueError(f"Duplicate or invalid case ID: {name}")
            ids.add(name)
            if split not in ("development", "calibration", "test"):
                raise ValueError(f"Unknown split: {split}")
            if splits.setdefault(layout, split) != split:
                raise ValueError(f"Layout appears in multiple splits: {layout}")
            fields = {k: record[k] for k in (*CRITICAL, *MONEY) if record[k]}
            if not set(CRITICAL) <= fields.keys():
                raise ValueError(f"Missing critical annotation for {name}")
            items = tuple(rows.pop(name, []))
            if items and sum(amount for _, amount in items) != Decimal(fields["subtotal"]):
                raise ValueError(f"Annotated rows do not match subtotal: {name}")
            case = Case(
                name,
                layout,
                split,
                record["quality"],
                int(record["pages"]),
                record["locale"] or None,
                fields,
                items,
            )
            if not case.path.is_file() or case.path.is_symlink():
                raise ValueError(f"Missing or linked fixture: {name}")
            cases.append(case)
    if rows or not cases:
        raise ValueError("Unmatched row annotations or empty manifest")
    return cases


def dataset_hash(cases: list[Case]) -> str:
    digest = sha256()
    for path in [ROOT / "manifest.csv", ROOT / "rows.csv", *(case.path for case in cases)]:
        digest.update(sha256(path.read_bytes()).digest())
    return digest.hexdigest()
