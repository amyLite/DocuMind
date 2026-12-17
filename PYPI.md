# DocuMind Extract

Extract **invoice line items and bank statement transactions** from PDFs, PNGs
and JPEGs with Python or the command line. DocuMind reads selectable text
directly and can run OCR locally on scans. It checks the arithmetic and links
each observed value to the original text, page and bounding box.

[GitHub repository](https://github.com/amyLite/DocuMind) · [Full documentation](https://github.com/amyLite/DocuMind#readme) · [Sample documents](https://github.com/amyLite/DocuMind/tree/main/tests/fixtures/synthetic) · [Report an issue](https://github.com/amyLite/DocuMind/issues)

**Python 3.11+** · **Apache-2.0** · **Developer preview** · **No API key required**

## Extract your first invoice

In a virtual environment, install the SDK and CLI, then download a two-line
[synthetic invoice](https://github.com/amyLite/DocuMind/blob/main/tests/fixtures/synthetic/binding.pdf).
The sample commands use a macOS or Linux shell. You can also save the linked
files manually and run the Python examples in the same directory.

```sh
python -m pip install documind-extract==0.1.0a2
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
python -m pip install 'documind-extract[ocr]==0.1.0a2'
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
standard output. The last scan requires the OCR extra.

```sh
documind scan binding.pdf --type invoice > invoice.json
documind scan statement.pdf --type bank_statement --locale en-GB
documind scan rotated.png --ocr rapidocr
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
| `checks` | Inspect `pass`, `fail` or `unknown`. Missing evidence can prevent a calculation. |
| `review_reasons` | Find missing values, conflicting candidates and failed checks. Every completed scan in this preview has status `review`. |

## Review in a browser

The [local review app](https://github.com/amyLite/DocuMind#local-review-app)
runs from the GitHub checkout. Select a flagged amount to highlight the
source, inspect the calculation, apply an edit and export JSON or CSV.
The PyPI package provides the SDK and CLI. The web app requires a separate build.

[![DocuMind highlights the printed AED 1,850.00 and explains the calculated AED 1,050.00 total](https://raw.githubusercontent.com/amyLite/DocuMind/main/docs/review-example.png)](https://github.com/amyLite/DocuMind#review-a-mismatch)

## Supported inputs and troubleshooting

- Use one English invoice or single-account deposit statement per file.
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
