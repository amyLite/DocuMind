# Phase 7 · Document selection and passport scanning

**22 December 2026 · Implemented in the development checkout · Review only**

[Measurements and open release gates](phase-7-results.md) · [Roadmap](plan.md) · [Phase 6](phase-6.md) · [Prior measurements](phase-6-results.md)

## What a user should be able to do

Drop a passport photo into DocuMind and see the extracted details, the
source of each value and any discrepancies. Keep **Auto-detect** selected
by default. A single dropdown above the upload area also offers **Invoice**,
**Bank statement** and **Passport**. The selection applies equally to file
browsing and drag and drop. The usual upload takes no extra clicks.

Developers can use one scanner for several document types or restrict an
application to the types it accepts. All three share file handling, local
OCR, source coordinates, review and JSON conventions. Each type owns its
extraction and checks. Passport processing runs offline without an LLM.

**First release scope** covers one passport identity page per PDF, PNG or
JPEG, with a TD3 machine-readable zone (MRZ). A PDF may also have one
supplementary address page after the identity page. Require a matching
passport number with a valid MRZ number check digit and no competing
identity or financial evidence. Keep both pages in the result and use
the existing word map for back-page fields. Start visual field extraction
with Latin-script values and English labels, including bilingual pages
where that evidence is present. Publish tested coverage by layout and
script. Defer visas, identity cards, mixed-document packets, chip reading,
facial matching and authenticity verification. Keep every passport result
in review. Passing the checks establishes only internal consistency.

## Developer contract

The [SDK](../src/documind_extract/scanner.py), CLI, HTTP endpoint and
[web app](../apps/web/src/main.tsx) accept `auto`, `invoice`, `bank_statement`
and `passport`. Existing callers can continue to use `DocumentScanner()`.
The milestones below record the acceptance criteria. Independent UAT and
cross-platform measurements remain open.

```python
from documind_extract import DocumentScanner

scanner = DocumentScanner(ocr="rapidocr")
result = scanner.scan("passport.jpg")  # Auto-detect
result = scanner.scan("passport.jpg", document_type="passport")
result = scanner.scan("invoice.pdf", document_type="invoice")
result = scanner.scan("statement.pdf", document_type="bank_statement")

intake = DocumentScanner(
    ocr="rapidocr",
    allowed_document_types=["passport", "invoice"],
)
result = intake.scan("upload.pdf")
```

- Omit `allowed_document_types` to enable every supported type. Copy and
  validate the collection at construction. Reject empty collections, bare
  strings, unknown names and the special values `auto` and `unknown`.
- `document_type` selects one parser for a call. Auto-detection considers
  evidence for excluded types so a restricted scanner cannot relabel a
  statement as an invoice. Only allowed parsers may extract fields.
- Extend `documind scan passport.jpg --type passport --ocr rapidocr` and
  multipart `POST /v1/scan` with the same type names. Enforce any configured
  server restrictions in the worker. A request cannot expand them. Show
  only enabled choices in the UI.
- Reuse `ScanResult`, including `fields`, `pages`, `checks`, `warnings`,
  `review_reasons` and `timings_ms`. Keep financial collections empty for
  passports. Version the expanded schema, regenerate OpenAPI and TypeScript
  clients and retain support for existing 1.0 invoice and statement drafts.

## Routing and failure handling

```mermaid
flowchart TD
    A["Upload and selected type"] --> B{"Selection allowed?"}
    B -->|No| R["Explain restriction without extracting fields"]
    B -->|Yes| C["Inspect native text or use local OCR"]
    C --> D{"Auto-detect?"}
    D -->|Yes| E["Compare structural evidence across types"]
    D -->|No| F["Check selected type for conflicting evidence"]
    E --> G{"One supported and allowed type?"}
    F --> G
    G -->|No| H["Explain conflict, request selection or clearer input"]
    G -->|Invoice| I["Invoice extraction and financial checks"]
    G -->|Bank statement| J["Transaction and balance checks"]
    G -->|Passport| K["Read MRZ and visible identity fields"]
    K --> L["Verify check digits, dates and agreement"]
    I --> M["Review evidence and export JSON"]
    J --> M
    L --> M
```

