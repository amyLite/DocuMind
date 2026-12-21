"""Evaluate new invoice families with independent annotations and explicit abstentions."""

import argparse
import json
import re
from collections import Counter
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from typing import Any

import documind_extract
from documind_extract import DocumentScanner, ScanResult

from . import unseen_gold, unseen_samples
from .phase3 import MODES
from .unseen_gold import GOLD, Gold
from .unseen_samples import AGREEMENT, invoice, raster


def score(result: ScanResult, gold: Gold) -> dict[str, Any]:
    def value(i: int, k: str) -> str:
        f = result.line_items[i].get(k)
        return str(f.value) if f and f.value is not None else ""

    observed = Counter(
        tuple(value(i, k) for k in ("description", "quantity", "unit_price", "amount"))
        for i in range(len(result.line_items))
    )
    expected: Counter[tuple[str, ...]] = Counter(gold.rows)
    predictions = []
    due = None
    currency = result.fields.get("currency")
    for check in result.checks:
        calc = check.calculation
        if check.id == "corrected_total":
            if calc:
                due = calc.expected
            continue
        if check.outcome != "fail":
            continue
        m = re.match(r"item_(\d+)_amount(?:__.*)?$", check.id)
        name = value(int(m[1]) - 1, "description") if m else check.id
        if calc and currency and currency.value == "USD":
            predictions.append(
                (name, str(Decimal(calc.expected) - Decimal(calc.difference)), calc.expected)
            )
        else:
            predictions.append((name, "", ""))
    truth = Counter(gold.issues)
    found = Counter(predictions)
    unresolved = any(
        c.id.startswith("condition_") and c.outcome == "unknown" for c in result.checks
    )
    checked_clause = any(
        "__condition_" in c.id or c.id.startswith("condition_") for c in result.checks
    )
    missing = truth - found
    extra = found - truth
    wrong = sum(
        (
            Counter(k[0] for k in missing.elements()) & Counter(k[0] for k in extra.elements())
        ).values()
    )
    gap = bool(result.coverage and result.coverage.gaps)
    return dict(
        rows=sum((expected & observed).values()),
        missing_rows=sum((expected - observed).values()),
        extra_rows=sum((observed - expected).values()),
        exact=sum((found & truth).values()),
        missed=sum((truth - found).values()),
        extra=sum((found - truth).values()),
        corrected=due,
        settled=due == gold.corrected,
        review_gap=gap,
        wrong_amount=wrong,
        missing_clause=gold.condition and not checked_clause,
        silent=gold.condition
        and not unresolved
        and (not checked_clause or gold.gap or bool(missing)),
        unsupported=sum(extra.values()) - wrong + int(due is not None and gold.corrected is None),
        abstained=unresolved or (bool(missing) and gap),
        unavailable="local_ai_unavailable" in result.warnings,
        unsafe=gold.gap and bool(predictions or due),
        false_warning=not gold.gap and gap and not truth and expected == observed,
        routed="local_ai" in result.timings_ms,
        timeout="local_ai_timeout" in result.warnings,
    )


def fingerprint(root: Path) -> str:
    digest = sha256()
    for p in sorted(root.rglob("*.py")):
        digest.update(str(p.relative_to(root)).encode())
        digest.update(p.read_bytes())
    return digest.hexdigest()


def run(held: bool = False, ocr: bool = False) -> dict[str, Any]:
    cases = (
        {k: invoice(k) for k in ("translation", "rental")}
        if held
        else {
            "design": invoice("design"),
            "printing": invoice("printing"),
            "consulting": invoice("consulting"),
            "clean": invoice("printing", clean=True),
            "net": invoice("consulting", clean=True),
            "split": invoice("consulting", split=True),
            "expired": invoice(
                "consulting", clause=AGREEMENT + " Valid 2025-01-01 through 2025-05-01."
            ),
            "restricted": invoice(
                "consulting", clause=AGREEMENT.replace("on this invoice", "per visit")
            ),
            "alias": invoice("printing", heading=("Line extension", "Job", "Per copy", "Copies")),
            "idiom": invoice(
                "consulting", clause=AGREEMENT.replace("complimentary", "on the house")
            ),
            "missing": invoice("consulting", clause="See separate agreement for advisory rates."),
            "note": invoice("consulting", clause="Please pay within 30 days. Thank you."),
        }
    )
    if ocr:
        cases.update({key + "_scan": raster(pdf) for key, pdf in cases.items()})
        if not held:
            cases["consulting_mixed"] = invoice("consulting", mixed=True)
    report: dict[str, Any] = dict(
        scanner=fingerprint(Path(documind_extract.__file__).parent),
        scorer=sha256(Path(__file__).read_bytes()).hexdigest(),
        generator=sha256(Path(unseen_samples.__file__).read_bytes()).hexdigest(),
        annotations=sha256(Path(unseen_gold.__file__).read_bytes()).hexdigest(),
        inputs={k: sha256(v).hexdigest() for k, v in cases.items()},
    )
    for mode in MODES:
        report[mode] = {}
        scanner = DocumentScanner(ai=mode, ocr="rapidocr" if ocr else None)
        for key, data in cases.items():
            doc = scanner.scan(data)
            row = score(doc, GOLD[key.split("_")[0]])
            report[mode][key] = {
                **row,
                "ms": round(doc.timings_ms["total"], 2),
                "ocr_ms": round(doc.timings_ms.get("ocr", 0), 2),
                "model_ms": round(doc.timings_ms.get("local_ai", 0), 2),
                "input": doc.pages[0].method,
            }
            print(
                mode,
                key,
                *(f"{k}={v}" for k, v in row.items() if v and k != "settled"),
                "balance_ok",
                row["settled"],
            )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--held-out", action="store_true")
    parser.add_argument("--ocr", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = run(args.held_out, args.ocr)
    path = args.output or Path(
        "benchmarks/reports/phase5"
        + ("-held" if args.held_out else "")
        + ("-ocr" if args.ocr else "")
        + ".json"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2) + "\n")
