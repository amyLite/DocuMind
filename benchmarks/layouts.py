"""Layout and financial regression probes, separate from the held-out M14 families."""

import argparse
import json
from pathlib import Path
from time import perf_counter
from typing import Any

from documind_extract import DocumentScanner

from .layout_samples import consolidated, grid
from .run import percentiles, revision

FINDINGS = {
    "item_1_register_weight": ("2000.00", "-100.00"),
    "item_2_lane_rate": ("3600.00", "-300.00"),
    "item_3_handling": ("100.00", "-15.00"),
    "item_4_storage": ("30.00", "-20.00"),
    "item_5_billable_limit": ("80.00", "-40.00"),
    "item_6_included_transfer": ("0.00", "-45.00"),
    "page_5_subtotal": ("165.00", "10.00"),
    "item_8_credit_memo": ("-60.00", "-120.00"),
    "payment_balance": ("5630.00", "-20.00"),
}

EXAMPLES = {
    "clinic": (
        ("Procedure", "Visits", "Amount"),
        (("Ultrasound", "1", "75.00"), ("Consult", "1", "45.00")),
    ),
    "utilities": (
        ("Meter ID", "Start", "End", "Total"),
        (("A15", "32", "58", "70.00"), ("B21", "81", "92", "50.00")),
    ),
    "rental": (
        ("Amount", "Equipment", "Nights"),
        (("45.00", "Tripod", "3"), ("75.00", "Lens", "1")),
    ),
    "contractor": (
        ("Task", "Qty", "Rate", "Amount"),
        (("Carpentry", "2", "40.00", "80.00"), ("Wiring", "1", "40.00", "40.00")),
    ),
    "unknown": (
        ("Batch", "Modality", "Index"),
        (("Batch-A", "Cold", "18"), ("Batch-B", "Warm", "25")),
    ),
}


def measure() -> dict[str, Any]:
    scanner = DocumentScanner()
    report = {}
    for key, (headers, rows) in EXAMPLES.items():
        data = grid(headers, rows)
        samples = []
        for _ in range(3):
            start = perf_counter()
            result = scanner.scan(data)
            samples.append(1000 * (perf_counter() - start))
        found = result.tables
        matches = (
            len(found) == 1
            and tuple(h.raw for h in found[0].headers) == headers
            and tuple(tuple(c.raw if c else "" for c in row) for row in found[0].rows) == rows
        )
        report[key] = {
            "exact_table": matches,
            "ms": percentiles(samples),
            "charge_rows": len(result.line_items),
            "coverage": result.coverage.model_dump() if result.coverage else None,
            "failed_checks": [c.id for c in result.checks if c.outcome == "fail"],
        }
    cargo = {}
    for key, options in (("left", {}), ("right", {"right": True}), ("corrected", {"clean": True})):
        source = consolidated(**options)
        timings = []
        for _ in range(3):
            start = perf_counter()
            scan = scanner.scan(source)
            timings.append(1000 * (perf_counter() - start))
        expected = {} if options.get("clean") else FINDINGS
        observed = {
            c.id: (c.calculation.expected, c.calculation.difference)
            for c in scan.checks
            if c.calculation
        }
        cargo[key] = {
            "exact": observed == expected,
            "findings": observed,
            "expected": len(expected),
            "unresolved": sum(c.outcome == "unknown" for c in scan.checks),
            "tables": len(scan.tables),
            "links": len(scan.links),
            "rows": len(scan.line_items),
            "ms": percentiles(timings),
        }
    return {"revision": revision(), "layouts": report, "consolidated": cargo}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("benchmarks/reports/layouts.json"))
    output = parser.parse_args().output
    result = measure()
    output.parent.mkdir(exist_ok=True, parents=True)
    output.write_text(json.dumps(result, indent=2) + "\n")
    for name, detail in result["layouts"].items():
        print(name, detail["exact_table"], detail["charge_rows"], detail["failed_checks"])
    for name, detail in result["consolidated"].items():
        print(name, detail["exact"], len(detail["findings"]), detail["ms"])
