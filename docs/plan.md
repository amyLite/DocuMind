# DocuMind

> Development plan for an open-source Python library and web application that extract verifiable data from short financial documents.

## First release

Start with English invoices, one document per file, 1–10 pages. Deliver the same structured result through a Python call, a local HTTP endpoint and a browser review screen. Build bank statements as the second extraction module.

|Decision|Reason|
|---|---|
|Digital PDFs first|Read words and coordinates directly. A clean invoice should need neither image rendering nor a model call.|
|CPU by default|Use the 8 GB Apple M1 as the development baseline. Measure Linux deployment costs separately.|
|Evidence for every value|Show the source region and original text. Hold uncertain totals for review before downstream use.|
|Local processing|Bundle or preinstall approved model assets. Keep document bytes and extracted values off external services.|

## Reading guide

|Pages|What to use them for|
|---|---|
|02–04|Follow the architecture, select engines and place files in the repository.|
|05–07|Define the SDK, invoice fields and bank transaction logic.|
|08–09|Build the API, reviewer interface and data handling controls.|
|10–11|Measure accuracy, processing time, memory and operating cost.|
|12–14|Run the milestones in Codex, publish a release and check sources.|

> The first proof is one synthetic invoice processed from a clean installation. Its total must link back to the page, and a conflicting total must trigger review.

# System architecture

> One Python pipeline owns extraction and validation. The API handles uploads and process limits. The web application displays results and records corrections.

```mermaid
flowchart TD
 A[Python SDK] --> C[Inspect each page]
 B[Browser via FastAPI] --> C
 C --> D[Native text]
 C --> E[Image OCR]
 D --> F[Merge evidence and parse]
 E --> F
 F --> G[Reconcile and validate]
 G -->|Retry once| E
 G --> H[Accepted]
 G --> I[Human review]
```

## What crosses each boundary

|Boundary|Contract|
|---|---|
|Input to router|Bytes, detected type, page count, limits, optional type hint and locale. Return an explicit error for invalid inputs.|
|Router to extractors|A page with words, bounding boxes, source method and coordinate transforms. Merge native and OCR spans without duplicates.|
|Extractor to validator|Typed candidates, source references and alternatives. Keep the original observation separate from the normalized value.|
|Validator to caller|Versioned JSON containing fields, checks, warnings, status and timings. Allow one targeted retry before review.|

> Keep UI, database and web framework imports outside the core package. A Python caller must be able to scan a local PDF without starting a server.

# Page routing and OCR

> Choose the least expensive reliable path on each page. A PDF may have a digital header, a photographed invoice body and an obsolete hidden text layer.

## Routing decisions

|Observation|Processing rule|
|---|---|
|Readable digital text|Start with pdfplumber. Check printable text, plausible word geometry, duplicated layers and coverage of key regions. Preserve reading order and coordinates.|
|Image-only page|Render at 200 dpi initially with pypdfium2. Correct orientation and deskew only when indicated. Cap decoded pixels before allocating large images.|
|Mixed or suspect text|OCR uncovered image regions. Compare overlapping spans by text and position. Preserve disagreements as candidates for review.|
|Uncertain amount|Retry the crop once at higher resolution from the original, with padding for signs and digits. A second disagreement goes to review.|
|Wrong or unknown type|Compare invoice labels against transaction headers and balances. A type hint selects a parser but cannot override contradictory evidence.|

## Engine selection experiment

Compare PaddleOCR mobile models, RapidOCR with ONNX Runtime and Tesseract on identical crops and full pages. Record the recognition weights as well as the runtime. Two runtimes using the same weights are correlated evidence.

Use Pillow for decoding and OpenCV for selective corrections. Retain the inverse transform after rotation, cropping or perspective correction so every highlight maps to the original page.

## Runtime budget

Start with one warm worker and one page in memory per job. Use separate processes for parallel PDFium operations [1]. Test native Apple Silicon installs before selecting dependency versions. Pin the winning runtime and weight checksum in a model manifest.

> The [M8–M12 baseline](phase-2.md) uses no LLM. Keep native extraction lightweight and OCR
> optional. Match labels using text and layout, verify amounts using explicit
> rules and leave ambiguous values for human review. Measure precision, recall,
> speed and installation size together.

