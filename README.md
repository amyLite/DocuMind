# DocuMind · Invoice, bank statement and passport extraction for Python

Read invoices, bank statements and passport identity pages from **PDF, PNG and JPEG** files.
DocuMind extracts line items and transactions, checks totals and balances,
and highlights the original text behind each value. It runs locally with
optional offline OCR. No API key is required.

[**PyPI · documind-extract**](https://pypi.org/project/documind-extract/) · [Quick start](#quick-start) · [Architecture](#architecture) · [Application workflow](#application-workflow) · [Python SDK and CLI](#sdk-and-cli) · [Local review app](#local-review-app) · [HTTP API](#local-http-api) · [Benchmarks and release notes](docs/release.md)

## Architecture

**New in [0.1.0a4](docs/release.md)** · [Scan a passport](#passport-review),
restrict the document types your application accepts, or [enable local Qwen](#enable-local-qwen)
for unclear invoice headings and billing terms. The [review app](#local-review-app)
also includes a Developer tab with setup guides, examples and benchmarks.

DocuMind reads selectable PDF text directly. With OCR enabled, it reads image
regions locally and keeps the source location for each field. The scanner
routes each document to its own checks. Only invoices can use the optional
Qwen fallback. Python verifies the evidence and calculates the amounts.

```mermaid
flowchart TD
    Input["PDF, PNG or JPEG"] --> Page{"Page content?"}
    Page -->|Selectable text| Native["Read native PDF text"]
    Page -->|Mixed| Mixed["Keep native text and<br/>OCR scanned regions"]
    Page -->|Image only| OCR["Prepare the image<br/>and run offline OCR"]
    Native --> Evidence["Map text to pages<br/>and bounding boxes"]
    Mixed --> Evidence
    OCR --> Evidence

    Evidence --> Kind{"Auto-detect or verify selected type<br/>and check allowed types"}
    Kind -->|Unclear| Retry["Return unknown for review<br/>Ask for a type or clearer input"]
    Kind -->|Disabled or conflicting| Stop["Stop before field extraction"]
    Kind -->|Passport| Passport["Read visible identity fields and TD3 lines"]
    Passport --> MRZ["Check digits, dates and agreement locally"]
    MRZ --> Back{"Second page?"}
    Back -->|No| Result
    Back -->|Yes| Match{"Address page with matching passport number?"}
    Match -->|Yes| Family["Read family, address and previous passport fields"]
    Match -->|No| Stop
    Family --> Result
    Kind -->|Invoice| Signals["Check headings, billing labels,<br/>charge rows and totals together"]
    Signals --> Rules["Separate measurements, charges and summaries<br/>Check headings against rows and terms"]
    Kind -->|Bank statement| Statement["Read transactions and<br/>reconcile balances"]

    Rules --> First["Check arithmetic, service terms and totals separately"]
    First --> Route{"Unresolved column<br/>or billing term?"}
    Route -->|No| Validate
    Route -->|Unsupported, ambiguous or AI off| Gap
    Route -->|Eligible and AI enabled| Preview["Show preliminary results in the app"]
    Preview --> Context["Select candidate headings<br/>or one short clause"]
    Context --> LLM["Local LLM · Qwen2.5-1.5B<br/>Suggest column roles, a tariff category<br/>or a billing interpretation"]
    LLM --> Verify{"Does Python verify the mapping<br/>against printed rows or terms?"}
    Verify -->|Yes| Validate["Link waybills and shipment records<br/>Check rates, amounts, payments and totals"]
    Verify -->|No, timeout or unavailable| Gap["Flag unresolved items<br/>for human review"]
    Gap -->|Check supported items| Validate
    Validate --> Coverage["Report mismatches and coverage gaps"]
    Coverage -->|Calculation available| Suggest["Show printed and calculated amounts,<br/>difference and calculation basis"]
    Suggest --> Result
    Coverage -->|Other checks| Result["JSON with evidence<br/>and check results"]
    Statement --> Result
    Result --> Review["Human review"]
    Review -->|Apply or reset| Edit["Keep the original evidence<br/>and rerun checks on the draft"]
    Edit --> Review
    Review -->|Export in the web app| Export["Redacted passport JSON by default<br/>Financial JSON or CSV"]

    classDef source fill:#e6f4ff,stroke:#3975a3,color:#143654
    classDef check fill:#dff6ee,stroke:#198371,color:#104c42
    classDef review fill:#fff2d6,stroke:#ba812b,color:#704605
    classDef ai fill:#eee8ff,stroke:#7953ba,color:#392267
    class Input,Native,Mixed,OCR,Evidence source
    class Route,Context,LLM,Verify ai
    class Validate,Statement,MRZ,Coverage,Result check
    class Review,Edit,Gap,Suggest review
```

For example, a shipment has six days in storage. Its terms say “1 complimentary
day followed by 14.00/day up to 42.00 per shipment.” Once the three values
are verified, Python calculates `min((6 − 1) × 14, 42) = 42`. An ambiguous
waybill, currency conflict or unsupported exception leaves the rule unresolved.

[Current scan workflow](#application-workflow) · [Phase 3 validation](docs/phase-3-results.md) · [Phase 4 wording and speed](docs/phase-4.md) · [Phase 5 evaluation](docs/phase-5-results.md)

## Choose an installation

Use Python 3.11+ with virtual environment support. **No Git clone is needed**
for the SDK, CLI or model installer. [The browser app](#local-review-app)
runs from a checkout and requires a separate build.

| What you need | Install command |
|---|---|
| Selectable PDF text, tables and financial checks | `python -m pip install documind-extract==0.1.0a4` |
| All of the above plus local OCR for images and scanned PDFs | `python -m pip install "documind-extract[ocr]==0.1.0a4"` |
| SDK, CLI and local Qwen for invoice interpretation | `uvx --from documind-extract==0.1.0a4 documind-install` |

Use a virtual environment for either pip command. Choose OCR if you need to
read scanned pages.
The [model installer](#install-documind-with-a-local-model) sets up a separate
environment and does not include OCR.

## Quick start

Use Python 3.11+ in a virtual environment. Install the developer preview and
download a [synthetic invoice](tests/fixtures/synthetic/binding.pdf) with two charges.

```sh
python -m pip install documind-extract==0.1.0a4
curl -fL https://raw.githubusercontent.com/amyLite/DocuMind/main/tests/fixtures/synthetic/binding.pdf -o binding.pdf
documind scan binding.pdf --type invoice
```

Use the same file in Python to see the extracted amounts and their source page.

```python
from documind_extract import DocumentScanner

invoice = DocumentScanner().scan("binding.pdf")
for row in invoice.line_items:
    print(row["description"].value, row["amount"].value)

total = invoice.fields["total"]
print(total.currency, total.value, "on page", total.page)
```

```text
Hard cover 25.00
Spine 5.00
GBP 36.00 on page 1
```

The two charges add up to GBP 30.00 before tax. For your own documents,
[check for missing or ambiguous fields](#reading-a-result) before using the
values. Every completed scan in this preview requires human review.

| Task | Example |
|---|---|
| [Extract invoice line items](#inspect-line-items) | Read descriptions, quantities, unit prices, discounts and tax. |
| [Scan an image or mixed PDF](#check-which-pages-used-ocr) | Enable RapidOCR and inspect how each page was processed. |
| [Reconcile a bank statement](#bank-statements) | Trace signed transactions and running balances across pages. |
| [Review a mismatch](#review-a-mismatch) | Compare a printed total with the calculation and export reviewed JSON or CSV. |
| [Run a benchmark](#release-benchmark) | Reproduce synthetic accuracy and latency measurements. |

## Table discovery and verification

The SDK and CLI expose invoice tables, cross-page links and validation coverage. A table retains its printed headings, rows and empty cells.
A matching identifier can connect a charge to a separate reference table.
See the [layout tests and limitations](docs/phase-2.md#table-discovery-and-verification).

The **Tables** tab shows original column names and readings, including
reference tables that are separate from billable items. Select a cell to see
its location. A linked ID can take you to the corresponding reference page.
The **Checks** tab explains the calculations and reports gaps in coverage.
A row counts as individually checked when at least one row-level calculation
could run. This does not certify every contractual condition.

```python
from documind_extract import DocumentScanner

scan = DocumentScanner().scan("binding.pdf")
for table in scan.tables:
    print(table.page, table.role, [header.raw for header in table.headers])
    for row in table.rows:
        print([cell.raw if cell else None for cell in row])

if scan.coverage:
    print(scan.coverage.checked_rows, "of", scan.coverage.charge_rows)
    print(*scan.coverage.gaps, sep="\n")
```

Table discovery uses text positions and alignment. Only recognized financial
roles and explicit, supported terms drive calculations. An unclear rule or
conflicting reference requires review. The SDK runs locally with AI off by default.

On the sample above, both charges contribute to the subtotal. Neither row
prints a quantity or a unit price, so the result reports **0 of 2** rows
individually checked. A passing subtotal alone cannot verify each price.

## Application workflow

1. **Read each page.** Use selectable PDF text when available. With OCR
   enabled, process image-only pages or combine native text with a scanned
   region. An image that needs OCR raises `EngineUnavailableError` when no
   engine is configured.
2. **Select the document type.** Auto-detect uses document evidence. A
   manual choice still checks for conflicts. Passport review compares
   the visible details with the machine-readable zone (MRZ). For invoices,
   cross-check unfamiliar invoice headings against
   billing labels, charge tables or totals. Keep measurements, charges and
   summary tables separate. Each observation retains its page and position.
3. **Resolve unclear labels.** With [local AI enabled](#enable-local-qwen),
   DocuMind can ask Qwen for one mapping. Verified mappings use the original
   cells. An ambiguous answer leaves a gap for the reviewer.
4. **Check the amounts.** Compare line calculations, totals, payments and
   supported billing rules, or reconcile statement balances. On invoices,
   the scanner can retry up to two uncertain OCR amounts using cropped
   images. Conflicting readings remain available for review.
5. **Inspect the result.** The SDK and CLI return JSON-compatible data with
   `status="review"`. Check failures, unknown outcomes and invoice coverage
   gaps. If OCR fails to read a later invoice page, inspect the partial
   result. A passing calculation can still use the wrong printed quantity.
6. **Review and export.** Use [the browser](#review-a-mismatch) or
   `review_document` to record corrections and rerun checks. The browser
   offers JSON and, for financial documents, CSV rows for a spreadsheet.

## Install DocuMind with a local model

For optional invoice interpretation, install [uv](https://docs.astral.sh/uv/getting-started/installation/)
and run this command in PowerShell or a macOS or Linux terminal.

```sh
uvx --from documind-extract==0.1.0a4 documind-install
```

Setup installs the SDK, CLI and [llama-cpp-python](https://github.com/abetlen/llama-cpp-python)
in `.documind/venv` under your home directory. It downloads the
[1.12 GB Qwen2.5-1.5B-Instruct Q4_K_M file](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/blob/91cad51170dc346986eccefdc2dd33a9da36ead9/qwen2.5-1.5b-instruct-q4_k_m.gguf),
checks its size and SHA-256 digest, and runs a short local inference test.
Rerun the command to retry a failed install. Verified weights are reused.
Pass `--venv PATH` to choose a destination.

| Platform | Runtime | Verify the installation |
|---|---|---|
| Windows x64, PowerShell | CPU | `& "$HOME\.documind\venv\Scripts\documind.exe" --version` |
| Linux x64 or ARM64 | CPU | `~/.documind/venv/bin/documind --version` |
| Apple Silicon macOS | Metal | `~/.documind/venv/bin/documind --version` |

On Windows x64, if the prebuilt Qwen runtime uses an unsupported CPU
instruction, setup retries with a portable build of the same version.
This fallback requires Visual Studio Build Tools with **Desktop development
with C++** and the Windows SDK. It reuses the verified model file. The
standard SDK and OCR installations do not require this build.

Intel Macs and native Windows ARM64 are outside this installer's supported
targets. The lightweight pip install has separate platform requirements.

If you already have the [standalone installer](docs/release.md), run
`py -3 documind-setup.pyz` on Windows or `python3 documind-setup.pyz` on
Linux or macOS. It includes the SDK wheel and still needs internet access
for dependencies and weights. From a developer checkout, `python3 install.py`
sets up an editable installation in the project's `.venv`.

### Enable local Qwen

After the one-command setup above, run a digital invoice through the
installed CLI. Choose the command for your platform.

```sh
# macOS or Linux
~/.documind/venv/bin/documind scan invoice.pdf --type invoice --ai auto
```

```powershell
# Windows PowerShell
& "$HOME\.documind\venv\Scripts\documind.exe" scan invoice.pdf --type invoice --ai auto
```

For the browser app and examples, work from the repository root.

Run `python3 install.py` once for local AI, then activate the checkout's
`.venv`. For image-only PDFs, PNGs or JPEGs, also install RapidOCR in that
environment with `python -m pip install -e '.[ocr]'`. Restart an existing
review server after installing OCR. Scanning never downloads a model.

```python
from documind_extract import DocumentScanner

result = DocumentScanner(ocr="rapidocr", ai="auto").scan("invoice.pdf")
print(result.coverage, result.warnings)
print(result.timings_ms.get("local_ai"))  # None if the fallback was skipped
```

```sh
documind scan invoice.pdf --ocr rapidocr --ai auto
python examples/invoice.py invoice.pdf --ocr rapidocr --ai auto
```

In the local app, open **Scan settings** before uploading and select **Use local Qwen**
for unclear table columns and billing terms. Open **Checks** to see whether
Qwen was skipped, helped map a value or left a gap. API clients can send the
multipart field `ai=auto`. AI is off by default.

Qwen receives candidate headings or one short clause. It runs at most once
per invoice with a 15-second SDK timeout. The browser shows preliminary
results when a question is eligible and allows five seconds for the answer.
One upload and one worker serve both stages. The local model reuses the
extracted page evidence. Editing cancels the pending check and preserves
your draft. A scanned invoice can use RapidOCR and
skip Qwen entirely when Python recognizes the layout and terms. Bank
statements skip Qwen. Missing text, conflicting identifiers and unsupported
conditions still require review.

## Passport review

Use the [local review app](#local-review-app) or install the SDK with
`python -m pip install "documind-extract[ocr]==0.1.0a4"`. Leave **Document type** on
**Auto-detect** or select **Passport** before uploading. Use one TD3
identity page with both machine-readable lines visible. For a two-page
PDF, put this page first. DocuMind can recognize a supplementary address
page with family or previous-passport labels and the same passport number
as the check-digit-verified MRZ number. Use **Front** and **Back** or the
preview arrows to review both pages. If the pages cannot be matched,
upload the identity page alone. Two separate photos must first be combined
into a PDF with the identity page first.
Passport scans skip invoice AI even if enabled in **Scan settings**.

The back page supports the repeated passport number, father or guardian,
mother, spouse, multiline address, labelled postal code, file number, and
previous passport number, issue date and place when present. Each value
links to its source. Multiline addresses include additional source boxes.
The printed nationality and the MRZ code are separate observations. A
full nationality name can require manual comparison with a three-letter code.

```python
from documind_extract import DocumentScanner

scanner = DocumentScanner(
    ocr="rapidocr",
    allowed_document_types=["invoice", "bank_statement", "passport"],
)
result = scanner.scan("passport.pdf", document_type="passport")
print(result.document_type, result.status)
for check in result.checks:
    print(check.id, check.outcome)
```

Omit `allowed_document_types` to enable all supported types. Use
`allowed_document_types=["passport"]` for a passport-only intake.
Omit `document_type` for automatic detection. A conflicting selection
raises `DocumentTypeMismatchError`. An excluded type raises
`DocumentTypeDisabledError`. Both inherit from `InvalidDocumentError`.
An uncertain automatic result has `document_type="unknown"` and no fields.
Applications that assumed every non-statement was an invoice should branch
on the returned type. Financial results keep schema 1.0. Passport and
unknown results use 1.1. Update strict clients before consuming them.

The CLI emits **unredacted** JSON. Run it only in a private terminal.
The optional server setting below limits the selector, API and worker
to passports. Restart without the setting to restore all types.

```sh
documind scan passport.jpg --type passport --ocr rapidocr
DOCUMIND_DOCUMENT_TYPES=passport python -m apps.api
```

Select a value in **Personal details** or **Document details** to inspect
its source and compare the MRZ. **Checks** shows the original lines, check
digits, expiry and date consistency. Correct a value using **Apply** and
restore it using **Reset**. Enter dates as `YYYY-MM-DD`. Edits recheck the
draft without OCR. Missing or ambiguous years remain unresolved. Check
the source when glare, truncation or transliteration affects the result.

**Privacy.** The original preview, SDK and HTTP results include personal
data. Avoid logging them. Browser export defaults to field names and check
outcomes. Including identity values and original text requires confirmation
for each download. Clear ends the session. Downloaded files remain on disk.
These checks do not authenticate a passport, read a chip or verify identity.

See the [passport layout study](docs/passport-layouts.md) for ten public
examples, observed gaps and multilingual caption tests. Coverage is
strongest with readable Latin-script values and a complete MRZ. See the
[Phase 7 results and limitations](docs/phase-7-results.md). From a development
checkout, run `python -m benchmarks.phase7` or add `--ocr` for simulated scans.

### Phase 6 · Fast discrepancy checks

DocuMind can now compare a printed calculation such as `3 hours × 80.00`
with its billed amount and trace an explicitly referenced summary amount
back to a section subtotal. Click the failed check to inspect its source.
A matching calculation alone cannot verify that the rate was authorized.

Run the generated native PDF examples from the development checkout.

```sh
python -m benchmarks.phase6 --passes 20
```

The [Phase 6 plan](docs/phase-6.md) and [initial measurements](docs/phase-6-results.md)
cover timing, missed issues and the offline Qwen batching experiment.
The experimental classifier does not affect SDK or UI results.

### Phase 5 · Unfamiliar invoices

A printing invoice might show “Run cost”, “Print job”, “Per copy” and
“Copies” in any order. DocuMind uses the rate heading, cell types and
repeated products to recover the rows. An incorrect charge can survive that
process and appear as a mismatch. When the operands are ambiguous, the app
can show the supported amount and flag the missing check.

An invoice for three hours at USD 80 can pass multiplication and still
overcharge by USD 80 if the first hour is free. Open **Checks** to inspect
the agreement and the USD 160 calculation. A shared allowance applies once
across matching rows. A missing agreement or an unsupported condition stays
unresolved. The recalculated invoice total requires a reconciled zero-tax
base with no ambiguous adjustments.

Run the synthetic evaluation from the checkout with developer dependencies.
The OCR command also needs the OCR extra. The benchmark compares AI off and
auto. The local model is optional.

```sh
python -m benchmarks.phase5
python -m benchmarks.phase5 --ocr
python -m benchmarks.phase5 --held-out --ocr
```

See the [Phase 5 results and limits](docs/phase-5-results.md). All invoices
still require review.

### Phase 4 · Unfamiliar wording

For example, a register might say “Batch identifier” and a charge table
might say “Lot number”. DocuMind considers the words, checks the printed
identifiers and matches the billing period before applying a rate. A
small local classifier runs without any model download. On a simple
four-column invoice, repeated quantity × price calculations and an
independent subtotal can identify an unfamiliar amount heading.

The optional Qwen fallback can also consider two unclear columns together.
Conflicting evidence, unknown terms and ambiguous roles remain for review.
The [Phase 4 plan and measurements](docs/phase-4.md#results) describe the
supported cases and limits. Run the synthetic comparison from the checkout
with the developer dependencies installed.

```sh
python -m benchmarks.phase4 --passes 5
```

## See a mismatch in the review app

The sample below prints AED 1,850.00. The subtotal plus tax is AED 1,050.00.
Select the flagged total to inspect the AED 800.00 difference before deciding
whether to correct it. [Run the app locally](#local-review-app) and open
**Total mismatch** to try it yourself.

If an invoice lists **Total due** without a separate gross total or payment,
DocuMind compares it with the subtotal, adjustments and tax. Select
**Mismatch** to see the calculation and difference. Check for an unlisted
payment or credit, then choose **Use calculated amount** to fill the editor.
**Apply** updates the draft. **Reset** restores the printed amount.

[![DocuMind highlights the invoice total and shows the expected amount beside the PDF](docs/review-example.png)](#review-a-mismatch)

## Local review app

The app runs on your computer. The Python SDK remains usable without a web
server. Use Python 3.11+ and Node.js 22.19+ on macOS or Linux. From the checkout
root, create the virtual environment if needed, then install and build once.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[server,ocr]'
python -m apps.api.schema
npm --prefix apps/web ci
npm --prefix apps/web run build
python -m apps.api
```

Installation requires internet access. The compiled client, fonts and PDF
viewer run locally. **Open the URL printed in the terminal.**
For selectable-text PDFs only, install `.[server]`. The UI reports when the
optional RapidOCR runtime or verified assets are unavailable.

### Developer tab

Open **Developer** in the navigation bar or append `/#developer` to the server
address. Press `/` to search setup instructions, document examples, SDK and
API references, and test commands. Select **Windows** for PowerShell or
**macOS / Linux** for shell commands. The HTTP examples use the current server
address. You can download synthetic sample PDFs from the running app.

Under **Tests & benchmarks**, open **DocuMind vs Azure Document Intelligence**
to estimate processing time and API fees for 1,000 single-page invoices, passports
or an even split. The comparison uses separate benchmarks. For passport batches,
enter your own Azure timing to estimate time saved. Adjust the Azure rate to
match your region and plan. The calculator runs locally.

Select **Scanner** to return to your review with edits intact. Reloading the
page clears the in-memory session. The guides are bundled with the local app.
External project links and dependency installation require internet access.

### Start the app again

From the DocuMind folder, run these two commands in a new terminal.

```sh
source .venv/bin/activate
python -m apps.api
```

The launcher uses the first free port from 8000 through 8010 on `127.0.0.1`.
If other apps already use 8000 and 8001, you may see this message.

```text
Open DocuMind at http://127.0.0.1:8002
```

Keep the terminal open while reviewing documents. Press Ctrl+C to stop the server.

### If the address is already in use

If you see `[Errno 48] address already in use` or a busy-port message, run
`python -m apps.api` without `--port` to enable automatic selection. If all
11 ports are busy, choose a free port outside that range.

```sh
python -m apps.api --port 8765
```

With `--port`, DocuMind uses only the requested port and exits if it is busy.
Automatic selection applies to the Python launcher. Docker Compose uses the
host port configured in [deploy/compose.yaml](deploy/compose.yaml).

### Review a mismatch

1. Open the **Total mismatch** sample and select **Invoice total mismatch**.
   DocuMind highlights the printed AED 1,850.00 on the left.
2. The field editor shows **Calculated amount** of **AED 1,050.00**.
   The AED 1,000.00 subtotal plus AED 50.00 tax comes to AED 800.00 less
   than the printed total.
3. Choose **Use calculated amount** to fill the editor. Check the source
   before choosing **Apply**. You can also type a value or select **Cancel**.
4. Open **Checks** to see the updated result. To undo the correction, reopen
   the field and select **Reset**.

On your own document, open a flagged value from **Fields**, **Line items**,
**Transactions** or **Checks**. When several checks fail, start with the
individual rows. Applying a correction recalculates the related suggestions.
For example, changing a line amount can change both the page subtotal and
the document subtotal. If a payment or credit could explain a difference
and the document lacks enough evidence, DocuMind leaves the amount for review.

For air cargo invoices, **Checks** links the printed line and page to the
calculated amount. With one shipment per page, an air waybill column and
explicit English PO terms, DocuMind can check the higher of gross and volume
weight, per-kilogram freight, fuel and security rates, documentation billed
once per waybill, and service credits. A duplicate points back to the first
charge. Check the proposed amount, then correct any remaining weight or rate
flags. The app recalculates shipment subtotals before the combined subtotal,
tax and balance. These checks recognize specific printed clauses. They do
not retrieve external contracts or infer missing rates.

M13 also supports several shipment tables on one page when each has a
shipment subtotal and an explicit waybill that matches a register. It checks
registered weights, departure rates, minimum fees, pieces, storage, included
services, carried amounts, credits and advances. Each subtotal uses the printed
rows. Each carry uses the printed subtotal, so an earlier error can be
distinguished from a separate copying mistake.

For an invoice with page-level shipment measurements and a numbered tariff,
DocuMind can calculate dimensional weight, round up the higher of gross and
dimensional weight, apply a rate threshold, and check fuel, screening and
free storage days. It also checks supported once-per-waybill fees, credits,
rebates and deposits. These checks need explicit English terms, matching
references and consistent units and currency. **Checked rows** counts rows
with at least one completed check. It does not certify every contract term.

To inspect the same sample from the terminal, run this after [SDK setup](#run-locally).

```sh
python - <<'PYTHON'
from documind_extract import DocumentScanner, Edit, review_document

scan = DocumentScanner().scan("tests/fixtures/synthetic/conflict.pdf")
check = next(c for c in scan.checks if c.id == "invoice_sum")
if check.calculation:
    print(check.calculation.model_dump_json(indent=2))
    review = review_document(scan, [Edit(field="total", value=check.calculation.expected)])
    print("Original", scan.fields["total"].value)
    print("Reviewed", review.fields["total"])
PYTHON
```

The calculation shows how the current inputs compare with the field under
review. `difference` is the expected value minus the current value.

```json
{
  "expected": "1050.00",
  "difference": "-800.00",
  "basis": "Subtotal + tax"
}
```

### Export and reset

- **Export** produces a draft unless you confirm human review. JSON includes
  the original scan, current values, checks and corrections. **Line items CSV**
  and **Transactions CSV** preserve original row values, signed numbers and
  correction details, and escape formula-like text.
- **Clear** discards the file and edits in this tab. Export first to keep
  your work. The original file and previous downloads stay unchanged.
- Use Tab or arrow keys to navigate field buttons, Enter to edit or apply,
  and Escape to close an editor. Applying an edit clears prior review confirmation.
  Human review leaves the machine status at `review`.

### Local HTTP API

The default scan response is a single JSON object. With `ai=auto`, clients
can request `Accept: application/x-ndjson` to receive an optional `pending`
record followed by `done`. Each carries a `scan` object. A terminal `error`
or `timeout` carries a `detail` message. Keep any preliminary scan for review.

The app and API share the same local address. In a second terminal, set
`DOCUMIND_URL` to the URL printed by the launcher, without a trailing slash.
Append `/openapi.json` to that URL to view the OpenAPI document. Regenerate
the schema and rebuild the web client after API contract changes.

```sh
DOCUMIND_URL=http://127.0.0.1:8002
curl -fsS "$DOCUMIND_URL/health/live"
curl -fsS "$DOCUMIND_URL/health/ready"
curl -fsS -F file=@tests/fixtures/synthetic/conflict.pdf -F document_type=invoice \
  "$DOCUMIND_URL/v1/scan"
```

`POST /v1/scan` accepts one multipart file, optional `document_type` (`auto`,
`invoice`, `bank_statement` or `passport`) and optional `locale` (`en-US` or `en-GB`). This checkout also accepts
`ai=auto` or `ai=off` (default). It returns a standard
SDK `ScanResult`. `POST /v1/validate` takes JSON containing the original
`result` and a list of `edits`. Each edit has a `field`, a string `value` and an
optional zero-based `row` for a line item or transaction. Send all current edits on each request.
Use ISO dates and decimal amounts. An empty list restores the scan's values.
Use `review_document(result, edits)` in Python for any supported document type.
Evidence supplied by clients is untrusted. Re-scan the file before any automated posting.

The local service accepts one scan at a time. It checks signatures, limits files
to 15 MB and 10 pages, and limits raster decoding to 16 megapixels. It runs
each scan in a separate process with a 60-second deadline and monitored 1.5 GB
resident memory limit. The optional model runs in a separate child process
with a 2.5 GB limit where child memory monitoring is available. The server keeps uploads in memory, clears private job
directories and disables caching. It rejects cross-origin browser requests.
Use trusted files on a single-user machine. The worker runs as your local user.
Keep the server on loopback. No authentication or shared hosting is provided.

| HTTP status | Meaning |
|---|---|
| 413 | File, page, pixel, memory or review size limit exceeded |
| 415 | Unsupported format |
| 422 | Unreadable or encrypted document, invalid edit or malformed input |
| 429 | Scanner busy |
| 503 | Required local OCR engine unavailable |
| 504 | Scan timeout |

### Browser and API tests

With the project environment active, run the following after building the app.

```sh
python -m pip install -e '.[dev,server,ocr]'
python -m pytest -q tests apps/api/tests
cd apps/web
npx playwright install chromium
npm test
```

Use `CHROME_CHANNEL=chrome npm test` with an existing Chrome installation
instead of downloading Chromium. Tests launch a temporary loopback server.

### Optional container

From the checkout root, run `docker compose -f deploy/compose.yaml up --build`.
The default container supports native PDFs. Set `DOCUMIND_EXTRAS=server,ocr`
before building to include RapidOCR. The non-root service exposes only
`127.0.0.1:8000`, uses a read-only root filesystem and a temporary memory-backed
work directory. Stop it with `docker compose -f deploy/compose.yaml down`.
Use `docker-compose` on systems with the standalone Compose binary.

## SDK and CLI

Install **`documind-extract`**, import **`documind_extract`** in Python and run
**`documind`** in the terminal. The [package named `documind`](https://pypi.org/project/documind/)
is a different project.

Use Python 3.11+ in a virtual environment. Install the developer preview
from [PyPI](https://pypi.org/project/documind-extract/) with the core SDK or
the optional OCR runtime.

```sh
python -m pip install documind-extract==0.1.0a4
# Optional local OCR
python -m pip install 'documind-extract[ocr]==0.1.0a4'
```

For development from a checkout, use `python -m pip install -e .` or
`python -m pip install -e '.[ocr]'`.

The SDK installation includes the CLI. These examples use synthetic documents
from the checkout. Replace the paths with your own files as needed.

```sh
documind --version
documind scan tests/fixtures/synthetic/clean.pdf --type invoice
documind scan tests/fixtures/synthetic/statement.pdf --type bank_statement
documind scan tests/fixtures/synthetic/rotated.png --ocr rapidocr
python -m documind_extract scan --help
```

A completed scan prints JSON to stdout and returns exit code 0 even when
human review is required. Check `status`, `review_reasons` and `checks`.
Scan errors go to stderr and exit with code 1. Invalid options exit with code 2.

**Migrating a local preview** · Create a fresh environment or check
`python -m pip show documind` before uninstalling the earlier editable
checkout. Only remove it if its editable location points to this repository.
Reinstall the checkout, use `from documind_extract import DocumentScanner`
and restart existing app processes. Schema 1.0 and saved scan JSON are unchanged.
The browser app and benchmark tools still run from a checkout.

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

In the app, open **Scan settings** before uploading to set the date format for
ambiguous slash dates. Drop one file onto the upload area or select
**Choose file**. The app detects invoices, bank statements and passport identity pages automatically.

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
| `--ai auto` | [Enable local Qwen](#enable-local-qwen) for one verified fallback for unclear table columns or billing terms. Defaults to `off`. |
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

## Bank statements

Use an English statement for one deposit account in a single currency. Include
a labeled period, opening and closing balances and a transaction table. The browser
detects the document type automatically. For the SDK or API you can also set
`document_type="bank_statement"`. A conflicting invoice heading stops the scan.

From the project root, run these commands with the virtual environment active.

```sh
python examples/statement.py
python examples/statement.py tests/fixtures/synthetic/statement_reverse.pdf
python examples/statement.py tests/fixtures/synthetic/statement_gap.pdf
python -m pytest -q tests/integration/test_statement.py
```

For a local scan, use `python examples/statement.py "path/to/statement.pdf"`.
Add `--ocr rapidocr` for scanned pages with the OCR extra installed. Use
`--locale en-GB` or `--locale en-US` when slash dates are ambiguous.

```python
from documind_extract import DocumentScanner, Edit, review_document

result = DocumentScanner().scan("tests/fixtures/synthetic/statement.pdf")
for row in result.transactions:
    print(
        row["posting_date"].value,
        row["description"].value,
        row["amount"].value,
        row["balance"].value,
    )

# Try a deliberate mismatch in a copy, preserving the original scan.
review = review_document(result, [Edit(field="amount", row=1, value="-60.00")])
print(review.review_reasons)
```

In the app, select **Bank statement** and open **Transactions**. Two purchases
of AED 62.75 appear on separate pages. Select either amount to highlight it.
Both purchases count toward the balance.

| Posting date | Description | Signed amount (AED) | Balance (AED) |
|---|---|---:|---:|
| | Opening balance | | 2,000.00 |
| 2026-01-07 | Card purchase | −62.75 | 1,937.25 |
| 2026-01-07 | Card purchase | −62.75 | 1,874.50 |
| 2026-01-09 | Refund Online store | +25.00 | 1,899.50 |

- **Fields** shows bank, masked account reference, currency, period and balances.
  Recognized account numbers are masked in the result, including source text.
  The original preview and free text can contain sensitive information.
- **Transactions** keeps printed order, including repeated purchases. Debit and
  credit columns or a signed amount column become one `amount`. Debits are
  negative. Credits are positive. The raw observation retains printed signs,
  parentheses and DR/CR markers. Posting and value dates are separate.
- **Checks** tests each running balance in chronological order and independently
  compares the opening balance plus all movements with the closing balance.
  The reverse sample tests same-day ordering. The gap sample omits one purchase,
  so the second running balance and closing balance fail. Check numbers refer
  to the printed rows. A printed transaction count can expose offsetting omissions.
- **Export** offers one CSV row per transaction or JSON with the original
  observations, checks and corrections. A correction triggers revalidation.

Use the URL shown by the local launcher for `DOCUMIND_URL`.

```sh
curl -fsS -F file=@tests/fixtures/synthetic/statement.pdf -F document_type=bank_statement \
  "$DOCUMIND_URL/v1/scan"
```

These synthetic examples have [separate expected values](tests/fixtures/synthetic/statements.json).
The [release benchmark](#release-benchmark) scores all three statements separately. Unlabeled tables, missing pages,
detached signs and ambiguous dates can require manual checks. Missing transactions
can escape detection if their amounts cancel and no independent count is printed.
Credit cards, loans and combined accounts are outside the supported layouts.

## Inspect invoice details

Open the JSON under `fields` or print the observed values and alternatives
directly. Replace the sample path with `examples/invoice.pdf` for a local file.

```sh
python - <<'PY'
from documind_extract import DocumentScanner

result = DocumentScanner(ocr="rapidocr").scan("tests/fixtures/synthetic/paid.pdf")
for key, field in result.fields.items():
    if field is None:
        continue
    print(key, field.value, "page", field.page)
    if field.candidates:
        print("  Check", field.raw, "against", [s.raw for s in field.candidates])
print(result.review_reasons)
PY
```

The sample includes `due_date` (`2026-05-15`) and `tax_rate` (`5%`). Short
English labels followed by a colon can add keys to `fields`. For example,
“Meter Serial” becomes `meter_serial`. Custom text values preserve leading
zeros. A value can appear beside the label or directly below it. The scanner
uses column positions to separate neighboring fields and keeps source boxes
for each observation. An OCR phrase can share a single box across several words.

School invoices can include `school_name`, `school_phone`, `school_email`,
`student_name`, `student_id`, `academic_year`, `grade` and `term`. The invoice
term is independent of each charge's term in `line_items`. Use `fields.get(key)`
for optional details. Keep the output private as it can include personal data.

DocuMind looks for an issuer in the header and checks recognizable organization
names in the footer. Different names leave `supplier.value` null, retain the
first observation in `raw` and the alternatives in `candidates`, and add
`conflicting_supplier`. An explicit `school_name` remains available separately.
The same review rule applies to conflicting observations of a custom field.

For multi-page invoices, DocuMind separates line numbers from part numbers,
reads values below aligned headings, and checks each labeled page subtotal
against its own rows. For example, `page_2_subtotal` can fail independently
of `items_sum` or `invoice_sum`. The scan preserves printed values even when
quantity times unit price, page subtotals or the gross total disagree.

### Inspect line items

In the review app, **Fields → Charges and totals** shows the first four
charges alongside the invoice amounts. Select an amount to highlight its
source or edit it. The **Line items** tab shows every row and its other cells.
Both views share the same edits.

Run this example from the project root. Replace the sample path with
`examples/invoice.pdf` to check a local invoice.

```sh
python - <<'PY'
from documind_extract import DocumentScanner

result = DocumentScanner(ocr="rapidocr").scan("tests/fixtures/synthetic/binding.pdf")
for row in result.line_items:
    description, amount = row["description"], row["amount"]
    print(description.value if description else None, amount.value if amount else None)
print([(check.id, check.outcome) for check in result.checks])
PY
```

The sample prints `Hard cover 25.00` and `Spine 5.00`. Both `items_sum` and
`invoice_sum` pass. Use `python examples/invoice.py tests/fixtures/synthetic/binding.pdf`
to see each cell's raw text, normalized value, page, source and box.

The scanner uses column headings and positions, skips repeated headers and
keeps repeated purchases. A wrapped description has a combined `value` and
separate source regions in `additional_spans`. Each row includes `description`
and `amount`. Other recognized columns include `quantity`, `unit_price`,
`discount`, `fees`, `net_amount`, `tax` and `term`. Quantity is a numeric text
value. An empty cell is null. An empty `line_items` means no rows were detected.

### How DocuMind processes a page

The scanner verifies OCR assets against [the SHA-256 manifest](models/manifest.json)
before use. Scanning works offline without a server or API key.

| Page method | What the scanner did |
|---|---|
| `native` | Read selectable PDF text and its coordinates directly. |
| `ocr` | Read an image or rendered an image-only PDF page at 200 dpi. |
| `mixed` | Combined native text with OCR of the region containing large images, each covering at least 15% of the page. |

Highlights map back to the input page after rotation and deskew.
An uncertain invoice amount can receive one padded OCR retry at 400 dpi
for PDFs or 2× for images, with up to two retries per document. A disagreement keeps the original and
adds the alternate reading for review. Look for `ocr_total_retry` in `checks`
and `retry` in `timings_ms`. Raw OCR scores do not set field confidence.

### Use the Python SDK

```python
from documind_extract import DocumentScanner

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

- `tables` stores invoice headings and source cells. `links` uses zero-based
  table, row and column indices. Printed page numbers start at one.
- `coverage` reports invoice rows with at least one conclusive check, unresolved
  checks, unclassified tables and gaps. An undetected table can still be missing.
  Statements return `coverage=None` and report balance checks in `checks`.
- In M13, `timings_ms.local_ai` records a fallback attempt. Look for
  `local_ai_mapped_column` or `local_ai_mapped_tariff` in `warnings`, or a
  verified `storage_proposal`. A warning such as `page_2_no_readable_text`
  means you should compare the partial result with that page.

Schema `1.0` defaults to `review` with reason `uncalibrated_policy`. Even passing
arithmetic checks require review. Accuracy and confidence have yet to be calibrated.

- `invoice_id`, `supplier`, `issue_date`, `currency` and `total` are the required
  invoice fields. A missing value adds a review reason.
- `items_sum` compares the signed row amounts with the printed subtotal. When
  net and gross columns are both present, it uses net for a tax-exclusive subtotal.
  `item_1_amount` checks quantity times unit price, less the line discount plus
  fees. `item_1_gross` checks printed net plus tax against the line total.
- `invoice_sum` checks the gross total after discounts, fees and tax. Discounts
  of either sign are deductions. Labels such as “Net after discount” and
  “Subtotal incl. VAT” prevent double counting. If subtotal and net are both
  printed, `net_sum` checks the adjusted subtotal against net. A single net
  figure is reported as `subtotal`.
- `payment_balance` compares the payment plus balance with the gross total.
  “Total Fee” and “Total Fees” are gross totals. “Total Due” and “Fees Due”
  describe the outstanding balance. When only the balance is printed, the app
  displays it as **Total due** and the SDK leaves `total` null. If calculated
  charges differ from the balance with no printed payment or gross total,
  `calculated_balance` flags a mismatch and suggests the amount based on the
  listed charges. `unexplained_balance_difference` reminds the reviewer to
  check for an unlisted payment or credit before applying the suggestion.
  The original balance is preserved and no payment is inferred.
- Calculations use Decimal. Computed line amounts round once at currency
  precision, with halfway cases rounded away from zero (`ROUND_HALF_UP`).
  Other financial checks compare exact amounts in one currency. Missing or ambiguous
  evidence yields `unknown`. Mismatches retain the original amounts and add
  review reasons such as `invoice_sum_mismatch`.
- Pages start at 1. Boxes use normalized left, top, right and bottom coordinates
  from the upper left of the input page.
- A field's `kind` distinguishes text, money and dates. JSON preserves amounts as
  decimal strings and dates as `YYYY-MM-DD`. An absent field is null. An unresolved
  observation keeps its evidence with a null value.
- Use `ScanResult.model_validate_json(payload)` to read a result and
  `ScanResult.model_json_schema(mode="serialization")` to inspect the output contract.
  The schema and Python package have separate versions.

## Extraction limits

- For invoices, use one English invoice per PDF, with a visible invoice heading or invoice
  label and one summary label/value pair per line. Unlabeled names, tables
  without recognizable headings and tightly spaced columns can cause omissions.
  Percentage-only adjustments and ambiguous tax treatment require review.
- Use three-letter currency codes and decimal points. Comma grouping requires
  an explicit decimal point, as in `1,234.00`. Values like `1,234` stay unresolved.
  Precision defaults to two fractional digits. JPY, KRW, VND, CLP and ISK use
  zero. BHD, KWD, OMR, JOD, TND, IQD and LYD use three.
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
python -m documind_extract.ocr.install tesseract
python -m documind_extract.ocr.install paddle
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

One M3 Apple Silicon run produced the following results. The 60 critical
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

## Test unfamiliar invoice layouts

From a checkout with the development dependencies installed, run
`python -m benchmarks.layouts`. Inspect `benchmarks/reports/layouts.json`
for table contents, charge rows, links and expected findings on synthetic
examples. These development cases do not measure accuracy on new suppliers.

## Digital PDF benchmark

### Terminal summary

From the repository root with the virtual environment active, run the full
synthetic benchmark. It uses the bundled PDFs, independent of your own files.

```sh
python -m benchmarks.run
```

The terminal shows document outcomes, field accuracy, row matches, warm p95
latency and the report path. The M7 run on 20 synthetic
invoices produced these counts. Timing varies by machine.

```text
critical_fields: 98/100 (98.0%)
all_fields: 146/148 (98.6%)
Rows: 28/28 correct, 28 predicted
```

In the M7 RapidOCR run on the 12
rasterized development invoices, 15 of 15 annotated rows and 60 of 60
critical fields matched. These counts describe the synthetic fixtures only.
The benchmark scores the annotated fields and rows. Separate
[integration tests](tests/integration/test_invoice_details.py) cover custom
labels, source regions and supplier conflicts.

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
  whole-table accuracy. Undefined ratios such as precision with no predictions
  are null.
- **Timing** uses one worker, up to five warm-up documents and three shuffled
  passes with seed 42. Set `--passes` and `--seed` to change these. Accuracy
  counts each invoice once, on the first measured pass. Timing includes all
  passes. A failed scan or inconsistent score causes a nonzero exit after the
  report is saved. The report records the dataset hash, environment, Git state,
  per-case outcomes and nearest-rank p50/p95. Per-page latency divides each
  document's elapsed time by its page count. The SDK measures reading, native
  text loading, extraction, validation and total time separately.

## Release benchmark

Run from the repository root on macOS or Linux. Each benchmark verifies the
[30 frozen inputs](benchmarks/evaluation-v1.json) before scoring. The release
run measures invoices and statements separately. Add `--ocr` to include 12
rasterized development invoices. Each run replaces `benchmarks/reports/release.json`.

```sh
python -m pip install -e '.[dev,ocr]'
python -m benchmarks.frozen
python -m benchmarks.release --ocr
```

For a native-only run, install `.[dev]` and run `python -m benchmarks.release`.
Open the report in your editor or use `python -m json.tool benchmarks/reports/release.json | less`.
The [M7 report](docs/release.md) explains the counts, timing protocol, known
misses and offline wheel checks. The manual GitHub Actions benchmark saves both
`latest.json` and `release.json`. Compare speed only on consistent hardware.

## Development

See the [development plan](docs/plan.md), [application workflow](#application-workflow)
and [OCR engine comparison](#compare-ocr-engines).

With the virtual environment active, run these commands from the repository root.

```sh
python -m pip install -e '.[dev]'
python -m pytest -q
python -m ruff check .
python -m ruff format --check .
python -m mypy src/documind_extract benchmarks
python -m build
python examples/invoice.py
python examples/statement.py
python -m benchmarks.run
```

See the [PyPI release guide](docs/publishing.md) for distribution checks and publishing.
See [Contributing](CONTRIBUTING.md) before regenerating frozen inputs. Report
security issues [privately](SECURITY.md).

Rebuild the original three PDFs with `python tests/fixtures/synthetic/generate.py`
and the additional 17 with `python tests/fixtures/synthetic/generate_benchmark.py`.
Neither generator reads or updates expected values. The three paired JSON files are
independent annotations. Each field lists the raw text, normalized value,
one-based page and baseline in PDF points from the bottom of the page.
Integration tests also read the text inside every reported source box.

Rebuild the three statement PDFs with
`python tests/fixtures/synthetic/generate_statements.py`. The expected fields
and transactions live separately in `tests/fixtures/synthetic/statements.json`.

## License

DocuMind is licensed under the [Apache License 2.0](LICENSE).
