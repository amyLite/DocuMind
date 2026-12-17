"""Compare local OCR runtimes on the same rasterized development invoices and crops."""

import argparse
import json
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from time import perf_counter
from typing import Any

from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from documind_extract import DocumentScanner, InvalidDocumentError
from documind_extract.extract.invoice.totals import parse_amount
from documind_extract.ingest.render import render
from documind_extract.ocr import load_engine
from documind_extract.ocr.models import metadata

from .frozen import verify
from .manifest import ROOT, Case
from .metrics import score, summarize
from .run import percentiles, revision


def rasterize(case: Case) -> bytes:
    """Replace each text page with a single 200 dpi image."""
    stream = BytesIO()
    pdf = Canvas(stream, invariant=True)
    data = case.path.read_bytes()
    for number in range(1, case.pages + 1):
        image = render(data, number)
        w, h = image.width * 72 / 200, image.height * 72 / 200
        pdf.setPageSize((w, h))
        pdf.drawImage(ImageReader(image), 0, 0, width=w, height=h)
        pdf.showPage()
    pdf.save()
    return stream.getvalue()


def compare(names: list[str]) -> dict[str, Any]:
    cases = [c for c in verify() if c.split == "development"]
    report: dict[str, Any] = {
        "raster_dpi": 200,
        "revision": revision(),
        "inputs": {},
        "engines": {},
    }
    scans = {}
    crops = {}
    for case in cases:
        data = rasterize(case)
        scans[case.id] = data
        report["inputs"][case.id] = sha256(data).hexdigest()
        if case.id in ("clean", "paid", "conflict"):
            # M1's independent annotations use a 600 x 800 point canvas.
            annotations = json.loads(case.path.with_suffix(".json").read_text())
            _, _, page, y = annotations["fields"]["total"]
            crops[case.id] = render(data, page, (0.77, 1 - (y + 15) / 800, 0.93, 1 - (y - 6) / 800))

    for name in names:
        engine = load_engine(name)
        scanner = DocumentScanner(ocr=engine)
        results = []
        elapsed = []
        retries = 0
        for case in cases:
            start = perf_counter()
            try:
                result = scanner.scan(scans[case.id], locale=case.locale)
            except InvalidDocumentError as exc:
                results.append(score(case, None, status="rejected", error=type(exc).__name__))
            except Exception as exc:
                results.append(score(case, None, error=type(exc).__name__))
            else:
                results.append(score(case, result))
                retries += int("retry" in result.timings_ms)
            elapsed.append((perf_counter() - start) * 1000 / case.pages)
        crop_hits = {}
        for key, crop in crops.items():
            raw = " ".join(w.text for w in engine.recognize(crop, single_line=True))
            expected = next(c.fields["total"] for c in cases if c.id == key)
            crop_hits[key] = parse_amount(raw)[0] == parse_amount(expected)[0]
        summary = summarize(results)
        report["engines"][name] = {
            "runtime": engine.version,
            "assets": metadata(name),
            "summary": summary,
            "ms_per_page": percentiles(elapsed),
            "retries": retries,
            "total_crops": crop_hits,
            "errors": {s.id: s.error for s in results if s.error},
            "misses": {s.id: [k for k, v in s.fields.items() if not v] for s in results},
        }
        print(name, summary["critical_fields"], summary["outcomes"], crop_hits, flush=True)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--engines",
        nargs="+",
        choices=["tesseract", "rapidocr", "paddle"],
        default=["tesseract", "rapidocr", "paddle"],
    )
    parser.add_argument("--output", type=Path, default=ROOT / "reports/ocr.json")
    args = parser.parse_args()
    report = compare(args.engines)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(f"Report: {args.output}")


if __name__ == "__main__":
    main()
