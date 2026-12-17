# DocuMind

DocuMind extracts headers and financial totals from English invoices in PDFs,
PNGs and JPEGs. It runs locally and returns JSON with the source text, page
number and bounding box for each observed value.

**M3 adds offline OCR for scanned invoices.** Individual charges such as
tuition and book fees are planned for M4. In M3, `line_items` stays empty
even when OCR can read the words in the table.

[Application workflow](#application-workflow) · [Quick start](#run-locally) · [Scan a file](#scan-your-own-file) ·
[Check OCR usage](#check-which-pages-used-ocr) · [OCR benchmark](#compare-ocr-engines) ·
[Digital benchmark](#digital-pdf-benchmark) · [Development plan](docs/plan.md)

## Application workflow

This diagram shows the **planned end-to-end application**. Today, M3 returns
JSON with `status: review` for every completed scan. The review screen, bank
statement parser and automatic acceptance are planned for later releases.

```mermaid
flowchart TD
    Web["Upload a PDF or image<br/>in the local web app"] --> Input
    SDK["Pass a file or bytes<br/>to the Python SDK"] --> Input
    Input["Check file type, size<br/>and page count"] --> Page{"Inspect each page"}

    Page -->|Selectable text| Native["Extract native text<br/>and coordinates"]
    Page -->|Mixed content| Mixed["Keep native text and<br/>locate image regions"]
    Page -->|Image only| Image["Prepare the full page"]
    Mixed --> OCR["Rotate and deskew as needed<br/>then run local OCR"]
    Image --> OCR
    Native --> Merge["Merge page text<br/>and source locations"]
    Mixed --> Merge
    OCR --> Merge

    Merge --> Layout["Identify document type<br/>and layout"]
    Layout -->|Invoice| Invoice["Extract invoice fields,<br/>line items, tax and totals"]
    Layout -->|Bank statement| Bank["Extract transactions<br/>and balances"]
    Invoice --> Validate["Reconcile amounts and flag<br/>missing or conflicting values"]
    Bank --> Validate
    Validate -->|Uncertain reading| Retry["Retry the affected region<br/>with OCR once"]
    Retry --> Recheck["Compare evidence and<br/>rerun financial checks"]
    Retry -.->|If still unclear| Vision["Optional future step<br/>Local vision model"]
    Vision -.-> Recheck
    Validate -->|No retry needed| Decide
    Recheck --> Decide{"Meets automatic<br/>acceptance criteria?"}

    Decide -->|Yes| Accepted["Structured JSON<br/>status: accepted"]
    Decide -->|No| Review["Structured JSON<br/>status: review"]
    Review --> Human["Inspect highlighted sources<br/>and correct fields"]
    Human --> Revalidate["Recalculate checks and<br/>record the edits"]
    Revalidate --> Reviewed["Reviewed JSON<br/>with original values and edits"]
    Accepted --> Export["Export JSON with evidence<br/>or CSV rows"]
    Reviewed --> Export

    classDef accepted fill:#dcfce7,stroke:#15803d,color:#14532d
    classDef review fill:#fff4d6,stroke:#b7791f,color:#713f12
    classDef optional fill:#f1f5f9,stroke:#64748b,color:#334155,stroke-dasharray:5 4
    class Accepted accepted
    class Review,Human,Revalidate,Reviewed review
    class Vision optional
```

[Open the full-size workflow diagram](docs/workflow.svg)

Automatic acceptance requires a supported layout, unambiguous required fields,
passing financial checks and confidence calibrated for that document type.
Both outcomes return JSON with source evidence. The review screen will preserve
the original values alongside edits and mark unresolved exports as drafts.
The optional local vision step depends on benchmark results.

<details>
<summary>View the architecture diagram</summary>

<img width="842" alt="DocuMind architecture" src="https://github.com/user-attachments/assets/71d4bf5d-0215-47b0-b545-75ec0264324d" />

</details>

## Run locally

Use Python 3.11 or later. These commands use a macOS or Linux terminal.
If you already have the repository open, start in its root directory and skip
the clone step.

```sh
git clone https://github.com/amyLite/DocuMind.git
cd DocuMind
```

### First-time setup

Create the environment once. If `python3 --version`
is older than 3.11, use a newer interpreter such as `python3.11` to create it.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[ocr]'
```

Installation requires internet access. The OCR extra installs RapidOCR, ONNX
Runtime and the bundled models. For selectable-text PDFs only, install the
core with `python -m pip install -e .`.

### Run the bundled examples

In a new terminal, return to the project root and activate the existing
environment. The first command after activation scans a digital PDF. The
second reads the same invoice from a rotated image.

```sh
source .venv/bin/activate
python examples/invoice.py
python examples/invoice.py tests/fixtures/synthetic/rotated.png --ocr rapidocr
```

Both results should show invoice ID `CP-0017` and a gross total of USD 252.00.
The expected status is `review`. The page method should be `native` for the
PDF and `ocr` for the PNG.

Try the [payment and arithmetic conflict examples](tests/fixtures/synthetic/)
to see how the scanner reports outstanding balances and inconsistent totals.

```sh
python examples/invoice.py tests/fixtures/synthetic/paid.pdf
python examples/invoice.py tests/fixtures/synthetic/conflict.pdf
```

## Scan your own file

Replace the sample path with your file’s location.
If you put a file named `invoice.pdf` in the project's `examples` folder,
use `examples/invoice.pdf`. A leading slash in `/examples/invoice.pdf` starts
the search at the filesystem root.

```sh
python examples/invoice.py examples/invoice.pdf --ocr rapidocr
python examples/invoice.py "$HOME/Downloads/photo.jpg" --ocr rapidocr --rotation 90
python examples/invoice.py --help
```

| Option | When to use it |
|---|---|
| `--ocr rapidocr` | Enable OCR on pages that need it. A digital PDF can still produce a `native` result. |
| `--ocr tesseract` or `--ocr paddle` | Choose an [alternative engine](#install-and-compare-all-three-engines) after setup. |
| `--rotation` | Set clockwise correction on OCR pages to `0`, `90`, `180` or `270` degrees. |
| `--locale en-GB` or `--locale en-US` | Interpret slash dates as day/month/year or month/day/year. |
| `--model-dir PATH` | Use a local directory containing the selected engine's verified weights. |

### Check which pages used OCR

Save the result and inspect a few fields in the terminal. Replace the sample
path with your own scan when ready.

```sh
mkdir -p outputs
python examples/invoice.py tests/fixtures/synthetic/rotated.png --ocr rapidocr > outputs/scan.json
python - <<'PY'
import json
from pathlib import Path

scan = json.loads(Path("outputs/scan.json").read_text())
for page in scan["pages"]:
    print("Page", page["number"], page["method"])
for key in ("invoice_id", "total", "balance_due"):
    field = scan["fields"].get(key)
    print(key, field["value"] if field else None)
print(scan["status"], scan["review_reasons"])
PY
```

Open `outputs/scan.json` in your editor or run `open -t outputs/scan.json` on macOS.
The command above replaces that file on each run. Results contain document text.
Keep them private. Git ignores `outputs/` and local PDFs and images outside the
synthetic fixture directory.

### How M3 processes a page

The scanner verifies model files against [the SHA-256 manifest](models/manifest.json)
before use. Scanning works offline without a server or API key.

| Page method | What the scanner did |
|---|---|
| `native` | Read selectable PDF text and its coordinates directly. |
| `ocr` | Read an image or rendered an image-only PDF page at 200 dpi. |
| `mixed` | Combined native text with OCR of the region containing large images, each covering at least 15% of the page. |

Highlights map back to the input page after rotation and deskew.
An uncertain or inconsistent OCR gross total gets at most one padded retry
at 400 dpi for PDFs or 2× for images. A disagreement keeps the original and
adds the alternate reading for review. Look for `ocr_total_retry` in `checks`
and `retry` in `timings_ms`. Raw OCR scores do not set field confidence.

### Use the Python SDK

```python
from documind import DocumentScanner

scanner = DocumentScanner(offline=True, max_pages=10, ocr="rapidocr")
result = scanner.scan("tests/fixtures/synthetic/rotated.png", document_type="invoice")
total = result.fields["total"]
if total is not None:
    print(total.value, total.currency, total.page, total.bbox)
print(result.status, result.review_reasons)
```

The scanner accepts a file path or bytes, with default limits of 15 MB,
10 pages and 16 megapixels per decoded or rendered image. Reuse the scanner
for multiple files to keep OCR models loaded. Omit `ocr` for native-only scans.

The paid PDF example reports a gross total of AED 1,050.00 on page 2.
The AED 200.00 payment and AED 850.00 balance are separate fields.

## Reading a result

Schema `1.0` defaults to `review` with reason `uncalibrated_policy`. Even passing
arithmetic checks require review. Accuracy and confidence have yet to be calibrated.

- `invoice_id`, `supplier`, `issue_date`, `currency` and `total` are the required
  fields. A missing value adds a review reason.
- `invoice_sum` checks whether subtotal plus tax equals the printed gross total.
  `payment_balance` checks whether the payment plus balance equals that total.
  Both compare exact decimal values in the same currency without rounding.
  Missing evidence yields `unknown`. In the conflict example, the printed AED
  1,850.00 is retained and `invoice_sum_mismatch` is reported.
- Pages start at 1. Boxes use normalized left, top, right and bottom coordinates
  from the upper left of the input page.
- A field's `kind` distinguishes text, money and dates. JSON preserves amounts as
  decimal strings and dates as `YYYY-MM-DD`. An absent field is null. An unresolved
  observation keeps its evidence with a null value.
- Use `ScanResult.model_validate_json(payload)` to read a result and
  `ScanResult.model_json_schema(mode="serialization")` to inspect the output contract.
  The schema and Python package have separate versions.

## Extraction limits

- Use one English invoice per PDF, with a visible invoice heading or invoice
  label and one label/value pair per line. Unlabeled business names, complex
  columns, discounts and tax-inclusive calculations can produce incomplete results.
- Use three-letter currency codes, decimal points, up to two fractional digits
  and optional comma thousands separators. Currency symbols alone are ambiguous.
- ISO dates, common English month names and slash dates are supported. Pass
  `locale="en-US"` or `locale="en-GB"` to resolve ambiguous numeric dates.
- Without an OCR adapter, an image-only page raises `EngineUnavailableError`.
  A missing runtime, missing weight or checksum mismatch also produces a setup
  error. Faint text, handwriting and complex layouts may require manual review.
  Unsupported, unreadable or encrypted files raise `InvalidDocumentError` and size or page
  limit violations raise `DocumentLimitError`. Use trusted local files. The SDK
  runs in-process and does not isolate PDF parsing.

## Compare OCR engines

Run the OCR benchmark separately from the native benchmark. It rasterizes the
same 12 development invoices at 200 dpi and compares three annotated total crops.
The JSON report includes input hashes, runtime versions, model identities,
accuracy, failures, retries and latency. This is a small synthetic comparison
and cannot establish real-world accuracy. The two PaddleOCR model families are
related, so agreement between them is not independent verification.

### Run RapidOCR only

The development extra provides the PDF generator. A separate filename keeps
the full comparison report intact.

```sh
python -m pip install -e '.[dev,ocr]'
python -m benchmarks.ocr --engines rapidocr --output benchmarks/reports/rapidocr.json
```

### Install and compare all three engines

Install the Tesseract 5 executable first. On macOS with Homebrew, run
`brew install tesseract` if it is missing. The two install commands download and verify the specified
weights in the ignored `models/` directories. They preserve existing files.
The Paddle backend uses RapidOCR with Paddle Inference and PP-OCRv5 mobile
weights. Use `--rotation` for sideways inputs with that backend. Tesseract uses
its local orientation model. OpenCV enables selective deskew.

```sh
tesseract --version
python -m pip install -e '.[dev,ocr,paddle]'
python -m documind.ocr.install tesseract
python -m documind.ocr.install paddle
python -m benchmarks.ocr
```

### Inspect OCR results locally

The terminal shows critical field scores, outcomes and crop checks for each
engine. Open the generated report in your editor. On macOS, use either command
after running the corresponding benchmark.

```sh
open -t benchmarks/reports/rapidocr.json
open -t benchmarks/reports/ocr.json
```

Print field scores, median latency and missed fields without rerunning OCR.
For the three-engine comparison, change `rapidocr.json` to `ocr.json` in the
first line.

```sh
python - benchmarks/reports/rapidocr.json <<'PY'
import json
import sys
from pathlib import Path

report = json.loads(Path(sys.argv[1]).read_text())
for name, run in report["engines"].items():
    fields = run["summary"]["critical_fields"]
    print(name, f"{fields['correct']}/{fields['expected']} critical fields",
          f"{run['ms_per_page']['p50']:.0f} ms/page median")
    print("Missed fields", {k: v for k, v in run["misses"].items() if v})
    print("Total crops", run["total_crops"])
PY
```

One local Apple Silicon run produced the following results. The 60 critical
fields are five expected values on each of 12 invoices. The three cropped
totals are scored separately.

| Engine | Critical fields correct | Median ms/page | Total crops correct |
|---|---:|---:|---:|
| RapidOCR with ONNX Runtime | 59/60 | 653 | 3/3 |
| PaddleOCR mobile with Paddle Inference | 60/60 | 2,817 | 3/3 |
| Tesseract 5 | 51/60 | 668 | 3/3 |

RapidOCR is the suggested starting point for local use. Paddle read one more
field in this run and took longer. Tesseract rejected one invoice, which
remains in the denominator. Timing varies by machine. Model binaries and
generated reports stay out of Git.

## Digital PDF benchmark

### Terminal summary

From the repository root with the virtual environment active, run the full
synthetic benchmark. It uses the bundled PDFs, independent of your own files.

```sh
python -m benchmarks.run
```

The terminal shows document outcomes, field accuracy, row matches, warm p95
latency and the report path. For example, the M2 baseline on 20 synthetic
invoices produced these counts. Timing varies by machine.

```text
critical_fields: 87/100 (87.0%)
all_fields: 135/148 (91.2%)
Rows: 0/28 correct, 0 predicted
```

### Inspect the saved report locally

Open `benchmarks/reports/latest.json` in your editor after the first run.
On macOS, these commands open the report in TextEdit and the sample PDFs
in Finder.

```sh
open -t benchmarks/reports/latest.json
open tests/fixtures/synthetic
```

To check field-level scores and find missed fields without leaving the
terminal, read the saved report with Python. This does not rerun the scans.

```sh
python - <<'PY'
import json
from pathlib import Path

report = json.loads(Path("benchmarks/reports/latest.json").read_text())
for name, field in report["summary"]["by_field"].items():
    print(f"{name:15} {field['correct']}/{field['expected']}  {field['accuracy']:.1%}")
for doc in report["documents"]:
    missed = [name for name, correct in doc["fields"].items() if not correct]
    if missed:
        print(doc["id"] + ".pdf", ", ".join(missed))
PY
```

Use `by_quality` and `by_split` to compare groups, `latency_ms` for timing
percentiles and `measurements` for individual passes. Each default run replaces
`latest.json`. Use a separate filename to keep a result for comparison.

```sh
python -m benchmarks.run --split development --output benchmarks/reports/dev.json
```

### How scoring works

The full benchmark reads only the 20
synthetic PDFs listed in [manifest.csv](benchmarks/manifest.csv). The 10 layout
families stay together in development (12 invoices), calibration (4) and test (4).
Use development for tuning. The synthetic splits do not establish real-world
accuracy or calibrate automatic acceptance. Faint and slightly rotated PDFs
still have selectable text and do not measure OCR performance.

- **Fields** compare the normalized invoice ID, supplier, issue date, currency
  and gross total individually. The wider score includes all annotated summary
  amounts. Missing fields, rejections and failed scans count as misses.
  The deliberately inconsistent invoice is scored against the printed total.
- **Rows** compare description and signed amount at each printed row position
  in [rows.csv](benchmarks/rows.csv). Repeated purchases count separately.
  The report includes precision, recall, amount accuracy, sign accuracy and
  whole-table accuracy. The scanner currently returns no line items, so recall
  is zero. Undefined ratios such as precision with no predictions are null.
- **Timing** uses one worker, up to five warm-up documents and three shuffled
  passes with seed 42. Set `--passes` and `--seed` to change these. Accuracy
  counts each invoice once, on the first measured pass. Timing includes all
  passes. A failed scan or inconsistent score causes a nonzero exit after the
  report is saved. The report records the dataset hash, environment, Git state,
  per-case outcomes and nearest-rank p50/p95. Per-page latency divides each
  document's elapsed time by its page count. The SDK measures reading, native
  text loading, extraction, validation and total time separately.

The manual GitHub Actions benchmark produces a downloadable report. Compare
timing on consistent hardware. Release performance testing remains separate.

## Development

With the virtual environment active, run these commands from the repository root.

```sh
python -m pip install -e '.[dev]'
python -m pytest -q
python -m ruff check .
python -m ruff format --check .
python -m mypy src/documind benchmarks
python -m build
python examples/invoice.py
```

Rebuild the original three PDFs with `python tests/fixtures/synthetic/generate.py`
and the additional 17 with `python tests/fixtures/synthetic/generate_benchmark.py`.
Neither generator reads or updates expected values. The three paired JSON files are
independent annotations. Each field lists the raw text, normalized value,
one-based page and baseline in PDF points from the bottom of the page.
Integration tests also read the text inside every reported source box.

## License

DocuMind is licensed under the [Apache License 2.0](LICENSE).