# Repository structure

> Use one repository with an installable Python core. Create directories as the relevant milestone begins. Each line below names a proposed file or directory.

```
documind/
  pyproject.toml                # build, extras, CLI, lint and test settings
  README.md                     # install, usage, sample and limitations
  AGENTS.md                     # Codex scope, commands and quality gates
  LICENSE
  SECURITY.md
  CONTRIBUTING.md
  .github/workflows/
    ci.yml                      # wheel install, tests, lint and type checks
    benchmark.yml               # controlled runner, no private inputs
  src/documind_extract/
    __init__.py                 # public exports
    scanner.py                  # DocumentScanner, orchestration and limits
    schemas.py                  # Page, Span, Field, Check, ScanResult
    errors.py
    cli.py                      # scan, models, serve
    ingest/                     # inspect.py, native.py, render.py, geometry.py
    ocr/                        # base.py, preprocess.py, adapters/, retry.py
    extract/                    # classify.py, amounts.py, dates.py, tables.py
      invoice/                  # header.py, totals.py, items.py
      statement/                # account.py, rows.py, balances.py
    validate/                   # invoice.py, statement.py, decision.py
    export/                     # json_io.py, csv_io.py
  apps/
    api/                        # main.py, workers.py, limits.py, tests/
    web/                        # React, TypeScript, package.json, src/, e2e/
  models/manifest.json          # versions, hashes, licenses, download URLs
  tests/
    fixtures/synthetic/         # public examples and expected JSON only
    unit/
    integration/
    regression/
  benchmarks/                   # manifest.py, run.py, metrics.py, reports/
  examples/                     # invoice.py, statement.py, curl.md
  docs/                         # architecture, schemas and decisions
  deploy/                       # Dockerfile, compose.yaml
```
## Dependency rules

The API imports the public SDK. The web client consumes its OpenAPI schema. Extractors use shared span types and an OCR adapter interface. Keep OCR, server and development dependencies optional. Package the server entry point explicitly if shipping a serve command.

> Ignore local scans, outputs, credentials, model binaries and private benchmarks in Git and Docker builds. Inspect the wheel and source archive before publishing.

# Python SDK and result schema

> Freeze the contract before optimizing models. These are proposed interfaces for implementation. Package names and commands have yet to be published.

```
from documind_extract import DocumentScanner

scanner = DocumentScanner(offline=True, max_pages=10)
result = scanner.scan("invoice.pdf", document_type="invoice")
if result.status == "accepted":
    print(result.fields["total"].value)
else:
    print(result.review_reasons)
```
## Example JSON excerpt for an uncalibrated result

```
{
  "schema_version": "1.0",
  "document_type": "invoice",
  "status": "review",
  "review_reasons": ["uncalibrated_policy"],
  "fields": {
    "total": {
      "raw": "AED 1,050.00", "value": "1050.00", "currency": "AED",
      "page": 1, "bbox": [0.62, 0.81, 0.90, 0.85],
      "source": "native", "confidence": null
    }
  },
  "checks": [{"id": "invoice_sum", "outcome": "pass"}]
}
```
|Contract|Implementation details|
|---|---|
|Inputs|Accept a path or bytes. Support PDF, PNG and JPEG. Allow auto, invoice and bank_statement modes as their parsers ship.|
|Coordinates|Use one-based pages and normalized left, top, right, bottom in the displayed upright page. Store multiple spans for wrapped values.|
|Values|Use Decimal internally and strings in JSON for money. Preserve currency and signs. Use ISO dates internally. Leave ambiguous dates unresolved without a locale.|
|Result|Include page methods, engine version, field candidates, line items or transactions, checks, reasons and timings. Missing values are null, never zero.|
|Failure|Raise typed errors for invalid inputs, limits or unavailable engines. A completed extraction returns accepted or review. Partial results always require review.|

# Invoice extraction

> First solve a concrete failure mode. An invoice can contain a subtotal, gross total, amount paid and balance due. Picking the largest number is unsafe.

## Extraction sequence

