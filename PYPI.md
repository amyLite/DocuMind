# DocuMind Extract

Extract **invoice line items, bank transactions and passport fields** from PDFs, PNGs
and JPEGs with Python or the command line. DocuMind reads selectable text
directly and can run OCR locally on scans. It checks the arithmetic and links
each observed value to the original text, page and bounding box.

[GitHub repository](https://github.com/amyLite/DocuMind) · [Full documentation](https://github.com/amyLite/DocuMind#readme) · [Sample documents](https://github.com/amyLite/DocuMind/tree/main/tests/fixtures/synthetic) · [Report an issue](https://github.com/amyLite/DocuMind/issues)

**Python 3.11+** · **Apache-2.0** · **Developer preview** · **No API key required**

## Choose an installation

For selectable PDFs, install the SDK and CLI in a Python 3.11+ virtual
environment. No repository checkout is required.

```sh
python -m pip install documind-extract==0.1.0a4
```

For image-only documents, choose the [OCR extra](https://github.com/amyLite/DocuMind#check-which-pages-used-ocr)
and enable RapidOCR in your scan. Local Qwen is optional for invoices.

**New in 0.1.0a4** · Scan a passport, restrict accepted document types,
or use local Qwen to interpret unfamiliar invoice labels. Review calculated
amounts when the printed balance differs from the listed charges.
[Read the release notes](https://github.com/amyLite/DocuMind/blob/main/docs/release.md).

## Extract your first invoice

Download the two-line
[synthetic invoice](https://github.com/amyLite/DocuMind/blob/main/tests/fixtures/synthetic/binding.pdf).
Run the Python examples from the folder containing the samples. On Windows,
use `curl.exe` in PowerShell or save the linked files from your browser.

```sh
curl -fL https://raw.githubusercontent.com/amyLite/DocuMind/main/tests/fixtures/synthetic/binding.pdf -o binding.pdf
```

```python
from documind_extract import DocumentScanner

scanner = DocumentScanner()
invoice = scanner.scan("binding.pdf", document_type="invoice")

print(invoice.fields["supplier"].value)
for row in invoice.line_items:
    print(row["description"].value, row["amount"].value)

total = invoice.fields["total"]
print(total.currency, total.value, "on page", total.page)
```

The two charges total GBP 30.00. With GBP 6.00 tax, the invoice total is GBP 36.00.

```text
Reed Press
Hard cover 25.00
Spine 5.00
GBP 36.00 on page 1
```

The example uses a known layout. For other documents, check for missing
fields and unresolved values before using them. A scanner accepts a path or
file bytes. You can reuse it across documents.

## Inspect tables and validation coverage

Use the same sample to compare the printed columns with the checks DocuMind
could perform. Each table cell retains its original text and source location.

```python
from documind_extract import DocumentScanner

scan = DocumentScanner().scan("binding.pdf")
for table in scan.tables:
    print(table.page, table.role, [h.raw for h in table.headers])

if scan.coverage:
    print(scan.coverage.checked_rows, "of", scan.coverage.charge_rows)
    print(*scan.coverage.gaps, sep="\n")
```

```text
1 charges ['Description', 'Amount']
0 of 2
Some rows have no individual arithmetic or contract check.
```

The two amounts add up to the subtotal. The document gives no quantities
or unit prices, so neither price can be recalculated independently. A row
counts as checked when at least one row-level check passes or fails.
This count cannot tell you whether the scanner found every row or understood
every contract clause.

## Find a mismatch and review a correction

The [mismatch sample](https://github.com/amyLite/DocuMind/blob/main/tests/fixtures/synthetic/conflict.pdf)
prints AED 1,850.00. The subtotal and tax add up to AED 1,050.00. DocuMind
keeps both the printed value and the calculation so you can check the source.

```sh
curl -fL https://raw.githubusercontent.com/amyLite/DocuMind/main/tests/fixtures/synthetic/conflict.pdf -o conflict.pdf
```

```python
from documind_extract import DocumentScanner, Edit, review_document

scan = DocumentScanner().scan("conflict.pdf")
for check in scan.checks:
    if check.outcome == "fail" and check.calculation:
        calc = check.calculation
        print(check.id, calc.basis, calc.expected, calc.difference)

# After verifying the amount against the source, record a separate review.
review = review_document(scan, [Edit(field="total", value="1050.00")])
print("Original", scan.fields["total"].value)
print("Reviewed", review.fields["total"])
```

```text
invoice_sum Subtotal + tax 1050.00 -800.00
Original 1850.00
Reviewed 1050.00
```

The difference is **expected minus observed**. A negative difference means
the calculated amount is lower. A failed check identifies a disagreement.
Review the inputs to determine which value needs correction.

When **Total due** differs from the charges and no separate gross total
or payment is printed, look for a failed `calculated_balance` check.
Its suggestion assumes there is no unlisted payment or credit. Verify that
assumption before editing `balance_due`. The original scan stays unchanged.

## Scan a passport

Install the OCR extra for a scanned PDF or photo. Use one TD3 passport
identity page with both machine-readable lines visible. A second page in
the same PDF can contain address and family details if it has a matching
passport number and supported labels.

```sh
python -m pip install "documind-extract[ocr]==0.1.0a4"
```

```python
from documind_extract import DocumentScanner

scanner = DocumentScanner(ocr="rapidocr", allowed_document_types=["passport"])
result = scanner.scan("passport.pdf", document_type="passport")
for check in result.checks:
    print(check.id, check.outcome)
```

Omit `allowed_document_types` to enable all three document types. Omit
`document_type` to detect the type automatically. Handle `unknown` when
the evidence is inconclusive. Passport and unknown results use schema
1.1. Financial results keep schema 1.0.

**Privacy** · SDK and CLI results contain personal data. Avoid logging
them. The browser defaults to a redacted passport export. Check digits and
agreement with the machine-readable zone help spot reading errors. They
cannot establish authenticity or verify someone's identity.
[Passport inputs and limitations](https://github.com/amyLite/DocuMind#passport-review)

## Read a bank statement

This [two-page statement](https://github.com/amyLite/DocuMind/blob/main/tests/fixtures/synthetic/statement.pdf)
contains two identical purchases and a refund. DocuMind keeps both purchases
in printed order, records debits as negative amounts and checks the running
and closing balances.

```sh
curl -fL https://raw.githubusercontent.com/amyLite/DocuMind/main/tests/fixtures/synthetic/statement.pdf -o statement.pdf
```

```python
from documind_extract import DocumentScanner

statement = DocumentScanner().scan("statement.pdf", document_type="bank_statement")
for row in statement.transactions:
    print(row["posting_date"].value, row["amount"].value, row["balance"].value)
```

```text
2026-01-07 -62.75 1937.25
2026-01-07 -62.75 1874.50
2026-01-09 25.00 1899.50
```

## Use offline OCR for scanned pages

Install the optional RapidOCR runtime and its bundled models. The first
installation and sample download need internet access. Scanning runs locally.

```sh
python -m pip install 'documind-extract[ocr]==0.1.0a4'
curl -fL https://raw.githubusercontent.com/amyLite/DocuMind/main/tests/fixtures/synthetic/rotated.png -o rotated.png
```

```python
from documind_extract import DocumentScanner

scanner = DocumentScanner(ocr="rapidocr")
scan = scanner.scan("rotated.png", document_type="invoice")
for page in scan.pages:
    print(page.number, page.method)
print(scan.fields["total"].value)
```

The sample returns `1 ocr` and `252.00`. On a PDF, each page can use
`native`, `ocr` or `mixed` extraction. See the
[OCR setup guide](https://github.com/amyLite/DocuMind#compare-ocr-engines)
for other engines.

## Scan from the terminal

Use the samples above or substitute your own files. The CLI writes JSON to
standard output. The image examples require the OCR extra. Run the passport command only in a private terminal.

```sh
documind scan binding.pdf --type invoice > invoice.json
documind scan statement.pdf --type bank_statement --locale en-GB
documind scan rotated.png --ocr rapidocr
documind scan passport.jpg --type passport --ocr rapidocr
documind scan --help
```

A completed scan exits with code 0 even when it finds a mismatch. Check the
result before acting on it. Scan errors exit with code 1 and invalid arguments
with code 2. If the command is missing from your shell, try
`python -m documind_extract scan --help` in the environment where you installed it.

## Inspect evidence and save JSON

```python
from pathlib import Path
from documind_extract import DocumentScanner

result = DocumentScanner().scan(Path("binding.pdf").read_bytes())
total = result.fields.get("total")
if total is not None and total.value is not None:
    print(total.raw, total.page, total.bbox, total.source)
print(result.status, result.review_reasons)
Path("result.json").write_text(result.model_dump_json(indent=2), encoding="utf-8")
```

| Result | How to use it |
|---|---|
| `fields` | Read normalized values such as `invoice_id`, `total` or `closing_balance`. A missing field or unresolved value can be `None`. |
| `raw`, `page`, `bbox` | Locate the printed text. Pages start at 1. Boxes use normalized left, top, right and bottom coordinates from the upper left. |
| `line_items`, `transactions` | Iterate invoice charges or signed bank transactions. Amounts use Python `Decimal` and serialize as decimal strings. |
| `tables`, `links` | Inspect original invoice cells and matching identifiers. Link indices for the table, row and column start at zero. |
| `coverage` | Inspect unchecked charge rows, unresolved checks and gaps. Statements use `checks` and have no invoice coverage. |
| `checks` | Inspect `pass`, `fail` or `unknown`. Missing evidence can prevent a calculation. |
| `review_reasons` | Find missing values, conflicting candidates and failed checks. Every completed scan in this preview has status `review`. |

## Architecture and privacy

[See the workflow diagram on GitHub](https://github.com/amyLite/DocuMind#architecture)
for native text extraction, OCR, document routing, optional AI and review.

DocuMind keeps document processing on your machine. The scanner uses
decimal arithmetic and supported rules for invoice totals, payments and
statement balances. It never sends files to a hosted model. Each completed
scan requires review, even when all available checks pass.

## Optional one-command setup with Qwen

With [uv](https://docs.astral.sh/uv/getting-started/installation/) and
Python 3.11+, run the following command without cloning GitHub.

```sh
uvx --from documind-extract==0.1.0a4 documind-install
```

Setup installs DocuMind and the runtime in `.documind/venv` under your home
directory. It downloads the [1.12 GB Qwen2.5-1.5B-Instruct Q4_K_M model](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/blob/91cad51170dc346986eccefdc2dd33a9da36ead9/qwen2.5-1.5b-instruct-q4_k_m.gguf),
verifies its size and SHA-256 digest, and tests local inference. Retry with
the same command to reuse verified weights. Use `--venv PATH` for a custom
destination. This environment is separate from a standard pip install.

| Platform | Runtime | Verify the default installation |
|---|---|---|
| Windows x64, PowerShell | CPU | `& "$HOME\.documind\venv\Scripts\documind.exe" --version` |
| Linux x64 or ARM64 | CPU | `~/.documind/venv/bin/documind --version` |
| Apple Silicon macOS | Metal | `~/.documind/venv/bin/documind --version` |

On Windows x64, if the prebuilt Qwen runtime uses an unsupported CPU
instruction, setup retries with a portable build of the same version.
This fallback requires Visual Studio Build Tools with **Desktop development
with C++** and the Windows SDK. It reuses the verified model file. The
standard SDK and OCR installations do not require this build.

**Qwen is off by default.** In the environment created above, run
`documind scan invoice.pdf --type invoice --ai auto` or use Python.

```python
from documind_extract import DocumentScanner

result = DocumentScanner(ai="auto").scan("invoice.pdf", document_type="invoice")
print(result.timings_ms.get("local_ai"), result.warnings)
```

DocuMind can ask the local model to interpret unclear invoice columns
or a short billing clause. Python checks the suggestion against the source
and performs the calculations. Straightforward invoices can skip the model.
Passports and bank statements always skip it. Install OCR separately for
scanned inputs. [Setup and usage](https://github.com/amyLite/DocuMind#enable-local-qwen)

## Review in a browser

The [local review app](https://github.com/amyLite/DocuMind#local-review-app)
runs from the GitHub checkout. Select a flagged amount to highlight the
source, inspect the calculation, apply an edit and export JSON or CSV.
The PyPI package provides the SDK and CLI. The web app requires a separate build.

[![DocuMind highlights the printed AED 1,850.00 and explains the calculated AED 1,050.00 total](https://raw.githubusercontent.com/amyLite/DocuMind/main/docs/review-example.png)](https://github.com/amyLite/DocuMind#review-a-mismatch)

## Supported inputs and troubleshooting

- Use one English invoice, single-account deposit statement or supported TD3 passport per file.
  Defaults are 10 pages, 15 MB and 16 megapixels per rendered or decoded image.
- For ambiguous slash dates, pass `locale="en-US"` or `locale="en-GB"`.
  Unfamiliar layouts, faint scans and unlabeled columns can cause omissions.
- `EngineUnavailableError` can mean an image needs OCR or a model is missing.
  Install the OCR extra and enable it in the scanner or CLI.
- `InvalidDocumentError` covers unreadable, encrypted or unsupported documents.
  `DocumentLimitError` indicates an input limit. Catch `DocuMindError` for the
  SDK's common scan errors.
- Use trusted files with the in-process SDK. Treat exported JSON and CSV as
  sensitive. Verify financial values before using them.

[Source and examples on GitHub](https://github.com/amyLite/DocuMind) · [HTTP API](https://github.com/amyLite/DocuMind#local-http-api) · [Benchmark results and limitations](https://github.com/amyLite/DocuMind/blob/main/docs/release.md) · [Security](https://github.com/amyLite/DocuMind/blob/main/SECURITY.md) · [License](https://github.com/amyLite/DocuMind/blob/main/LICENSE)