| Situation | Required behaviour |
|---|---|
| Auto finds strong evidence for one enabled type | Run its extractor once and show the detected type. |
| Auto finds weak or competing evidence | Return `document_type="unknown"` with a review reason and no extracted identity or financial fields. Offer manual selection or a clearer image. |
| Manual selection agrees with the evidence | Skip broad classification, retain conflict checks and allow partial results when the selected type is supported by the page. |
| Manual selection conflicts with the document | Stop with a typed mismatch error and HTTP 422. Offer the likely type if it is enabled. Never switch silently. |
| Requested or detected type is disabled | Reject with a distinct reason before field extraction. Reject an explicitly disabled selection before reading bytes. |
| A passport is recognizable but the MRZ is damaged | Show supported fields and unresolved checks. Highlight the affected area and request a clearer capture. |
| Missing OCR, multiple identities or unsupported input | Give a specific recovery action. Never combine people or send an uncertain page to invoice AI. |

## Delivery sequence

### M44 · Shared routing and compatibility

Replace the binary [statement route](../src/documind_extract/extract/classify.py)
with a typed routing decision. Centralize the supported types and their
detectors, extractors, validators and review handlers. Keep imports lazy.
Use positive evidence for invoices and statements. Treat a bare occurrence
of “passport” on an invoice as insufficient. Separate type evidence from
field validity so a failed check digit cannot change a passport into an
invoice. Keep passport selection hidden until the complete route works.

**Exit test.** Freeze the pre-change native and OCR baseline. Exercise every
selection against each supported input, excluded types, empty documents and
ambiguous pages. Compare legacy fields, checks and review edits. Document
the intentional change from invoice fallback to unknown for weak evidence.

### M45 · Passport MRZ parser

