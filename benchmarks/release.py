"""Profile the frozen preview corpus on macOS or Linux in fresh SDK processes."""

import argparse
import json
import multiprocessing as mp
import os
import platform
import random
import resource
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
from importlib.metadata import version
from io import BytesIO
from pathlib import Path
from threading import Barrier
from time import perf_counter
from typing import Any

from documind_extract import DocumentLimitError, DocumentScanner, InvalidDocumentError, ScanResult
from documind_extract.ocr.models import metadata

from .frozen import LOCK, STATEMENTS, verify
from .manifest import CRITICAL, FIXTURES, ROOT, Case
from .metrics import Score, score, summarize
from .run import percentiles, revision

COLUMNS = ("posting_date", "value_date", "description", "reference", "amount", "balance")
ACCOUNT = (
    "bank",
    "account_reference",
    "currency",
    "period_start",
    "period_end",
    "opening_balance",
    "closing_balance",
)
SEED = 42
PASSES = 3
WARMUPS = 5
COLD = 5
_start_line: Barrier | None = None


def set_start_line(barrier: Barrier | None) -> None:
    global _start_line
    _start_line = barrier


@dataclass(frozen=True)
class Sample:
    name: str
    data: bytes
    pages: int
    invoice: Case | None = None


def statements() -> list[Sample]:
    return [
        Sample(name, (FIXTURES / f"{name}.pdf").read_bytes(), 2 if name == "statement" else 1)
        for name in STATEMENTS
    ]


def statement_score(name: str, result: ScanResult | None, status: str, error: str | None) -> Score:
    gold = json.loads((FIXTURES / "statements.json").read_text())
    fields = result.fields if result else {}
    hits = {
        k: bool((cell := fields.get(k)) and str(cell.value) == gold["fields"][k]) for k in ACCOUNT
    }
    rows = result.transactions if result else ()
    correct = amounts = signs = 0
    for row, expected in zip(rows, gold[name], strict=False):
        amount = row.get("amount")
        value = amount.value if amount else None
        if isinstance(value, Decimal):
            amounts += value == Decimal(expected[4])
            signs += (value < 0) == (Decimal(expected[4]) < 0)
        correct += all(
            (cell := row.get(key)) is not None
            and str(cell.value) == expected[i]
            and cell.page == expected[-1]
            and (key not in ("amount", "balance") or cell.currency == gold["fields"]["currency"])
            for i, key in enumerate(COLUMNS)
        )
    return Score(
        name,
        "deposit",
        "regression",
        "clean",
        status,
        hits,
        len(gold[name]),
        len(rows),
        correct,
        amounts,
        signs,
        error,
    )


def measure(scanner: DocumentScanner, sample: Sample) -> tuple[Score, dict[str, Any]]:
    result = None
    status: str
    error = None
    start = perf_counter()
    try:
        result = scanner.scan(sample.data, locale=sample.invoice.locale if sample.invoice else None)
        status = result.status
    except (InvalidDocumentError, DocumentLimitError) as exc:
        status, error = "rejected", type(exc).__name__
    except Exception as exc:
        status, error = "failed", type(exc).__name__
    ms = (perf_counter() - start) * 1000
    current = (
        score(sample.invoice, result, status=status, error=error)
        if sample.invoice
        else statement_score(sample.name, result, status, error)
    )
    stages = result.timings_ms if result else {}
    required = {
        "conflict": {"invoice_sum_mismatch"},
        "statement_gap": {"transaction_2_balance_mismatch", "closing_balance_mismatch"},
    }.get(sample.name, set())
    valid = bool(
        result
        and result.status == "review"
        and "uncalibrated_policy" in result.review_reasons
        and required.issubset(result.review_reasons)
        and len(result.pages) == sample.pages
        and result.document_type == ("invoice" if sample.invoice else "bank_statement")
    )
    return current, {
        "id": sample.name,
        "status": status,
        "error": error,
        "ms": ms,
        "pages": sample.pages,
        "stages_ms": stages,
        "review_verified": valid,
    }


def peak_mib() -> float:
    # Darwin reports bytes, Linux reports KiB.
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (
        1024**2 if sys.platform == "darwin" else 1024
    )


def worker(samples: list[Sample], order: list[int], ocr: bool, warm: bool) -> dict[str, Any]:
    scanner = DocumentScanner(ocr="rapidocr" if ocr else None)
    warmup_failures = 0
    if warm:
        for i in range(WARMUPS):
            _, timing = measure(scanner, samples[i % len(samples)])
            warmup_failures += not timing["review_verified"]
    # Exclude skew between worker initialization times from warm throughput.
    if _start_line is not None:
        _start_line.wait(timeout=180)
    start = perf_counter()
    measurements = [measure(scanner, samples[i]) for i in order]
    end = perf_counter()
    return {
        "scans": measurements,
        "start": start,
        "end": end,
        "peak_mib": peak_mib(),
        "warmup_failures": warmup_failures,
    }


def run_workers(
    samples: list[Sample], order: list[int], ocr: bool, concurrency: int, *, warm: bool = True
) -> list[dict[str, Any]]:
    # Each process owns its PDFium state and OCR model. Never share them across threads.
    context = mp.get_context("spawn")
    barrier = context.Barrier(concurrency) if concurrency > 1 else None
    with ProcessPoolExecutor(
        max_workers=concurrency, mp_context=context, initializer=set_start_line, initargs=(barrier,)
    ) as pool:
        jobs = [
            pool.submit(worker, samples, order[i::concurrency], ocr, warm)
            for i in range(concurrency)
        ]
        return [job.result() for job in jobs]


