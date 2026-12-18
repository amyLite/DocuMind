"""Synthetic development and calibration probes. Never open the M14 test families here."""

import argparse
import json
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from time import perf_counter
from typing import Any

from PIL import Image
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from documind_extract import DocumentScanner
from documind_extract.errors import DocuMindError
from documind_extract.ingest.render import render

from .metrics import ratio
from .run import percentiles, revision

CORPUS_VERSION = 1

# Vary alignment, order, and terminology by family, never by split membership.
AMOUNTS = (
    "Invoice total",
    "Grand total",
    "Invoice gross total",
    "Total including VAT",
    "Total invoice value",
    "TotaI incI. VAT",
    "Gross invoice amount",
    "Total incl. VAT",
    "Invoice total payable",
    "Total after tax",
)
HEADERS = ("Description", "Service", "Charge description", "Item", "Particulars")
SPLITS = {"development": range(12), "calibration": range(12, 16), "test": range(16, 20)}


@dataclass(frozen=True)
class Sample:
    family: int
    number: int

    @property
    def expected(self) -> dict[str, str]:
        return {
            "invoice_id": f"SC-{self.family:02d}-{self.number:02d}",
            "supplier": f"Campus {self.family} Academy",
            "currency": "AED",
            "issue_date": "2026-01-02",
            "total": f"{12000 + self.number}.00",
        }

    def pdf(self) -> bytes:
        out = BytesIO()
        pdf = Canvas(out, pagesize=(600, 800), invariant=True)
        f = self.family
        x = 32 + f % 4 * 16
        left, right = (x, 430) if f % 2 == 0 else (290, x)
        pdf.setFont("Helvetica", 12)
        for i, line in enumerate(
            [
                "Invoice",
                f"Supplier: Campus {f} Academy",
                f"Invoice ID: SC-{f:02d}-{self.number:02d}",
                "Issue date: 2026-01-02",
                "Currency: AED",
            ]
        ):
            pdf.drawString(x, 760 - i * 24, line)
        y = 600 - 10 * (f % 3)
        pdf.drawString(left, y, HEADERS[f % 5])
        pdf.drawString(right, y, "Amount")
        for i, (label, amt) in enumerate(
            [("Tuition fee", 10000 + self.number), ("Book fee", 2000)]
        ):
            pdf.drawString(left, y - 30 - 24 * i, label)
            pdf.drawString(right, y - 30 - 24 * i, f"{amt}.00")
        for i, (label, value) in enumerate(
            [
                ("Subtotal", 12000 + self.number),
                ("Tax", 0),
                (AMOUNTS[f % 10], 12000 + self.number),
                ("Paid", 5000),
                ("Balance due", 7000 + self.number),
            ]
        ):
            pdf.drawString(x, 440 - i * 25, label)
            pdf.drawString(450, 440 - i * 25, f"{value}.00")
        pdf.showPage()
        pdf.save()
        return out.getvalue()

    def source(self, variant: str) -> bytes:
        pdf = self.pdf()
        if variant == "native":
            return pdf
        image = render(pdf, 1)
        if variant in ("faint", "washed"):
            depth = 12 if variant == "faint" else 8
            image = image.point(lambda n: 255 - depth + round(n * depth / 255))
        if variant == "strip":
            # Only the totals box is a scanned insert. The surrounding text is digital.
            stream = BytesIO()
            canvas = Canvas(stream, pagesize=(600, 800), invariant=True)
            for i, line in enumerate(
                [
                    "Invoice",
                    f"Supplier: Campus {self.family} Academy",
                    f"Invoice ID: SC-{self.family:02d}-{self.number:02d}",
                    "Issue date: 2026-01-02",
                    "Currency: AED",
                ]
            ):
                canvas.drawString(32, 760 - i * 24, line)
            for i, (label, amt) in enumerate(
                [
                    ("Description", "Amount"),
                    ("Tuition fee", f"{10000 + self.number}.00"),
                    ("Book fee", "2000.00"),
                ]
            ):
                canvas.drawString(32, 600 - 28 * i, label)
                canvas.drawString(430, 600 - 28 * i, amt)
            canvas.drawString(32, 440, f"Subtotal {12000 + self.number}.00")
            canvas.drawString(32, 415, "Tax 0.00")
            crop = image.crop(
                (0, round(image.height * 397 / 800), image.width, round(image.height * 455 / 800))
            )
            canvas.drawImage(ImageReader(crop), 0, 345, width=600, height=58)
            canvas.save()
            return stream.getvalue()
        if variant == "mixed":
            stream = BytesIO()
            canvas = Canvas(stream, pagesize=(600, 800), invariant=True)
            canvas.drawString(32, 760, "Invoice")
            canvas.drawImage(
                ImageReader(image.crop((0, round(image.height / 16), image.width, image.height))),
                0,
                0,
                width=600,
                height=750,
            )
            canvas.save()
            return stream.getvalue()
        if variant == "rotated":
            image = image.transpose(Image.Transpose.ROTATE_90)
        if variant == "skewed":
            image = image.rotate(3, expand=True, fillcolor="white")
        stream = BytesIO()
        image.save(stream, format="JPEG" if variant == "compressed" else "PNG", quality=35)
        return stream.getvalue()


