# DocuMind Extract

Extract fields, line items and signed transactions from English invoices and
bank statements on your own machine. Each observed value includes its source
text, page number and bounding box. Financial checks use decimal arithmetic
and explain discrepancies without changing the original observations.

**Developer preview** · Python 3.11+ · Apache-2.0 · Offline scanning

## Install

Use a virtual environment. For PDFs with selectable text, install the core SDK.

```sh
python -m pip install --pre documind-extract
```

For scanned pages and PNG or JPEG images, install the optional RapidOCR runtime
and its bundled model files on a supported platform.

```sh
python -m pip install --pre "documind-extract[ocr]"
```

## Scan from the terminal

```sh
documind scan invoice.pdf --type invoice
documind scan statement.pdf --type bank_statement --locale en-GB
documind scan invoice-scan.png --type invoice --ocr rapidocr
```

The CLI writes JSON to standard output. Run `python -m documind_extract scan --help`
for all options. Protect any saved results just as you would the source documents.

## Use the Python SDK

```python
from documind_extract import DocumentScanner

result = DocumentScanner().scan("invoice.pdf", document_type="invoice")
print(result.status, result.review_reasons)
for check in result.checks:
    if check.outcome == "fail":
        print(check.id, check.calculation)
```

With the OCR extra installed, pass `ocr="rapidocr"` to `DocumentScanner`.
Pages with usable embedded text can still use native extraction.

## Limits

Use trusted local files. The SDK processes documents in the calling process.
The defaults are one document per file, up to 10 pages and 15 MB. Unsupported
layouts, unclear scans and missing values can produce incomplete results.
All completed scans require human review. Verify any suggested correction
against the source before using it.

The [local review app](https://github.com/amyLite/DocuMind#local-review-app),
examples and benchmarks run from the [source checkout](https://github.com/amyLite/DocuMind).
The Python package installs the SDK and CLI.