def stats(workers: list[dict[str, Any]]) -> dict[str, Any]:
    scans = [entry for w in workers for _, entry in w["scans"]]
    seconds = max(w["end"] for w in workers) - min(w["start"] for w in workers)
    return {
        "documents": len(scans),
        "pages": sum(s["pages"] for s in scans),
        "document_ms": percentiles([s["ms"] for s in scans]),
        "page_ms": percentiles([s["ms"] / s["pages"] for s in scans]),
        "peak_worker_mib": max(w["peak_mib"] for w in workers),
        "documents_per_second": len(scans) / seconds,
        "retries": sum("retry" in s["stages_ms"] for s in scans),
        "outcomes": dict(Counter(s["status"] for s in scans)),
        "failed_checks": sum(not s["review_verified"] for s in scans)
        + sum(w["warmup_failures"] for w in workers),
        "stages_ms": {
            stage: percentiles([s["stages_ms"][stage] for s in scans if stage in s["stages_ms"]])
            for stage in sorted({stage for s in scans for stage in s["stages_ms"]})
        },
    }


def profile(samples: list[Sample], *, ocr: bool = False) -> dict[str, Any]:
    rng = random.Random(SEED)
    order = [i for _ in range(PASSES) for i in rng.sample(range(len(samples)), len(samples))]
    cold = [run_workers(samples, [0], ocr, 1, warm=False)[0] for _ in range(COLD)]
    single = run_workers(samples, order, ocr, 1)
    pair = run_workers(samples, order, ocr, 2)
    first = {score.id: score for score, _ in single[0]["scans"][: len(samples)]}
    inconsistent = sorted(
        {sc.id for w in single + pair for sc, _ in w["scans"] if first[sc.id] != sc}
    )
    scores = list(first.values())
    keys = CRITICAL if samples[0].invoice else ACCOUNT
    cold_scans = [w["scans"][0][1] for w in cold]
    one, two = stats(single), stats(pair)
    return {
        "summary": summarize(scores, keys),
        "missed_fields": {
            s.id: [key for key, hit in s.fields.items() if not hit]
            for s in scores
            if not all(s.fields.values())
        },
        "errors": {s.id: s.error for s in scores if s.error},
        "by_split": {
            k: summarize([s for s in scores if s.split == k], keys)
            for k in sorted({s.split for s in scores})
        },
        "by_quality": {
            k: summarize([s for s in scores if s.quality == k], keys)
            for k in sorted({s.quality for s in scores})
        },
        "input_sha256": {s.name: sha256(s.data).hexdigest() for s in samples},
        "cold": {
            "sample": samples[0].name,
            "first_scan_ms": percentiles([s["ms"] for s in cold_scans]),
            "peak_worker_mib": max(w["peak_mib"] for w in cold),
        },
        "warm": {"1": one, "2": two},
        "inconsistent_cases": inconsistent,
        "verified": not inconsistent
        and not one["failed_checks"]
        and not two["failed_checks"]
        and all(s["review_verified"] for s in cold_scans),
    }


def stress(source: Sample, count: int, ocr: bool) -> dict[str, Any]:
    import pypdfium2 as pdfium  # type: ignore[import-untyped]

    # Repeat a single known page without changing its text or image layer.
    stream = BytesIO()
    with pdfium.PdfDocument(source.data) as original, pdfium.PdfDocument.new() as doc:
        for _ in range(count):
            doc.import_pages(original, pages=[0])
        doc.save(stream)
    sample = Sample(source.name, stream.getvalue(), count, source.invoice)
    return stats(run_workers([sample], [0], ocr, 1, warm=False))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--ocr", action="store_true", help="Also measure RapidOCR on development invoices"
    )
    parser.add_argument("--output", type=Path, default=ROOT / "reports/release.json")
    args = parser.parse_args()
    cases = verify()
    cohorts = {
        "digital_invoices": [Sample(c.id, c.path.read_bytes(), c.pages, c) for c in cases],
        "digital_statements": statements(),
    }
    packages = ["documind-extract", "pdfplumber", "pypdfium2", "pillow", "pydantic"]
    if args.ocr:
        from .ocr import rasterize

        cohorts["raster_invoices"] = [
            Sample(c.id, rasterize(c), c.pages, c) for c in cases if c.split == "development"
        ]
        packages.extend(["rapidocr", "onnxruntime", "reportlab"])
    report: dict[str, Any] = {
        "timestamp": datetime.now(UTC).isoformat(),
        "evaluation_v1_sha256": sha256(LOCK.read_bytes()).hexdigest(),
        "environment": {
            **revision(),
            "os": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
            "python": platform.python_version(),
            "cpu_threads": os.cpu_count(),
            "packages": {p: version(p) for p in packages},
        },
        "report_version": "1.0",
        "settings": {
            "passes": PASSES,
            "seed": SEED,
            "warmups_per_worker": WARMUPS,
            "cold_starts": COLD,
        },
        "ocr_assets": metadata("rapidocr") if args.ocr else None,
        "cohorts": {},
    }
    for name, samples in cohorts.items():
        print(f"Measuring {name}", flush=True)
        ocr = name == "raster_invoices"
        group = profile(samples, ocr=ocr)
        if samples[0].invoice:
            group["page_stress"] = {str(n): stress(samples[0], n, ocr) for n in (1, 5, 10)}
            group["verified"] &= all(not s["failed_checks"] for s in group["page_stress"].values())
        report["cohorts"][name] = group
        print(name, group["summary"]["all_fields"], group["warm"]["1"]["page_ms"], flush=True)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(f"Release report: {args.output}")
    if not all(g["verified"] for g in report["cohorts"].values()):
        sys.exit("Review, consistency or scan checks failed. Inspect the release report.")


if __name__ == "__main__":
    main()