|Step|Implementation|
|---|---|
|01   Header|Detect vendor and customer blocks separately. Find invoice number, issue date, due date, currency and tax ID. Avoid confusing purchase order numbers with invoice IDs.|
|02   Candidates|Group words into rows by vertical overlap. Match aliases such as “Grand total” and “Total incl. VAT”. Rank nearby amounts using alignment, distance and section.|
|03   Table|Infer columns from headings and aligned numbers. Merge wrapped descriptions. Remove repeated headers across pages. Keep source spans for each cell.|
|04   Amounts|Extract quantity, unit price, net amount, discount, tax, fees, gross total, payments and remaining balance separately. Respect tax-inclusive labels.|
|05   Checks|Reconcile item sums and totals when the required components exist. Use currency precision and a documented rounding policy. Missing evidence gives an unknown check.|

## Worked example

|Observed amounts in AED|Expected interpretation|
|---|---|
|Net 1,000.00 • VAT 50.00|Expected gross is 1,050.00 when tax is excluded from net.|
|Paid 200.00 • Due 850.00|The remaining balance is 850.00. Store 1,050.00 as gross.|
|OCR reads gross as 1,850.00|Retry the gross region. If unresolved, retain the observed value and record a mismatch. Never manufacture a replacement.|

## Conditions for automatic acceptance

Require a supported layout and policy, unambiguous invoice ID, supplier, issue date, currency and gross total, passing applicable checks and sufficient calibrated evidence. Review credit notes, mixed currencies and unclear tax treatment until explicitly supported.

> Regression cases should include duplicate totals, a faint decimal point, a minus sign, an ambiguous date, a split table and a discount already included in the net amount.

# Bank statement extraction

> Start with single-account statements in one currency and explicit balances. Support both separate debit and credit columns and one signed amount column.

## Reconstruct rows before reconciling

|Stage|Rule|
|---|---|
|Identify the account|Capture bank, masked account reference, currency, statement period and opening and closing balances. Avoid retaining full identifiers by default.|
|Find columns|Learn date, narrative, reference, amount and balance positions from each page header. Handle value date and posting date separately.|
|Build transactions|Anchor on a date plus a plausible amount. Join narrative continuations by alignment. Exclude repeated headers, footers and carried balances. Keep page and row order.|
|Normalize signs|Use a positive credit and negative debit for deposit accounts. Preserve raw DR, CR, parentheses and signs. Reject inconsistent conventions.|
|Check ordering|Detect reverse chronological statements before reconciliation. Preserve same-day ordering. Test plausible ordering against observed balances and review ambiguity.|

## Example ledger in AED

|Entry|Signed amount|Running balance|
|---|---|---|
|Opening balance|—|2,000.00|
|Card purchase|−125.50|1,874.50|
|Refund|+25.00|1,899.50|
|Closing balance|—|1,899.50|

For each chronological row, compare its printed balance with the preceding balance plus the signed amount. Independently compare opening balance plus all movements with closing balance. Both checks can miss offsetting errors, so also test row completeness.

## Stop conditions

Flag missing pages, unexplained gaps, a detached sign, ambiguous debit direction or balances that cannot be reconciled. Keep identical legitimate purchases as separate rows. Defer credit cards, loans and multi-account statements to separate policies.

> Release the statement parser independently. A successful invoice benchmark supplies no evidence about transaction accuracy.

# API and review workspace

> Keep the first deployment local and synchronous. The browser sends one file to the same machine running the API. Users can also bypass the UI and call the SDK.

## Proposed FastAPI routes

|Route|Request and response|
|---|---|
|POST /v1/scan|Multipart file plus document_type and optional locale. Return 200 with ScanResult for both accepted and review. No persistent job record by default.|
|GET /health/live|Check server responsiveness without invoking a model.|
|GET /health/ready|Report enabled capabilities and whether required assets are present. Keep host paths and document details private.|
|Error responses|413 for size limits, 415 for unsupported formats, 422 for damaged or encrypted files, 429 for worker saturation and 503 for a missing required engine.|

## Reviewer workflow

|Screen|Required behavior|
|---|---|
|Upload|Show accepted file types, limits and processing destination. Allow a synthetic demo invoice. Display actual processing stages or an indeterminate progress indicator.|
|Inspect|Use React and TypeScript. Render the original locally with a PDF viewer or image element. Show extracted fields alongside it. Selecting a value highlights its source at any zoom.|
|Resolve|List missing fields, conflicts and failed checks first. Allow keyboard navigation, edits and a reset to the original observation. Recompute dependent checks through shared Python logic.|
|Export|Download JSON with evidence or CSV with one row per item or transaction. Mark draft exports clearly. Export reviewed changes with original values and correction provenance.|

