# DocuMind Extract release notes

## 0.1.0a4 · Passports and invoice review

- Scan a TD3 passport identity page and an optional matching address page.
  Compare visible fields with the machine-readable zone and inspect check
  digits. [Passport guidance](../README.md#passport-review) covers supported
  inputs, privacy and the limits of these checks.
- Restrict intake with `DocumentScanner(allowed_document_types=["invoice"])`
  or allow automatic detection. Handle `passport` and `unknown` results
  with schema 1.1. Invoices and statements continue to use schema 1.0.
- Check invoice identifiers, billing conditions and balances. For a Total
  due mismatch without a listed payment, inspect the calculated amount and
  verify any unlisted credits before applying a correction.
- [Enable local Qwen](../README.md#enable-local-qwen) with `ai="auto"` or
  `--ai auto` for eligible invoice scans. The default remains off.
- Upgrade with `python -m pip install --upgrade "documind-extract[ocr]==0.1.0a4"`.
  Omit `[ocr]` for selectable PDFs. The [browser app](../README.md#local-review-app)
  runs from the repository. Rebuild the frontend and restart the API for
  passport review, the Developer tab and the updated mismatch editor.

## 0.1.0a3 · Invoice tables, coverage and local model setup

- Inspect original invoice headers and rows in `ScanResult.tables`. Use
  `links` for cross-page references and `coverage` to see what was checked.
- Review evidence in the Tables tab and recheck corrected charges. The SDK
  uses explicit billing terms where supported and retains uncertain OCR
  alternatives. All scans still require review.
- Install the SDK and CLI with `python -m pip install documind-extract==0.1.0a3`.
  Use `uvx --from documind-extract==0.1.0a3 documind-install` for the optional
  Qwen environment. Qwen is available for experiments outside the scanner.
- Restart long-running local API processes and rebuild the web app after an
  upgrade. Older API processes can reject the new scan fields. Existing
  drafts can be read, but new evidence requires a fresh scan.

### Standalone installer

The [standalone installer](../README.md#install-documind-with-a-local-model)
bundles the SDK wheel and installs the platform runtime and verified Qwen
weights during setup. Build both distributions in an empty directory with
`python -m build --outdir dist/standalone`, then run
`python -m benchmarks.artifacts dist/standalone`. Share the resulting
`documind-setup.pyz` and verify its checksum against `SHA256SUMS`.
The release workflow tests the installer on Windows, Linux and macOS before
publishing the wheel and source archive to PyPI. The zipapp is a separate
workflow artifact. No model binaries are distributed in these archives.

## 0.1.0a2 · Documentation update

The [PyPI guide](https://pypi.org/project/documind-extract/0.1.0a2/) now
includes downloadable samples, Python and CLI examples, expected results,
a review screenshot and links to the GitHub repository. This release updates
documentation and package metadata. The SDK, CLI behavior, dependencies and
JSON schema are unchanged from 0.1.0a1.

## 0.1.0a1 · M7 developer preview

17 December 2026 · [Setup](../README.md#run-locally) · [Review app](../README.md#local-review-app) · [Limits](../README.md#extraction-limits)

Every completed scan requires human review. The preview preserves the M6
extraction rules and JSON schema `1.0`. Existing scan JSON needs no migration.
The synthetic [invoice](../tests/fixtures/synthetic/clean.pdf) and
[annotated values](../tests/fixtures/synthetic/clean.json) show how to check
normalized fields against the printed document.

## What matched

| Input | Files / pages | Critical fields | All fields | Rows | Whole tables |
|---|---:|---:|---:|---:|---:|
| Native invoices | 20 / 22 | 98/100 | 146/148 | 28/28 | 17/17 |
| Native deposit statements | 3 / 4 | 21/21 | 21/21 | 8/8 | 3/3 |
| Invoices rasterized at 200 dpi, RapidOCR | 12 / 14 | 60/60 | 92/92 | 15/15 | 9/9 |

The two misses were supplier names on `frames` and `panel`. Both belong to the
four-invoice test split. Its score was **18/20 critical and 26/28 overall**.
Development scored 60/60 and 92/92 across 12 invoices. Calibration scored
20/20 and 28/28 across four. The ten invoice layouts stay in one split each.

| Invoice quality | Native fields | RapidOCR fields |
|---|---:|---:|
| Clean | 89/90 | 62/62 |
| Faint | 30/30 | 16/16 |
| Skewed | 27/28 | 14/14 |

Invoice ID, issue date, currency, subtotal, tax and total each matched 20/20
native invoices. Suppliers matched 18/20. Paid and due amounts each matched
4/4 annotated cases. Bank, masked account reference, currency, both period
dates and both balances each matched 3/3 statements. Missing values count as
errors. A printed amount can match the annotation and still fail arithmetic.

Rows match one-to-one in printed order. Invoice rows require the description
and amount. Statement rows require both dates, description, reference, signed
amount, balance, currency and source page. Each group had 100% row precision,
recall, amount and sign accuracy on the rows above. Whole tables include files
with expected or predicted rows. The conflicting invoice and the missing
transaction example both triggered the expected warnings.

All 20 native invoices, three statements and 12 rasterized copies returned
`review`. There were zero rejections, failures or acceptances. Automated
coverage was 0%. With no accepted files, the accepted error rate and its
confidence interval are undefined. Manual review time was not measured.

## Speed and memory

Apple M1, eight logical CPUs, 8 GiB RAM, macOS arm64 (Darwin 27.2.0), Python
3.11.1. Measured locally on the M7 working tree based on `13d5be5`.
The run used pdfplumber 0.11.11, pypdfium2 5.15.2, Pillow 13.0.0, Pydantic
2.14.4, ReportLab 4.5.1, RapidOCR 3.10.1 and ONNX Runtime 1.32.0.

| Warm run | Workers | Scans | Document p50 / p95 ms | Per page p50 / p95 ms | Docs/s | Peak MiB per worker | Retries |
|---|---:|---:|---:|---:|---:|---:|---:|
| Native invoices | 1 | 60 | 5.4 / 8.8 | 5.3 / 6.1 | 171.7 | 57.2 | 0 |
| Native invoices | 2 | 60 | 5.5 / 9.0 | 5.4 / 6.2 | 332.5 | 55.5 | 0 |
| Statements | 1 | 9 | 8.2 / 19.1 | 7.3 / 9.6 | 96.2 | 53.2 | 0 |
| Statements | 2 | 9 | 14.2 / 16.1 | 7.9 / 16.1 | 159.2 | 57.3 | 0 |
| RapidOCR | 1 | 36 | 746.7 / 1390.0 | 709.8 / 959.6 | 1.17 | 634.8 | 3 |
| RapidOCR | 2 | 36 | 895.0 / 1564.0 | 801.8 / 1028.1 | 2.01 | 588.3 | 3 |

Five fresh processes per group each scanned the first sample once. Cold p50 /
p95 in milliseconds was 17.5 / 29.1 for the clean invoice, 21.4 / 26.4 for
the two-page statement and 1255.9 / 2026.6 for the rasterized clean invoice.
This includes lazy model setup and excludes interpreter startup. In separate
fresh processes, repeating the first invoice page 1, 5 and 10 times peaked
at 52.5, 54.4 and 54.2 MiB for native text and 396.1, 472.5 and 523.8 MiB
for OCR. RSS is per process. Swap and system-wide memory were not measured.

Each warm worker scanned five warm-ups before a synchronized start. Each
worker count processed three shuffled passes in total (seed 42). Only the
first single-worker pass counts toward accuracy. Latency measures the SDK
scan from in-memory bytes, excluding corpus preparation, uploads and UI.
Per-page time divides each scan by its page count before computing nearest-rank
percentiles. Throughput includes scoring. One-worker OCR stage p95 times were
32.7 ms for rendering, 74.2 ms for preprocessing, 1281.6 ms for recognition
and 29.8 ms for the three retries. Stage percentiles are independent.

## Reproduce the run

Follow [the benchmark commands](../README.md#release-benchmark). The
[v1 lock](../benchmarks/evaluation-v1.json) covers 23 PDFs, one rotated PNG
used in testing, two CSVs and four JSON annotation files. Its SHA-256 is
`7d883c7adf1e1ce752cf8c1da2356560de28b150e8ddbb94d8f32c36e59af367`.
The generated report includes runtime and model versions, input hashes,
per-field scores, misses, stage timings and outcomes. The command fails on
input drift, scan failures, inconsistent scores, missing review safeguards
or loss of the known mismatch warnings. Inspect accuracy separately.

## Scope and limitations

- All sources are synthetic and English. OCR reuses 12 development invoices.
  The three AED statements exercise one deposit layout in forward order,
  reverse order and with a gap. These are regression checks. They cannot
  establish real-world performance or justify automatic acceptance.
- Invoice currencies in this run were AED, CAD, EUR, GBP and USD. For ambiguous
  slash dates select `en-US` or `en-GB`. See [currency precision and input
  limits](../README.md#extraction-limits).
- Phone photos, handwriting, bilingual forms, scanned statements, credit cards
  and loans have no release accuracy estimate. Unlabeled suppliers and custom
  charge columns can be missed. Offsetting missing transactions can escape
  reconciliation. Verify suggested corrections against the document.
- Linux was used for installation checks only. Timing on shared runners can
  vary. These measurements do not estimate hosting cost.

## Build and check a local preview

From a checkout with an active Python 3.11+ environment, use an output directory
containing only one build version. The build creates a wheel from the source
archive. The app and its OpenAPI generator live in the checkout.

```sh
python -m pip install -e '.[dev,server]'
python -m apps.api.schema
python -m build --outdir dist/pypi
python -m benchmarks.artifacts dist/pypi --openapi apps/web/openapi.json
(cd dist/pypi && shasum -a 256 -c SHA256SUMS)
clean=$(mktemp -d)
python -m venv "$clean/core"
"$clean/core/bin/python" -m pip install dist/pypi/*.whl
"$clean/core/bin/python" -m pip check
"$clean/core/bin/python" -I tests/verify_install.py
```

The archive check compares SDK files and the model manifest with the checkout,
verifies frozen inputs in the source archive and writes the scan JSON Schema,
OpenAPI document and file checksums. The clean install check blocks Python
socket connections and checks SDK imports, masking, JSON round trips, invoice
corrections and statement reconciliation. Core wheel checks ran on macOS arm64
(Python 3.11.1) and Linux aarch64 (Python 3.11.18) with pre-downloaded
dependencies and package indexes disabled. The Linux container had no network.
The optional server and RapidOCR paths were tested separately on macOS.

## Distribution notes

The distribution is `documind-extract`. Import `documind_extract` in Python
or use the `documind scan` command. The earlier local builds named `documind`
are obsolete. The [PyPI project named documind](https://pypi.org/project/documind/)
is unrelated. See the [publishing guide](https://github.com/amyLite/DocuMind/blob/main/docs/publishing.md)
for the first upload and subsequent releases.

The original code and synthetic fixtures use [Apache-2.0](../LICENSE). The
wheel includes the SDK and [model metadata](../models/manifest.json). It
contains no OCR weights, user documents or review app. Install
[optional runtimes and models](../README.md#compare-ocr-engines) separately
before offline scanning.

| Component | Upstream license information |
|---|---|
| Pydantic, pdfplumber, Pillow, pypdfium2 | MIT, MIT, MIT-CMU, and BSD-3-Clause or Apache-2.0 respectively. PDFium has additional third-party notices. |
| RapidOCR, ONNX Runtime, PaddlePaddle | Apache-2.0, MIT, Apache-2.0. The model manifest records weight identifiers, sources, checksums and declared licenses, including Tesseract data. |
| FastAPI, Uvicorn, python-multipart, psutil | MIT, BSD-3-Clause, Apache-2.0, BSD-3-Clause respectively. |
| React, React DOM, PDF.js, Lucide, Inter | MIT, MIT, Apache-2.0, ISC and OFL-1.1 respectively. |

This inventory covers direct components. Before redistributing bundled runtimes,
weights, fonts or browser assets, review the exact versions, transitive notices
and asset rights. See [contributing](../CONTRIBUTING.md) and
[private security reporting](../SECURITY.md).