def measure(split: str, variant: str, count: int) -> dict[str, Any]:
    scanner = DocumentScanner(ocr="rapidocr")
    totals: Counter[str] = Counter()
    timing_stages: dict[str, list[float]] = {}
    methods: Counter[str] = Counter()
    by_field: dict[str, Counter[str]] = {}
    timings = []
    cases = []
    for f in SPLITS[split]:
        for n in range(count):
            sample = Sample(f, n)
            data = sample.source(variant)
            start = perf_counter()
            try:
                result = scanner.scan(data)
            except DocuMindError:
                result = None
            timings.append(1000 * (perf_counter() - start))
            fields = result.fields if result else {}
            rows = result.line_items if result else ()
            expected = sample.expected
            hits = [
                k for k, v in expected.items() if (field := fields.get(k)) and str(field.value) == v
            ]
            wrong = []
            for key in expected:
                cell = fields.get(key)
                state = (
                    "correct"
                    if key in hits
                    else "unresolved"
                    if cell is None or cell.value is None
                    else "wrong"
                )
                if state == "wrong":
                    wrong.append(key)
                by_field.setdefault(key, Counter())[state] += 1
            if result:
                methods.update(p.method for p in result.pages)
                for stage, duration in result.timings_ms.items():
                    timing_stages.setdefault(stage, []).append(duration)
            good_rows = sum(
                bool(
                    (descr := r.get("description"))
                    and (money := r.get("amount"))
                    and descr.value == label
                    and str(money.value) == value
                )
                for r, (label, value) in zip(
                    rows,
                    [("Tuition fee", f"{10000 + n}.00"), ("Book fee", "2000.00")],
                    strict=False,
                )
            )
            totals.update(
                expected=len(expected),
                correct=len(hits),
                predicted=sum(
                    1 for k in expected if (cell := fields.get(k)) and cell.value is not None
                ),
                failed=int(not result),
                correct_rows=good_rows,
                expected_rows=2,
                predicted_rows=len(rows),
                tables=int(good_rows == len(rows) == 2),
                correct_totals=int("total" in hits),
                retries=sum(c.id.endswith("_retry") for c in result.checks) if result else 0,
            )
            cases.append(
                {
                    "family": f,
                    "number": n,
                    "sha256": sha256(data).hexdigest(),
                    "unresolved": sorted(set(expected) - set(hits) - set(wrong)),
                    "wrong": wrong,
                    "warnings": list(result.warnings) if result else [],
                    "pages": [p.method for p in result.pages] if result else [],
                    "rows": good_rows,
                }
            )
    return dict(
        corpus_version=CORPUS_VERSION,
        revision=revision(),
        by_field={k: dict(v) for k, v in by_field.items()},
        page_methods=dict(methods),
        stage_ms={k: percentiles(v) for k, v in timing_stages.items()},
        split=split,
        variant=variant,
        counts=dict(totals),
        critical_precision=ratio(totals["correct"], totals["predicted"]),
        critical_recall=ratio(totals["correct"], totals["expected"]),
        row_precision=ratio(totals["correct_rows"], totals["predicted_rows"]),
        row_recall=ratio(totals["correct_rows"], totals["expected_rows"]),
        ms=percentiles(timings),
        cases=cases,
    )