## Corrections without a document database

Add POST /v1/validate for a bounded result and an edit list. Recompute checks server-side and return a corrected copy. Treat client evidence as untrusted. Keep human review separate from machine acceptance. Re-scan originals before any trusted automated posting.

> End-to-end test: upload the synthetic mismatch, select the flagged total, verify the highlight, correct it, check recalculation, download the result and clear the session.

# Privacy and deployment

> Treat financial documents as sensitive and file contents as untrusted. Start with an offline single-user installation. Shared hosting requires additional controls.

## Proposed safeguards

|Risk|Control and verification|
|---|---|
|Oversized inputs|Start with 15 MB, 10 pages, 16 megapixels per rendered page and a 60-second job limit. Enforce limits while reading and decoding. Exercise each limit in tests.|
|Malformed files|Check signatures and parser results. Reject encrypted PDFs and unsupported formats explicitly. Run parsing in a restricted worker with a timeout and memory limits [5].|
|Accidental disclosure|Use random request IDs. Log only stage timings, page counts and reason codes. Exclude names, paths, raw OCR text, document previews and account numbers.|
|Residual data|Use per-job private temporary directories. Clean up after success, errors and cancellation. Sweep abandoned directories on startup. Disable response caching and revoke preview URLs.|
|Network access|Bind to loopback, validate origins and hosts and reject wildcard CORS. Install weights explicitly and verify hashes. Test extraction with outbound traffic disabled.|
|Unsafe exports|Escape spreadsheet formulas in untrusted text columns. Keep validated numeric amounts numeric. Render OCR content as plain text. Test malicious filenames and cell text.|

## Deployment profiles

Local SDK: install the wheel and selected OCR extra. Load assets once per scanner. Return a clear setup error if offline assets are absent. No database is required.

Local web: serve compiled frontend assets and API from one origin. Use a bounded worker queue. Package a non-root container with a read-only model directory and writable temporary space.

Shared service: add authentication, TLS, tenant authorization, quotas, isolated storage, deletion schedules and audit controls before admitting external users. Make retention opt-in.

> Use only synthetic or explicitly licensed fixtures in the public repository. Never commit employer documents, internal code, API keys or customer-derived templates.

# Accuracy and confidence

> A confidence number is useful only when its relationship to real errors has been measured. Start in review mode and record why each decision was made.

## Evaluation corpus

Start with 20 synthetic invoices covering 10 layouts. Add clean, skewed and faint variants. Keep variants from one source together. Verify every expected amount, field and table row independently of extraction code.

Expand toward 1,000 distinct files. Suggested mix: 300 digital invoices, 200 scanned invoices, 100 invoice photos, 200 digital statements, 100 scanned statements and 100 difficult or unsupported cases. Tag language and layout separately.

Split by supplier or bank layout family before tuning. Use 60% for development, 20% for calibration and 20% as a locked test. Include legally usable real examples before making real-world claims. Keep bilingual cases in a separate report until supported.

## Metrics to publish by document type and input quality

|Measure|How to count it|
|---|---|
|Critical field accuracy|Correct normalized required values divided by expected values. Count omissions as failures. Report amount, currency, ID, dates and balances separately.|
|Accepted error rate|Accepted documents with any wrong critical field divided by accepted documents. Report counts, confidence intervals and automatic coverage together.|
|Table quality|Match rows one-to-one by annotated position and content. Report row precision and recall, exact amount and sign accuracy, and whole-table correctness.|
|Operational outcome|Report reviewed, rejected and failed files separately. Include average review time. Do not remove difficult files from the denominator.|

## Confidence policy

Use raw OCR score, label proximity, ambiguity, source quality and reconciliation results as features. Calibrate on held-out labels. Compare predicted and observed correctness by score band. Leave confidence null for unsupported groups.

> Aspirations: 99% critical field accuracy and 97% overall. With zero errors among 300 independent accepted files, the one-sided 95% upper error bound is still about 1%. Expand testing before making stronger claims.