Build a pure parser in `extract/passport/` and checks in
`validate/passport.py`. Follow [ICAO Doc 9303 Part 4, section 4.2](https://www.icao.int/sites/default/files/publications/DocSeries/9303_p4_cons_en.pdf)
for the two 44-character TD3 lines and [Part 3](https://www.icao.int/sites/default/files/publications/DocSeries/9303_p3_cons_en.pdf)
for character, date and check-digit conventions. Record the editions and
amendments used with the test vectors.

Preserve both raw lines, fillers and positions. Handle optional data,
extended document numbers, single names, truncation and unspecified values.
Report passport number, birth date, expiry date, applicable optional-data
and composite checks separately. Preserve incomplete dates and ambiguous
centuries as unresolved until another source supports a full date.

**Exit test.** Independently labelled synthetic vectors cover valid cases,
mutated characters, missing lines, invalid dates and unsupported formats.
Assert every expected check outcome and field span. No OCR or model import
is required to parse text.

### M46 · Image handling and targeted OCR

Reuse the current native PDF, rendering, orientation and OCR pipeline.
Preserve MRZ line breaks and filler characters. Locate candidate lines by
geometry and character structure. Reuse the first word map across routing
and extraction. When needed, retry only the MRZ region once at higher
resolution within a measured time budget. Map every crop back to the
upright page. Keep OCR optional and load it only when needed.

**Exit test.** Exercise native PDFs, scanned PDFs, PNGs and JPEGs with
rotation, skew, glare, blur and partial crops. Assert zero OCR calls for a
complete native page, no duplicate full-page recognition, correct source
highlights and explicit uncertainty when a retry fails.

### M47 · Visible fields and evidence

Use nearby labels, geometry and value formats to read visible fields.
Avoid country-specific coordinates. Keep MRZ and visible observations
independent so agreement can be tested.

| Output keys | Evidence |
|---|---|
| `passport_number`, `surname`, `given_names` | MRZ and visible identity details |
| `nationality`, `issuing_country`, `sex` | MRZ codes and visible values where available |
| `date_of_birth`, `expiry_date` | MRZ dates and printed dates with full years where available |
| `issue_date`, `place_of_birth`, `place_of_issue`, `issuing_authority` | Identity page only, when printed and legible |
| `back_passport_number`, `file_number` | Matching back page, separate from front and previous numbers |
| `father_or_guardian_name`, `mother_name`, `spouse_name` | Labelled family details on page 2 |
| `address`, `postal_code` | Address lines with individual highlights and a labelled postal code |
| `previous_passport_number`, `previous_issue_date`, `previous_place_of_issue` | Optional prior document record on page 2 |

**Exit test.** Permute layouts and labels, include missing and conflicting
fields and verify each returned value against its raw text, one-based page,
normalized box and source. Preserve leading zeros. Missing values stay null.

### M48 · Validation and corrections

Compare the two sources after documented normalization. Treat possible
transliteration and truncation differences as review cases. Validate calendar
dates, chronological order and expiry using an explicit reference date in
tests. Keep expiry, transcription errors and conflicting evidence distinct.
Retain ambiguous OCR alternatives such as O and 0. A passing check digit
alone cannot justify silently replacing a value.

Extend [review sessions](../src/documind_extract/review.py) to recheck
edits without OCR. Preserve original MRZ outcomes alongside reviewed values.
Show pass, fail or unknown for applicable checks. Defer confidence percentages
until calibrated on independent data.

**Exit test.** Edit and reset a disputed number, test expiry boundaries
and conflicting dates, and round-trip the result through JSON. No financial
checks, AI calls, authenticity claims or automatic acceptance are permitted.

### M49 · Upload selection and passport review

Add the accessible dropdown before upload. Send the selected type through
the existing upload and worker path. Display the detected type and provide
a deliberate retry after a mismatch. Clear returns to Auto-detect. Cancel
stale work on replacement or clear.

For two-page results, synchronize **Front** and **Back** with the preview
arrows. Recheck the two numbers and previous issue date after edits. Use
the current preview and highlighting controls with **Personal details**,
**Document details** and **Checks**. Let reviewers compare visible and MRZ
evidence, edit, reset and export. Hide invoice totals, transaction tables
and Qwen controls in passport review. Use a generic download filename.
Default to redacted JSON and require explicit confirmation for a full
identity export. Explain that the original page preview contains personal data.

**Exit test.** Exercise keyboard and mobile selection, both upload methods,
automatic and forced routes, retry, highlighting, edits, export and clear.
Verify no prior identity survives a new upload and both financial views
still work.

### M50 · Privacy, performance and release decision

Apply privacy protections from M44 onward. Verify them before release.
Keep images and identity fields out of logs, error details, telemetry,
browser persistence, caches, test traces and benchmark reports. Use
no-store responses, release preview URLs and clear temporary resources
on success, error and cancellation. Run offline with network access blocked.
Commit only synthetic or explicitly licensed, non-personal fixtures.

Build a separate generator and independently reviewed answer set. Split
by layout and identity before tuning. Keep transformed copies of the same
page in one split. Include clean and damaged passports, invoices mentioning
passports, statements, visas, ID cards and unrelated images. Report the
number of independent documents and uncertainty by cohort. A small sample
remains inconclusive.

## Proposed release targets

These are engineering targets awaiting a baseline. Report cold starts and
warm p50 and p95 separately on named hardware across macOS, Windows and
Linux. Time SDK processing from input bytes to result and UI processing
from file selection to visible review. Include OCR and retries. Track peak
memory, model loads and recognition calls.

| Measure | Target |
|---|---|
| Native one-page passport, warm SDK p95 | At most 150 ms |
| Clear photo or scan, warm SDK p95 | At most 2 seconds |
| Clear photo or scan, warm UI p95 | At most 3 seconds |
| Existing invoice and statement p95 | Investigate regressions above 10% against M44 on identical inputs |
| Auto-detection on clear supported documents | At least 99% correct per type, counting unknown as a miss |
| Passport number, birth date and expiry on clear, fully labelled pages | At least 99% exact per field, counting missing values as misses |
| Parser vectors and safety controls | All expected outcomes, zero silent corrections, disallowed extractions or identity leaks |

Report false routing on unsupported inputs, field precision, coverage,
unresolved rates and complete-document accuracy separately. Report hard
images separately from clean ones. Include every failure and timeout in
the denominator. Do not claim real-world accuracy from generated samples.

Before enabling passport support by default, publish a Phase 7 results
report, supported formats and limitations, SDK and CLI examples, the API
schema migration, UI instructions and privacy guidance. Verify the core
wheel without OCR extras, the optional offline OCR installation, legacy
benchmarks, API tests and browser tests. Keep incomplete routes behind
development configuration until their gates pass.