def dense(pages: int) -> bytes:
    stream = BytesIO()
    pdf = Canvas(stream, pagesize=(600, 800), invariant=True)
    for page in range(pages):
        pdf.setFont("Helvetica", 9)
        pdf.drawString(25, 770, "Invoice ID: DENSE-01")
        pdf.drawString(25, 750, "Currency: AED")
        for i in range(41):
            cells = (
                ("Description", "Qty", "Rate", "Amount")
                if i == 0
                else (f"Freight {page + 1}-{i}", "10", "10.00", "100.00")
            )
            for x, label in zip((30, 320, 390, 485), cells, strict=True):
                pdf.drawString(x, 715 - i * 15, label)
        if page == pages - 1:
            pdf.drawString(25, 85, f"Subtotal {4000 * pages}.00")
            pdf.drawString(25, 60, "Tax 0.00")
            pdf.drawString(25, 35, f"Invoice total {4000 * pages}.00")
        pdf.showPage()
    pdf.save()
    return stream.getvalue()


def label_stress() -> dict[str, Any]:
    """Time repeated ambiguous labels separately from rendering and table parsing."""
    from documind_extract.extract.invoice import labels

    cases = (
        ("TotaI incI. VAT", "total"),
        ("Invoice totai", "total"),
        ("Previous invoice total", None),
        ("Total excluding VAT", "subtotal"),
        ("Billing instructions " * 100, None),
    )
    start = perf_counter()
    for _ in range(1000):
        for phrase, role in cases:
            result = labels.match_money(phrase)
            if (result.key if result else None) != role:
                raise ValueError("Label stress test returned an unexpected role")
    return {
        "lookups": len(cases) * 1000,
        "ms": (perf_counter() - start) * 1000,
        "largest_candidate_bucket": max(map(len, labels._INDEX.values())),
    }


def stress() -> dict[str, Any]:
    from .release import peak_mib

    scanner = DocumentScanner()
    runs = {}
    for pages in (1, 5, 10):
        data = dense(pages)
        times = []
        for _ in range(3):
            before = perf_counter()
            result = scanner.scan(data)
            times.append(1000 * (perf_counter() - before))
            if len(result.line_items) != pages * 40 or any(
                c.outcome != "pass" for c in result.checks
            ):
                raise ValueError(f"Unexpected rows or validation for {pages} pages")
        runs[str(pages)] = {
            "rows": len(result.line_items),
            "process_high_water_mib": peak_mib(),
            "ms": percentiles(times),
            "stages": result.timings_ms,
        }
    return runs


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=["development", "calibration"], default="development")
    parser.add_argument(
        "--variant",
        choices=[
            "native",
            "standard",
            "strip",
            "faint",
            "washed",
            "mixed",
            "rotated",
            "compressed",
            "skewed",
        ],
        default="native",
    )
    parser.add_argument("--count", type=int, choices=range(1, 6), default=5)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--stress", action="store_true")
    parser.add_argument("--compare-labels", action="store_true", help="Run native label ablations")
    args = parser.parse_args()
    if args.compare_labels and args.variant != "native":
        parser.error("--compare-labels requires native input")
    result = measure(args.split, args.variant, args.count)
    if args.compare_labels:
        from unittest.mock import patch

        from documind_extract.extract.invoice import labels

        # Isolate the alias policy inside this single-process benchmark.
        match = labels.match_money

        def exact(text: str, *, fuzzy: bool = True) -> labels.Match | None:
            return match(text, fuzzy=False)

        result["label_comparison"] = {}
        for mode, matcher in (("original_phrases", lambda *a, **kw: None), ("aliases", exact)):
            with patch.object(labels, "match_money", matcher):
                comparison = measure(args.split, args.variant, args.count)
                result["label_comparison"][mode] = {
                    key: comparison[key] for key in ("counts", "by_field", "stage_ms", "ms")
                }
    if args.stress:
        result["label_stress"] = label_stress()
        result["dense"] = stress()
        print(result["dense"])
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(result["counts"], result["ms"])


if __name__ == "__main__":
    main()
