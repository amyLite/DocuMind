"""Run the synthetic invoice benchmark from the repository root."""

import argparse
import json
import math
import os
import platform
import random
import subprocess
import sys
from dataclasses import asdict
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from time import perf_counter
from typing import Any

from documind_extract import DocumentLimitError, DocumentScanner, InvalidDocumentError, ScanResult

from .frozen import verify
from .manifest import ROOT, Case, dataset_hash
from .metrics import Score, score, summarize


def scan(scanner: DocumentScanner, case: Case) -> tuple[ScanResult | None, str, str | None]:
    try:
        result = scanner.scan(case.path, locale=case.locale)
        return result, result.status, None
    except (InvalidDocumentError, DocumentLimitError) as exc:
        return None, "rejected", type(exc).__name__
    except Exception as exc:
        # One bad scan must stay in the denominator and must not disclose its contents.
        return None, "failed", type(exc).__name__


def percentiles(samples: list[float]) -> dict[str, float | int | None]:
    ordered = sorted(samples)

    def percentile(p: float) -> float | None:
        return ordered[math.ceil(len(ordered) * p) - 1] if ordered else None

    return {"count": len(samples), "p50": percentile(0.5), "p95": percentile(0.95)}


def revision() -> dict[str, str | bool | None]:
    def git(*args: str) -> str:
        return subprocess.check_output(
            ["git", *args], cwd=ROOT, text=True, stderr=subprocess.DEVNULL
        ).strip()

    try:
        return {"commit": git("rev-parse", "HEAD"), "dirty": bool(git("status", "--porcelain"))}
    except (OSError, subprocess.CalledProcessError):
        return {"commit": None, "dirty": None}


def benchmark(cases: list[Case], *, passes: int = 3, seed: int = 42) -> dict[str, Any]:
    if passes < 1 or not cases:
        raise ValueError("At least one pass and one case are required")
    scanner = DocumentScanner()
    rng = random.Random(seed)
    for case in cases[:5]:
        scan(scanner, case)

    scores: dict[str, Score] = {}
    timings: list[dict[str, Any]] = []
    inconsistent: set[str] = set()
    for iteration in range(1, passes + 1):
        for case in rng.sample(cases, len(cases)):
            start = perf_counter()
            result, status, error = scan(scanner, case)
            wall_ms = (perf_counter() - start) * 1000
            current = score(case, result, status=status, error=error)
            if scores.setdefault(case.id, current) != current:
                inconsistent.add(case.id)
            timings.append(
                {
                    "pass": iteration,
                    "id": case.id,
                    "status": status,
                    "error": error,
                    "wall_ms": wall_ms,
                    "wall_ms_per_page": wall_ms / case.pages,
                    "stages_ms": result.timings_ms if result else {},
                }
            )

    ordered = [scores[case.id] for case in cases]
    stages = sorted({k for t in timings for k in t["stages_ms"]})
    return {
        "report_version": "1.0",
        "timestamp": datetime.now(UTC).isoformat(),
        "dataset": {
            "sha256": dataset_hash(cases),
            "language": "en",
            "type": "digital_invoice",
            "pages": sum(c.pages for c in cases),
        },
        "environment": {
            **revision(),
            "os": platform.system(),
            "os_version": platform.release(),
            "machine": platform.machine(),
            "cpu_threads": os.cpu_count(),
            "python": platform.python_version(),
            "pdfplumber": version("pdfplumber"),
            "documind-extract": version("documind-extract"),
        },
        "settings": {
            "passes": passes,
            "seed": seed,
            "warmups": min(5, len(cases)),
            "concurrency": 1,
            "accuracy_pass": 1,
        },
        "summary": summarize(ordered),
        "by_split": {
            s: summarize([item for item in ordered if item.split == s])
            for s in sorted({c.split for c in cases})
        },
        "by_quality": {
            q: summarize([item for item in ordered if item.quality == q])
            for q in sorted({c.quality for c in cases})
        },
        "latency_ms": {
            "document": percentiles([t["wall_ms"] for t in timings]),
            "per_page": percentiles([t["wall_ms_per_page"] for t in timings]),
            "stages": {
                k: percentiles([t["stages_ms"][k] for t in timings if k in t["stages_ms"]])
                for k in stages
            },
        },
        "inconsistent_cases": sorted(inconsistent),
        "documents": [asdict(item) for item in ordered],
        "measurements": timings,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--passes", type=int, default=3)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--split", choices=["development", "calibration", "test"])
    parser.add_argument("--output", type=Path, default=ROOT / "reports/latest.json")
    args = parser.parse_args()
    if args.passes < 1:
        parser.error("--passes must be positive")
    cases = [c for c in verify() if args.split is None or c.split == args.split]
    report = benchmark(cases, passes=args.passes, seed=args.seed)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    summary = report["summary"]
    print(f"{summary['documents']} invoices | {summary['outcomes']}")
    for key in ("critical_fields", "all_fields"):
        counts = summary[key]
        print(f"{key}: {counts['correct']}/{counts['expected']} ({counts['accuracy']:.1%})")
    rows = summary["rows"]
    print(f"Rows: {rows['correct']}/{rows['expected']} correct, {rows['predicted']} predicted")
    print(f"Warm p95: {report['latency_ms']['per_page']['p95']:.2f} ms/page")
    print(f"Report: {args.output}")
    if report["inconsistent_cases"] or any(t["error"] for t in report["measurements"]):
        sys.exit(1)


if __name__ == "__main__":
    main()