# Latency and cost

> Compare complete workflows on the same files. Basic text recognition and structured invoice extraction perform different amounts of work.

## Performance hypotheses

|Metric|Initial target and measurement|
|---|---|
|Digital PDF|Warm p95 below 200 ms per page on the M1. Measure parsing, extraction and validation together. Count OCR fallback in the digital cohort.|
|Scanned invoice|Warm p95 below 2 seconds per page. Record rendering, preprocessing, model inference and retry time individually.|
|Memory|Aim for a single worker below 2 GB peak resident memory. Check 1-, 5- and 10-page files for growth and swapping on the 8 GB machine.|
|Infrastructure|Aim below USD 1 per 1,000 submitted pages at the stated utilization. Report cost per accepted document separately.|

## Reproducible experiment

Record machine, OS, CPU threads, model checksums, commit and dataset version. Run five cold starts, five warm-up files and three shuffled measured passes. Report p50 and p95 by cohort, total document latency, retries, failures, peak memory and throughput at concurrency 1 and 2.

## Cost model

```
cost per 1,000 pages = 1,000 × monthly processing cost / submitted pages
review cost = reviewed documents × mean review minutes × hourly rate / 60
```
|Illustrative monthly scenario|Cost per 1,000 pages|
|---|---|
|USD 40 server processing 10,000 pages|USD 4.00|
|Same server processing 100,000 pages|USD 0.40|
|Azure Read, illustrative East US estimate [6–7]|USD 1.50|
|Azure prebuilt invoice, same pricing basis [6–7]|USD 10.00|

Include idle compute, storage, retry infrastructure and any fallback charges. Add review and maintenance for total operating cost. At USD 20/hour, one minute of review on 3% of 1,000 single-page invoices already costs USD 10.

> Verify the region and contract before claiming savings. The server scenarios assume sufficient capacity and exclude review. No benchmark or savings result is claimed.

# Build order and acceptance tests

> Work in small pull requests. Every milestone should leave a runnable example or a reproducible test. Unlock the next one only after the listed checks pass.

|Milestone|Deliverable and exit test|
|---|---|
|M0   Contracts|Set up Python 3.11+, pyproject, src layout, versioned schemas, pytest, Ruff and type checks. Build a wheel and import it in a clean environment without OCR or web packages.|
|M1   Digital invoice|Add three synthetic PDFs and reviewed expected JSON. Extract ID, supplier, date, currency and gross total with source boxes. Verify one clean case, one paid-versus-due case and one conflicting sum. No OCR invocation.|
|M2   Benchmark|Expand to 20 invoices. Add a manifest, stage timers, row and field metrics and machine-readable reports. A deliberately wrong expected value must lower the score.|
|M3   Scans|Implement the OCR adapter, model manifest and bounded retry. Compare engines on the same files. Confirm offline operation, rotated highlights and clear missing-model errors.|
|M4   Invoice quality|Add item tables, discounts, tax handling and reconciliation. Test duplicate totals, mixed pages, ambiguous decimal separators and missing amounts. Hold uncertain results for review.|
|M5   Local application|Expose the SDK through FastAPI and the two-pane web UI. Test upload, highlighting, corrections, export and cleanup. Confirm the SDK and API agree on normalized data.|
|M6   Statements|Add the second parser and independent fixtures. Test debit and credit columns, reverse order, page breaks, duplicate purchases and a missing transaction that breaks balances.|
|M7   Release|Freeze the evaluation set, measure performance and run a clean installation on macOS ARM and Linux. Publish limitations and benchmark counts. Keep unvalidated groups in review mode.|

## After the first release

