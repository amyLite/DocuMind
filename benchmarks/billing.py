"""Run offline. Each call scores one document, without positional matching."""

import json
import re
import sys
from collections import Counter
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path
from time import perf_counter
from typing import Any, Literal

from documind_extract import DocumentScanner, ScanResult

from .billing_gold import ISSUES, PAYABLE, Finding
from .billing_samples import invoice


def score(gold: Sequence[Finding], predictions: Sequence[Finding]) -> dict[str, int]:
    remaining = {x[:3]: x for x in gold}
    matches = correct = 0
    for prediction in predictions:
        if truth := remaining.pop(prediction[:3], None):
            matches += 1
            correct += truth == prediction
    return dict(tp=matches, fp=len(predictions) - matches, fn=len(remaining), exact=correct)


def reference(result: ScanResult, row: int) -> str:
    item = result.line_items[row]
    key = item.get("line_number") or item.get("lot")
    return str(key.value) if key else ""


def measure(
    data: bytes,
    ai: Literal["off", "auto"],
    gold: Sequence[Finding] = ISSUES,
    payable: Decimal | None = PAYABLE,
) -> dict[str, Any]:
    from importlib import import_module

    start = perf_counter()
    scan = DocumentScanner(ai=ai).scan(data)
    elapsed = (perf_counter() - start) * 1000
    predictions = []
    due = None
    code = scan.fields.get("currency")
    for c in scan.checks:
        calc = c.calculation
        if c.id == "corrected_payable":
            if calc:
                due = Decimal(calc.expected)
            elif c.outcome == "pass" and (balance := scan.fields.get("balance_due")):
                due = Decimal(str(balance.value))
            continue
        if c.outcome != "fail":
            continue
        match = re.fullmatch(r"(?:item_(\d+)_)?(.+?)__(\w+)", c.id)
        ref = reference(scan, int(match[1]) - 1) if match and match[1] else "invoice"
        expected = Decimal(calc.expected) if calc else Decimal("NaN")
        printed = expected - Decimal(calc.difference) if calc else expected
        predictions.append(
            Finding(
                ref,
                match[2] if match else c.id,
                match[3] if match else "",
                printed,
                expected,
                str(code.value) if code else "",
            )
        )
    refs = {reference(scan, i) for i in range(len(scan.line_items))}
    missing = [
        k
        for k in (
            "invoice_id",
            "issue_date",
            "due_date",
            "currency",
            "subtotal",
            "total",
            "amount_paid",
            "balance_due",
        )
        if not (v := scan.fields.get(k)) or v.value is None
    ]
    misses = Counter(
        "row"
        if f.ref != "invoice" and f.ref not in refs
        else "field"
        if f.field in missing
        else "link"
        if f.rule
        in {"tier", "zone", "hours", "bounds", "pieces", "duplicate", "included", "blocks"}
        and not scan.links
        else "reconciliation"
        if f.ref == "invoice"
        else "rule"
        for f in gold
        if not any(p[:3] == f[:3] for p in predictions)
    )
    try:
        resource = import_module("resource")
        peak = round(
            resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            / (1048576 if sys.platform == "darwin" else 1024),
            2,
        )
    except ImportError:
        peak = None
    return {
        **score(gold, predictions),
        "payable": str(due) if due is not None else None,
        "settled": payable == due,
        "missing_fields": missing,
        "rows": len(scan.line_items),
        "links": len(scan.links),
        "misses": dict(misses),
        "unknown": sum(c.outcome == "unknown" for c in scan.checks),
        "ai_requested": "local_ai" in scan.timings_ms,
        "ms": round(elapsed, 2),
        "stages": {k: round(v, 2) for k, v in scan.timings_ms.items()},
        "rss_mib": peak,
        "missing_amounts": sum(not p.expected.is_finite() for p in predictions),
        "timeout": "local_ai_timeout" in scan.warnings,
        "status": scan.status,
    }


def run() -> None:
    report: dict[str, Any] = {}
    for name, data, gold, payable in (
        ("original", invoice(), ISSUES, PAYABLE),
        ("reordered", invoice(alternate=True), ISSUES, PAYABLE),
        ("clean", invoice(clean=True), (), PAYABLE),
        ("missing", invoice(missing=True), (ISSUES[-3], ISSUES[-1]), None),
    ):
        for mode in ("off", "auto"):
            result = measure(data, "auto" if mode == "auto" else "off", gold, payable)
            report[name + "_" + mode] = result
            print(name, mode, {k: v for k, v in result.items() if k != "stages"})
    path = Path("benchmarks/reports/billing.json")
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    run()
