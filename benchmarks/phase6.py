"""Measure first exact findings and completed scans separately on labelled invoices."""

import argparse
import json
import re
from collections import Counter
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from time import perf_counter
from typing import Any

from documind_extract import DocumentScanner, ScanResult

from .progressive_samples import invoice, rollup
from .run import percentiles

TOPICS = ("F", "D", "G", "B", "A", "E", "C")
Finding = tuple[int, str, Decimal, Decimal]
GOLD: tuple[Finding, ...] = (
    (1, "L1", Decimal("260"), Decimal("240")),
    (1, "L3", Decimal("120"), Decimal("125")),
)


def labels(path: Path) -> tuple[Finding, ...]:
    """Read annotations only in the scorer. The local document is never copied."""
    issues = json.loads(path.read_bytes())["issues"]
    return tuple(
        (int(x["page"]), x["reference"], Decimal(x["printed_aed"]), Decimal(x["expected_aed"]))
        for x in issues
    )


def score(doc: ScanResult, truth: tuple[Finding, ...]) -> dict[str, int]:
    predictions: Counter[Finding] = Counter()
    failed = 0
    for check in doc.checks:
        if check.outcome != "fail" or check.id in {"corrected_total", "corrected_payable"}:
            continue
        failed += 1
        match = re.fullmatch(r"item_(\d+)_amount(?:__\w+)?", check.id)
        if not check.calculation:
            continue
        if match:
            row = doc.line_items[int(match[1]) - 1]
            ref = row.get("id") or row.get("line_number")
            amount = row.get("amount")
        elif check.id.startswith("summary_"):
            amount = doc.fields.get(check.id)
            references = [
                cells[j]
                for t in doc.tables
                for j, h in enumerate(t.headers)
                if h.raw.casefold() == "id"
                for cells in t.rows
                if amount
                and any(v and (v.page, v.bbox) == (amount.page, amount.bbox) for v in cells)
            ]
            if (
                len(references) != 1
                or not references[0]
                or not amount
                or not isinstance(amount.value, Decimal)
            ):
                continue
            expected = Decimal(check.calculation.expected)
            if expected - amount.value == Decimal(check.calculation.difference):
                predictions[amount.page, references[0].raw, amount.value, expected] += 1
            continue
        else:
            continue
        if ref and amount and isinstance(amount.value, Decimal):
            expected = Decimal(check.calculation.expected)
            if expected - amount.value == Decimal(check.calculation.difference):
                predictions[amount.page, ref.raw, amount.value, expected] += 1
    exact = sum((predictions & Counter(truth)).values())
    return {
        "issues": len(truth),
        "exact": exact,
        "misses": len(truth) - exact,
        "extra": failed - exact,
        "rows": len(doc.line_items),
        "checked": doc.coverage.checked_rows if doc.coverage else 0,
        "gaps": len(doc.coverage.gaps) if doc.coverage else 0,
    }


def measure(
    data: bytes, truth: tuple[Finding, ...], passes: int, auto: bool = False
) -> dict[str, Any]:
    scanner = DocumentScanner(ai="auto" if auto else "off")
    first = []
    complete = []
    unmatched = 0
    summaries = []
    previews: list[tuple[float, ScanResult]] = []

    def preview(doc: ScanResult) -> None:
        previews.append(((perf_counter() - start) * 1000, doc))

    for iteration in range(passes + 1):
        previews.clear()
        start = perf_counter()
        result = scanner.scan(data, _preview=preview)
        elapsed = (perf_counter() - start) * 1000
        summaries.append(score(result, truth))
        if iteration == 0:
            cold = elapsed
            continue
        complete.append(elapsed)
        available = next(
            (t for t, r in [*previews, (elapsed, result)] if score(r, truth)["exact"]), None
        )
        if available is not None:
            first.append(available)
        elif truth:
            unmatched += 1
    return dict(
        sha256=sha256(data).hexdigest(),
        **summaries[-1],
        stable=all(s == summaries[-1] for s in summaries),
        cold_ms=round(cold, 2),
        first_correct_ms=percentiles(first),
        runs_without_detection=unmatched,
        complete_ms=percentiles(complete),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", type=Path)
    parser.add_argument("--key", type=Path)
    parser.add_argument("--passes", type=int, default=5)
    parser.add_argument("--auto", action="store_true")
    parser.add_argument("--output", type=Path, default=Path("benchmarks/reports/phase6.json"))
    args = parser.parse_args()
    if bool(args.pdf) != bool(args.key) or not 1 <= args.passes <= 100:
        parser.error("Supply --pdf and --key together and use 1 to 100 passes.")
    cases = {
        "ordinary": (invoice(), GOLD),
        "reordered": (invoice(reverse=True, basis="Work detail"), GOLD),
        "clean": (invoice(clean=True), ()),
        "rollup": (rollup(), ((3, "K1", Decimal(135), Decimal(120)),)),
        "clean_rollup": (rollup(clean=True), ()),
    }
    if args.pdf:
        cases["local"] = (args.pdf.read_bytes(), labels(args.key))
    report = {name: measure(pdf, key, args.passes, args.auto) for name, (pdf, key) in cases.items()}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    for name, row in report.items():
        print(name, {k: v for k, v in row.items() if k != "sha256"})


if __name__ == "__main__":
    main()
