"""Score native synthetic billing controls and the locked M14 test split, offline."""

import argparse
import json
import random
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from typing import Any, Literal

from documind_extract import DocumentScanner

from .billing import measure
from .billing_gold import ISSUES, PAYABLE, Finding, mark
from .billing_samples import invoice, purchases
from .frozen import verify
from .metrics import score, summarize
from .run import percentiles, scan

Mode = Literal["off", "auto"]
MODES: tuple[Mode, ...] = ("off", "auto")
SEED = 3169
THRESHOLDS = {"recall": 0.95, "precision": 0.98, "amounts": 0.99, "settlement": 1.0}


def controls() -> dict[str, tuple[bytes, tuple[Finding, ...], Decimal | None]]:
    return {
        "cargo": (invoice(), ISSUES, PAYABLE),
        "cargo_reordered": (invoice(alternate=True), ISSUES, PAYABLE),
        "cargo_clean": (invoice(clean=True), (), PAYABLE),
        "cargo_missing_terms": (invoice(missing=True), (ISSUES[-3], ISSUES[-1]), None),
        "hire": (purchases(hire=True), (mark("K1", "amount", "blocks", 90, 45),), None),
        "procurement": (purchases(hire=False), (mark("K1", "amount", "tier", 36, 34),), None),
        "procurement_whole": (
            purchases(hire=False, whole=True),
            (mark("K1", "amount", "tier", 36, 24),),
            None,
        ),
    }


def gates(rows: list[dict[str, Any]]) -> dict[str, Any]:
    tp, fp, fn, exact = [sum(r[k] for r in rows) for k in ("tp", "fp", "fn", "exact")]
    balances = [r for r in rows if r["has_payable"]]
    metrics = {
        "recall": tp / (tp + fn) if tp + fn else None,
        "precision": tp / (tp + fp) if tp + fp else None,
        "amounts": exact / tp if tp else None,
        "settlement": sum(r["settled"] for r in balances) / len(balances) if balances else None,
    }
    return {
        "metrics": metrics,
        "development_checks_pass": all(
            v is not None and v >= THRESHOLDS[k] for k, v in metrics.items()
        )
        and all(
            r["settled"] and not r["fp"] and not r["missing_amounts"] and not r["timeout"]
            for r in rows
        ),
        "supplier_release": "inconclusive",
    }


def held_out(mode: Mode) -> dict[str, Any]:
    cases = [c for c in verify() if c.split == "test"]
    scanner = DocumentScanner(ai=mode)
    scores = []
    for c in cases:
        result, status, error = scan(scanner, c)
        scores.append(score(c, result, status=status, error=error))
    return {
        layout: summarize([s for s in scores if s.layout == layout])
        for layout in sorted({c.layout for c in cases})
    }


def evaluate() -> dict[str, Any]:
    samples = controls()
    result: dict[str, Any] = {"seed": SEED, "thresholds": THRESHOLDS}
    for mode in MODES:
        rng = random.Random(SEED)
        for i in range(5):
            data, gold, due = samples["cargo" if i % 2 else "hire"]
            measure(data, mode, gold, due)
        records: dict[str, Any] = {}
        for _ in range(3):
            for name in rng.sample(list(samples), len(samples)):
                data, gold, due = samples[name]
                row = measure(data, mode, gold, due)
                times = {
                    "ms": row.pop("ms"),
                    "stages": row.pop("stages"),
                    "rss_mib": row.pop("rss_mib"),
                }
                if name not in records:
                    records[name] = {
                        "score": row,
                        "has_payable": due is not None,
                        "sha256": sha256(data).hexdigest(),
                        "samples": [],
                    }
                if records[name]["score"] != row:
                    raise RuntimeError(f"Unstable result for {name} in {mode}")
                records[name]["samples"].append(times)
        totals = gates([{**r["score"], "has_payable": r["has_payable"]} for r in records.values()])
        result[mode] = {
            **totals,
            "controls": records,
            "m14_test": held_out(mode),
            "latency_ms": {
                key: percentiles(
                    [
                        s["ms"]
                        for name, r in records.items()
                        if name.startswith("cargo") == complex_layout
                        for s in r["samples"]
                    ]
                )
                for key, complex_layout in (("standard", False), ("six_page", True))
            },
        }
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("benchmarks/reports/phase3.json"))
    args = parser.parse_args()
    results = evaluate()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(results, indent=2, allow_nan=False) + "\n")
    for m in MODES:
        print(m, results[m]["metrics"], results[m]["latency_ms"])
