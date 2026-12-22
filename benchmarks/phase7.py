"""Offline passport development benchmark. Emit aggregate counts, never document values."""

import argparse
import json
import platform
import sys
from pathlib import Path
from time import perf_counter
from typing import Any

from documind_extract import DocumentScanner, ScanResult

from .passport_gold import EXPECTED
from .passport_samples import image_sample, passport
from .run import percentiles

CRITICAL = ("passport_number", "date_of_birth", "expiry_date")


def score(scan: ScanResult, expected: dict[str, str]) -> dict[str, int]:
    correct = present = critical = 0
    for key, value in expected.items():
        field = scan.fields.get(key)
        if field and field.value is not None:
            present += 1
            if str(field.value) == value:
                correct += 1
                critical += int(key in CRITICAL)
    return dict(
        routed=int(scan.document_type == "passport"),
        correct=correct,
        present=present,
        critical=critical,
        complete=int(correct == len(expected)),
        mrz_pass=int(any(c.id == "mrz_format" and c.outcome == "pass" for c in scan.checks)),
        retries=int("mrz_retry" in scan.timings_ms),
        failed_checks=sum(c.outcome == "fail" for c in scan.checks),
        unresolved=sum(c.outcome == "unknown" for c in scan.checks),
    )


def benchmark(passes: int, ocr: bool) -> dict[str, Any]:
    scanner = DocumentScanner(ocr="rapidocr" if ocr else None)
    report: dict[str, Any] = {
        "platform": platform.system(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "identities": len(EXPECTED),
    }
    variants = ["native"]
    if ocr:
        variants += ["png", "jpeg", "scan", "rotated", "skew", "blur", "glare", "cropped"]
    for variant in variants:
        totals: dict[str, int] = {}
        durations = []
        for i, gold in enumerate(EXPECTED):
            data = (
                passport(alternate=bool(i))
                if variant == "native"
                else image_sample(alternate=bool(i), variant=variant)
            )
            for iteration in range(passes + 1):
                start = perf_counter()
                result = scanner.scan(data)
                elapsed = (perf_counter() - start) * 1000
                if not iteration:
                    if not i:
                        report[variant + "_first_ms"] = round(elapsed, 2)
                    for name, count in score(result, gold).items():
                        totals[name] = totals.get(name, 0) + count
                else:
                    durations.append(elapsed)
        report[variant] = {**totals, "warm_ms": percentiles(durations)}
    if sys.platform != "win32":
        import resource

        report["process_peak_mib"] = round(
            resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            / (1048576 if sys.platform == "darwin" else 1024),
            1,
        )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--passes", type=int, default=3)
    parser.add_argument("--ocr", action="store_true")
    parser.add_argument("--output", type=Path, default=Path("benchmarks/reports/phase7.json"))
    args = parser.parse_args()
    if not 1 <= args.passes <= 100:
        parser.error("Choose 1 to 100 passes")

    def offline(event: str, args: tuple[Any, ...]) -> None:
        if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto"}:
            raise RuntimeError("Benchmark must run offline")

    sys.addaudithook(offline)
    report = benchmark(args.passes, args.ocr)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    for variant, row in report.items():
        if isinstance(row, dict):
            print(
                variant,
                row["correct"],
                "of 22 fields,",
                row["critical"],
                "of 6 critical, p95",
                round(row["warm_ms"]["p95"]),
                "ms",
            )


if __name__ == "__main__":
    main()