Follow the [Phase 2 development plan (M8–M14)](phase-2.md) to improve precision
and speed on unfamiliar invoices. [M13](phase-2.md#m13-local-ai-for-unresolved-invoice-terms)
now recovers aligned scanned tables, links shipment records, verifies supported
tariffs and reports incomplete results. Optional local Qwen can suggest a
column mapping or interpret one billing clause. Python verifies the source
and calculates each amount. M14 will compare both paths against the frozen
benchmark and unseen suppliers and publish the [remaining limitations](phase-2.md#remaining-limitations-report).
Receipts, standalone purchase orders and mixed Arabic and English layouts
remain candidates for later work.

The [Phase 3 plan (M15–M21)](phase-3.md) covers cross-page invoice
validation, evidence-backed corrections, selective local AI and release gates.
See the [measurements and review-only release decision](phase-3-results.md).

[Phase 4 (M22–M27)](phase-4.md) focuses on adapting to new invoice wording
while preserving speed, source evidence and financial checks.

The [Phase 5 plan (M28–M34)](phase-5.md) covers unfamiliar tables,
unchecked billing conditions, selective local interpretation and review
without repeated OCR. See the [synthetic evaluation and remaining release gates](phase-5-results.md).

[Phase 6 (M35–M43)](phase-6.md) prioritizes the first verified discrepancy,
compact local AI interpretation and complete financial reconciliation.

[Phase 7 (M44–M50)](phase-7.md) adds selectable document types and offline
passport extraction in the development checkout. The review app defaults to
automatic detection. See the [initial results and limits](phase-7-results.md).

> A developer preview can ship in review-only mode. Automatic acceptance requires an explicit, tested risk threshold and sufficient evidence for each supported document group.

# Starting with Codex

> Save the companion Markdown file in the repository as docs/plan.md. Open the repository in Codex and give it the following first task.

## First task to paste

```
Read docs/plan.md. Implement M0 and M1 only. Inspect the repository
first and preserve existing work. Record the agreed commands and scope
in AGENTS.md. Use a src layout, a minimal Python package and pytest.

Define DocumentScanner.scan and the versioned result schema. Support
digital PDF invoices only in this milestone. Use Decimal for money.
Return normalized source boxes and raw evidence for each value.
Keep the default decision in review mode until calibration exists.

Generate three synthetic, selectable-text invoice fixtures and write
independent expected values. Test gross versus amount due, arithmetic
conflicts and a missing or ambiguous field. Include a negative test
for a scanned page when no OCR adapter is installed.

Do not add a web server, OCR weights, hosted APIs or a database.
Build and install the wheel in a clean environment. Run tests, lint
and type checks. Report commands, results, changed files, limitations
and the smallest next task. Stop before M2. Do not publish or push.
```
## Local verification after M1

```
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
python -m pytest -q
python -m ruff check .
python -m mypy src/documind_extract
python -m build
python examples/invoice.py
```
The dev extra should include pytest, Ruff, mypy, build and a fixture generator such as ReportLab. Run the example from the repository root. Separately install the built wheel into a fresh environment outside the checkout to catch missing package data.

> For later tasks, name one milestone, its prerequisites and its exit tests. Ask Codex to report any skipped checks and leave unrelated modules untouched.

# Release checklist and references

> Publish a reproducible developer preview first. Document exactly which input types, layouts and hardware were tested.

## Before a public GitHub release

|Area|Required evidence|
|---|---|
|Installation|Check GitHub and PyPI name availability. Test the wheel, source archive and optional extras. Document first-run model setup and offline use.|
|Licensing|Propose Apache-2.0 for original code. Review each dependency, model weight, training-derived asset and fixture separately. Record attribution and redistribution rights.|
|Quality|Run unit, golden-file, API, browser and offline tests. Block changes that silently accept a known wrong amount. Run speed tests on a consistent runner.|
|Documentation|Publish an anonymized sample, API schema, annotated JSON, supported currencies and locales, known failures, benchmark method and contribution guide.|
|Maintenance|Version the JSON schema separately from the package. Track model revisions, migration notes, release checksums and a private vulnerability reporting route.|

## Implementation references

[1] pypdfium2 Python API and threading constraints

https://pypdfium2.readthedocs.io/en/stable/python_api.html

[2] pdfplumber text coordinates and table extraction

https://github.com/jsvine/pdfplumber

[3] PaddleOCR engine and model options

https://github.com/PaddlePaddle/PaddleOCR

[4] RapidOCR runtime options

https://github.com/RapidAI/RapidOCR

[5] OWASP file upload guidance

https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html

[6] Microsoft Azure regional pricing selector

https://azure.microsoft.com/en-us/pricing/details/document-intelligence/

[7] East US pricing illustration, third-party calculator

https://www.craftwaretech.com/tools/azure-document-intelligence-pricing-calculator
