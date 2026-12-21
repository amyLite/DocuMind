"""Paired terminology probes. No document text or expected values enter the scanner."""

import argparse
import json
import random
from decimal import Decimal
from pathlib import Path
from typing import Any

from .billing import measure
from .billing_gold import ISSUES, PAYABLE, Finding, mark
from .billing_samples import invoice, purchases
from .phase3 import MODES
from .run import percentiles

Case = tuple[bytes, tuple[Finding, ...], Decimal | None]
CHANGES = {
    "period": ("Period", "Billing period"),
    "lot": ("Lot", "Lot number"),
    "terms": ("Contract rates", "Agreed pricing"),
    "hours": ("4 h free", "4 hours free"),
    "blocks": ("per started", "per commenced"),
    "approval": ("per approved hour", "per authorized hour"),
    "advance": ("Deposit applied", "Advance applied"),
}


def probes() -> dict[str, Case]:
    combined = tuple(CHANGES.values())
    return {
        "original": (invoice(), ISSUES, PAYABLE),
        **{k: (invoice(replace=v), ISSUES, PAYABLE) for k, v in CHANGES.items()},
        "combined": (invoice(wording=combined), ISSUES, PAYABLE),
        "reordered": (
            invoice(
                alternate=True,
                wording=(
                    ("Lot", "Batch identifier"),
                    ("Period", "Service cycle"),
                    ("Contract rates", "Commercial terms"),
                ),
            ),
            ISSUES,
            PAYABLE,
        ),
        "clean": (invoice(clean=True, wording=combined), (), PAYABLE),
        "missing": (invoice(missing=True, wording=combined), (ISSUES[-3], ISSUES[-1]), None),
        "hire": (
            purchases(hire=True, replace=("4 h", "4 hours")),
            (mark("K1", "amount", "blocks", 90, 45),),
            None,
        ),
        "procurement": (
            purchases(hire=False, replace=("Period", "Invoice period")),
            (mark("K1", "amount", "tier", 36, 34),),
            None,
        ),
    }


def evaluate(passes: int = 3) -> dict[str, Any]:
    cases = probes()
    report: dict[str, Any] = {}
    for mode in MODES:
        rng = random.Random(241)
        for _ in range(3):
            measure(cases["original"][0], mode)
        rows: dict[str, Any] = {}
        samples: dict[str, list[float]] = {"standard": [], "six_page": [], "routed": []}
        for _ in range(passes):
            for name in rng.sample(list(cases), len(cases)):
                pdf, gold, due = cases[name]
                result = measure(pdf, mode, gold, due)
                cohort = "standard" if name in {"hire", "procurement"} else "six_page"
                samples["routed" if result["ai_requested"] else cohort].append(result["ms"])
                for key in ("ms", "stages", "rss_mib"):
                    result.pop(key)
                if rows.setdefault(name, result) != result:
                    raise RuntimeError(f"Inconsistent findings on {mode}/{name}")
        report[mode] = {
            "results": rows,
            "timing_ms": {k: percentiles(v) for k, v in samples.items() if v},
            "passes": passes,
        }
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("benchmarks/reports/phase4.json"))
    parser.add_argument("--passes", type=int, choices=range(1, 21), default=3)
    args = parser.parse_args()
    report = evaluate(args.passes)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    for mode in MODES:
        print(mode, report[mode]["timing_ms"])
        for name, row in sorted(report[mode]["results"].items()):
            print(
                name,
                {k: row[k] for k in ("exact", "fn", "fp", "payable", "unknown", "ai_requested")},
            )
