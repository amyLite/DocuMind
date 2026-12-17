# DocuMind

DocuMind is a Python project for extracting financial data locally and linking each
value to the text and page region it came from.

**DocuMind supports English invoices with selectable PDF text.** Every scan runs locally
and returns a result for human review. See the [development plan](docs/plan.md)
for later milestones.

## Run locally

Use Python 3.11 or later. These commands use a macOS or Linux terminal.
If you already have the repository open, start in its root directory and skip
the clone step.

```sh
git clone https://github.com/amyLite/DocuMind.git
cd DocuMind
```

Create the environment once and run the bundled example. If `python3 --version`
is older than 3.11, use a newer interpreter such as `python3.11` to create it.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python examples/invoice.py
```

The default example prints JSON for a synthetic invoice with a USD 252.00
total. A status of `review` is expected. In a new terminal, return to the
repository root and run `source .venv/bin/activate` before using the commands below.

### Scan a PDF from the terminal

Try the two other [sample invoices](tests/fixtures/synthetic/) first.

```sh
python examples/invoice.py tests/fixtures/synthetic/paid.pdf
python examples/invoice.py tests/fixtures/synthetic/conflict.pdf
```

For your own selectable-text PDF, replace the path with its location.
If you put a file named `invoice.pdf` in the project's `examples` folder,
use `examples/invoice.pdf`. A leading slash in `/examples/invoice.pdf` starts
the search at the filesystem root.

```sh
python examples/invoice.py examples/invoice.pdf
```

To specify a date convention and save the result locally, use a quoted path
and redirect the JSON to an output file.

```sh
mkdir -p outputs
python examples/invoice.py "$HOME/Downloads/My Invoice.pdf" --locale en-GB > outputs/invoice.json
```

Scanning runs locally without a server. The JSON contains document text, so
keep it private. Git ignores `outputs/` and local PDFs outside the synthetic
fixture directory.

### Use the Python SDK

```python
from documind import DocumentScanner

scanner = DocumentScanner(offline=True, max_pages=10)
result = scanner.scan("tests/fixtures/synthetic/paid.pdf", document_type="invoice")
total = result.fields["total"]
if total is not None:
    print(total.value, total.currency, total.page, total.bbox)
print(result.status, result.review_reasons)
```

The scanner accepts a file path or bytes, with a default limit of 15 MB and
10 pages. The paid example reports a gross total of AED 1,050.00 on page 2.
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
  from the upper left of the upright page.
- A field's `kind` distinguishes text, money and dates. JSON preserves amounts as
  decimal strings and dates as `YYYY-MM-DD`. An absent field is null. An unresolved
  observation keeps its evidence with a null value.
- Use `ScanResult.model_validate_json(payload)` to read a result and
  `ScanResult.model_json_schema(mode="serialization")` to inspect the output contract.
  The schema and Python package have separate versions.

## Extraction limits

- Use one English invoice per PDF, with a visible invoice heading or invoice
  label and one label/value pair per line. Unlabeled business names, complex
  columns, line items, discounts and tax-inclusive calculations are outside M1.
- Use three-letter currency codes, decimal points, up to two fractional digits
  and optional comma thousands separators. Currency symbols alone are ambiguous.
- ISO dates, common English month names and slash dates are supported. Pass
  `locale="en-US"` or `locale="en-GB"` to resolve ambiguous numeric dates.
- An image-only or blank page raises `EngineUnavailableError`. Unsupported,
  unreadable or encrypted files raise `InvalidDocumentError` and size or page
  limit violations raise `DocumentLimitError`. Use trusted local files. The SDK
  runs in-process and does not isolate PDF parsing.

## Run and inspect the benchmark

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
