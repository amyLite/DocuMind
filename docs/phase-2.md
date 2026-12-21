# DocuMind Phase 2 · Fast extraction and verifiable financial checks

**Development plan for M8–M14 · December 2026 · Proposed targets**

[Milestones](#milestones) · [Performance targets](#performance-targets) · [Workflow](#workflow) · [Evaluation](#evaluation-before-development) · [Release checklist](#release-checklist)

## Product goal

A user should be able to install a small Python package, extract a digital
invoice immediately and add offline OCR only if they need scanned documents.
When an invoice has an unfamiliar layout, DocuMind should return the fields it
can support, show what it could not resolve and explain any billing discrepancy.

**The M8–M12 baseline runs without an LLM.** RapidOCR remains optional for
images. The base SDK needs no model weights, GPU, browser or background
service. [M13](#m13-local-ai-for-unresolved-invoice-terms) adds invoice
recovery and tariff checks to the default path. An optional local language
model can help with unresolved column headings and billing terms.
See the [current workflow](../README.md#architecture).

Three decisions guide implementation.

1. **Protect precision.** Every extracted value must lead back to its printed
   source. Leave ambiguous values unresolved and measure what we miss.
2. **Avoid unnecessary work.** Read usable PDF text directly. Reuse page
   geometry, compare only plausible labels and retry only an uncertain crop.
3. **Measure the whole cost.** Track speed, peak memory, installation size
   and manual corrections alongside accuracy. A faster scan that drops rows
   or creates more work for a reviewer is a regression.

For example, a school may print tuition and books as separate charges, then
show a payment below the invoice total. Recover both charges, keep the total
and remaining balance separate and highlight the source of each. If the
printed total is wrong, preserve it and show the calculation alongside it.

## Milestones

| Milestone | Deliverable | Primary measurement |
|---|---|---|
| [M8](#m8-improve-difficult-scans) | Selective image cleanup and bounded OCR retries | Exact amounts recovered per extra second of OCR |
| [M9](#m9-reconstruct-unfamiliar-tables) | Position-based rows, columns and page continuations | Row precision, recall and complete tables |
| [M10](#m10-match-unfamiliar-labels) | Lightweight label matching with layout context | False field assignments and missed aliases |
| [M11](#m11-resolve-ambiguity-and-control-latency) | Evidence-based decisions, review reasons and runtime limits | Wrong values, unresolved values and p95 latency |
| [M12](#m12-verify-billing-conditions) | Explicit billing rules and traceable calculations | False alarms and missed discrepancies |
| [M13](#m13-local-ai-for-unresolved-invoice-terms) | Recover scanned tables, verify shipment charges and use optional local AI for unclear labels or terms | Row coverage, additional verified findings, false alarms, latency and memory |
| [M14](#m14-benchmark-and-release) | Reproducible comparison and published limitations | Quality, speed, footprint and remaining failure counts |

Follow the milestones in order. Establish the measurement harness before M8,
then record a comparison at each milestone. Introduce only the files needed
for the current milestone.

## M8–M12 implementation results

The local SDK and review app now include M8 through M12. OCR remains optional.
All results require human review. M13 is available in the development checkout.
M14 remains planned. The following measurements use **synthetic
development fixtures** on the reference M1. They do not establish accuracy on
new suppliers or private invoices.

| Stage | Evidence from the local runs |
|---|---|
| M8 | On 12 mixed PDFs with scanned totals strips, correct totals rose from 0 to 6 before the label work. On three washed-out controls, contrast adjustment recovered all three totals. Median filtering, 1.5× enlargement and unadjusted OCR each recovered none. |
| M9 | On 12 faint scans, complete tables rose from 10 to 12 and correct rows from 20 to 24, without incorrect rows. Tests cover wrapped fees, split rows, reversed columns and stacked parts. |
| M10 | On 60 digital originals, the original phrase rules found 25 totals, the added exact aliases found 50, and bounded spelling matches in a summary found 55. Median matching time was 0.46, 0.47 and 0.47 ms respectively. The longest candidate list held 10 phrases, below the cap of 16. |
| M11 | Of 300 critical fields, 295 were correct, 5 unresolved and 0 incorrectly assigned. This gives 100% observed precision and 98.3% recall on these examples. All 120 rows matched. The separate 20-document calibration sample had 100/100 fields and 40/40 rows. |
| M12 | Both digital layouts and the 200 dpi six-page RapidOCR version produced 48 rows and all seven expected findings. Both corrected digital layouts had zero failed checks. Incomplete discount conditions return an unknown check without a suggested amount. |

The five unresolved totals all used “Invoice total payable” alongside payment
and balance fields. A spelling match requires nearby summary evidence within
18% of page height. Conflicts retain alternatives, with the exact label shown
first. A low OCR score below 0.85 or an unreadable amount can trigger a single
reread of a crop. At most two crops are retried per document. No retry starts
after 55 seconds. These are conservative engineering thresholds. The samples
are too small for calibrated confidence estimates, so confidence remains null.

After all five stages, 11 of 12 totals and all 24 rows matched in each of the
faint, washed-out and scanned-strip probes. Each group reuses the same 12
originals. The [cargo fixture](../tests/integration/test_phase2_billing.py)
uses fictional identifiers. Only explicitly supported English clauses are
checked. The original invoice and its arithmetic remain separate from edits.

### Speed and remaining gaps

The median warm p95 across three paired runs of the frozen native invoice
suite went from 6.02 to 5.66 ms/page, with the same 98/100 critical fields
and 28/28 rows. In one paired run, standard scan p95 went from 851 to 882
ms/page with unchanged field and row counts. Peak single-worker memory was
55.3 MiB for native invoices and 680.4 MiB for OCR.

The short statement benchmark exceeded the 10% regression budget
(9.46 to 11.88 ms/page, nine timed documents per run). A follow-up using
90 timed documents per run gave 10.37 and 10.25 ms/page across three pairs.
Both measured the same three statement fixtures. Retain both results and
repeat before release. Dense 40-row pages also exceeded the 20 ms target.
Median times for 1, 5 and 10 pages were 22.7, 113.1 and 232.6 ms, with
40, 200 and 400 rows preserved. The PDF text layer dominated runtime.

### Reproduce the local checks

Run from the checkout root with development dependencies installed. The
scanned probes require the optional RapidOCR extra and verified local assets.
Generated reports under `benchmarks/reports/` stay out of Git.

```sh
python -m pytest -q tests apps/api/tests
python -m benchmarks.phase2 --compare-labels --stress --output benchmarks/reports/phase2.json
python -m benchmarks.phase2 --split calibration --compare-labels --output benchmarks/reports/calibration.json
for variant in strip faint washed mixed skewed rotated compressed standard
do
  python -m benchmarks.phase2 --variant "$variant" --count 1 --output "benchmarks/reports/$variant.json"
done
python -m benchmarks.run --output benchmarks/reports/native-regression.json
python -m benchmarks.ocr --engines rapidocr --output benchmarks/reports/ocr-regression.json
```

`--count 1` selects one original per family. The default is five per family.
The [benchmark](../benchmarks/phase2.py) records source hashes, methods,
timings, separate wrong and unresolved fields, and row counts. The input
generator exposes development and calibration through the CLI.

## Starting point

The [current scanner](../src/documind_extract/scanner.py) reads native PDF
text, uses configured OCR for images and image regions, and can retry an
uncertain OCR total. It already supports rotation, deskew, several invoice
layouts, bank statements and [specific cargo terms](../tests/integration/test_cargo.py).
The local app enables RapidOCR when available. The SDK keeps OCR opt-in.

Use `documind-extract 0.1.0a2` as the reference implementation.
[The M7 release report](release.md) recorded the following on an Apple M1
with 8 GB RAM, using a single warm SDK worker.

| Input | Critical fields matched | p95 time per page | Peak worker memory |
|---|---:|---:|---:|
| 20 native invoices | 98/100 | 6.1 ms | 57.2 MiB |
| 12 invoices rasterized at 200 dpi | 60/60 | 959.6 ms | 634.8 MiB |
| 3 native deposit statements | 21/21 | 9.6 ms | 53.2 MiB |

These are historical measurements. The critical-field counts measure correct
values among expected values. They do not show how many extra incorrect
values were returned. The OCR cases reused development layouts. Test unfamiliar
suppliers separately and rerun the baseline alongside each candidate build.

## Performance targets

These are **proposed engineering targets**, not measured Phase 2 results or
hardware guarantees. Freeze them before opening the final test set. Use the
[scoring rules](#scoring-rules) for every comparison.

| Area | Proposed target | How to check |
|---|---|---|
| Critical invoice fields | At least 99% precision and 95% recall | Score supplier, invoice ID, issue date, currency and gross total. Report each field separately. |
| Line items | At least 98% precision and 90% recall | Match printed rows one-to-one, including description, amount and sign. |
| Monetary evidence | Zero fabricated observations or unsupported calculated corrections in the test set | Audit source regions and calculation inputs, including deliberate omissions. |
| Clean native PDFs | Warm p95 at most 20 ms/page, zero OCR calls | Time the SDK from in-memory bytes on the reference M1. |
| Standard 200 dpi scans | Warm p95 at most 1.5 s/page | Include rendering, OCR, extraction, checks and retries. |
| Existing workloads | At most 10% slower warm p95 than the same-day v1 baseline in each group | Compare medians across paired runs, including statements. |
| Memory | At most 100 MiB for native invoices and 800 MiB for standard scans | Measure one SDK worker per group in a fresh process, including OCR initialization. |
| Installation | Zero new mandatory runtime dependencies and at most 10% growth in the clean base installation | Use the same Python, platform and shared dependency versions. Report wheel size and OCR extra separately. |

Measure quality on previously unseen families, with mappings off, separately
for native invoices and standard scans. Report difficult scans, mixed pages
and multipage cargo invoices separately, including time per document. Never
discard failures to meet a target. Where samples are sparse, publish counts
and uncertainty and mark the result inconclusive.

The speed objective is to beat the same-day baseline on at least one primary
workload while preserving quality on both. A result within the 10% tolerance
alone supports a compatibility claim, not a speed improvement. If a target is
missed, record the gap, isolate the cause and retest on fresh held-out data
before claiming success.

## Workflow

```mermaid
flowchart TD
    Input["SDK, CLI or local review app"] --> Inspect["Inspect each page and enforce limits"]
    Inspect -->|Usable text| Native["Read text and coordinates"]
    Inspect -->|Image only| OCR["Prepare image and run local OCR"]
    Inspect -->|Mixed| Mixed["Keep native text and OCR uncovered regions"]
    Native --> Layout["Group evidence into sections, rows and columns"]
    OCR --> Layout
    Mixed --> Layout
    Layout --> Labels["Match labels using text, layout and approved hints"]
    Labels --> Decide{"Is there a reliable reading?"}
    Decide -->|Yes| Check["Run supported financial checks"]
    Decide -->|Uncertain OCR and budget available| Retry["Reread the affected crop once"]
    Retry --> Resolve["Keep original evidence and mark remaining conflicts"]
    Decide -->|Missing or ambiguous| Resolve
    Resolve --> Check
    Check --> Review["Show printed values, calculations and review reasons"]
    Review --> Edit["Apply optional edits and recalculate"]
    Edit --> Export["Export reviewed JSON or CSV"]
    Edit -.->|Explicit opt-in| Hint["Save a verified label mapping for later invoices"]
```

The diagram covers invoice processing. Keep the existing statement parser
and reconciliation checks independent. All completed scans retain
`status: review`. A legible amount that fails arithmetic is a possible
billing discrepancy. Never run OCR repeatedly to force the numbers to agree.

### Scope and safeguards

- Keep document bytes, OCR results and corrections local. Scan offline with
  preinstalled assets. Do not record private text in logs or benchmark reports.
- Preserve raw observations, one-based pages and normalized coordinates.
  Separate printed, normalized, calculated and human-edited values.
- Keep the current limits of 10 pages, 15 MB and 16 megapixels per image.
  Respect the API's 60-second deadline and 1,500,000,000-byte worker RSS limit.
  A hard resource failure must be explicit. Never present truncated output as complete.
- Use Python `Decimal`, documented rounding, currency and unit checks. Return
  `unknown` when a check lacks sufficient evidence.
- Focus on single English invoices and preserve existing statement behavior.
  Defer handwriting, additional languages, standalone purchase orders, external
  contract retrieval, automatic approval and new document types.

## Evaluation before development

1. Keep [evaluation v1](../benchmarks/evaluation-v1.json) unchanged as a
   regression suite. Record the commit, environment and M7 outputs before M8.
2. Start a separate versioned Phase 2 corpus and record expected values
   independently of the scanner. Use only synthetic or licensed public samples
   in Git. Recreate the structure of private failures with fictional data.
3. As a starting target, prepare 100 distinct invoices from 20 layout families,
   five per family. Assign 12 families to development, four to calibration and
   four to final testing before tuning. Keep each supplier and all its layout
   variants in one split. Add more families if a group lacks coverage.
4. For each original, keep a clean native PDF, a standard 200 dpi rasterized
   copy and at least one difficult variation. Include skew, faint print,
   compression, rotation, mixed text and
   images, page breaks and legitimate repeated charges. Count variants separately
   from independent originals. Include clean controls for every billing defect.
5. Record layout family, input quality, split, source hash, field values, row
   order, page and box, applicable terms, expected check outcomes and omissions.
   Label genuinely unreadable values as unresolved. Have a second reviewer
   check monetary examples and signs before freezing the labels.
6. Use development cases for implementation and calibration cases for routing
   thresholds. Freeze settings, OCR asset hashes and scoring before M14. If final
   cases influence a fix, keep them as regression cases and reserve fresh
   families for the next independent evaluation.

At this starting size the final split contains 20 independent originals and
at most 100 expected critical values per input type. One wrong prediction
can move precision by about a percentage point. Use this as a pilot. Expand
the held-out families before making general claims about 99% precision.

## M8 Improve difficult scans

**Question.** Did the scanner fail to see the text, or did it read the text
correctly and assign it to the wrong field? Capture that distinction first.

### Work

1. Reproduce a difficult cargo scan using a synthetic multipage invoice with
   small rates, similar-looking digits, a faint minus sign and a digital header
   above a scanned table. Save expected words, rows and totals before tuning.
2. Extend page inspection beyond the presence of text. Detect sparse headers,
   implausible word positions and duplicated text layers. Prefer native text
   where it is usable and OCR only the uncovered or suspect content.
3. Compare the current rotation and deskew path with selective contrast
   adjustment, noise reduction and resolution changes. Test each separately.
   Keep a transform back to the original page for every crop and rotation.
4. Preserve signs, decimal marks, leading zeros and identifiers. Keep competing
   readings when they disagree. Extend the existing single retry to eligible
   amounts with a bounded document budget and a recorded reason.
5. Report page method, retry count, elapsed time and unresolved regions.
   Show a useful rescan instruction when evidence remains unreadable.

**Speed check.** Record how many native pages avoided rendering, how many
regions needed OCR, and which retries recovered an exact amount. For each
preprocessing step compare the additional milliseconds with its recoveries.
Disable changes that slow down clean pages without helping difficult cases.

**Where to work.** `src/documind_extract/ingest/`, `ocr/preprocess.py`,
`ocr/retry.py`, `scanner.py` and [OCR tests](../tests/integration/test_ocr.py).
SDK paths below are relative to `src/documind_extract/`.

**Ready when**

- [x] A clean digital invoice never initializes OCR. A mixed page keeps its
      header once and exposes the scanned charges with correct highlights.
- [x] Transform tests cover all four right-angle rotations, small skew and
      cropped regions. A failed retry retains the first reading for review.
- [x] Compared with M7 on the same difficult development scans, more annotated
      amounts match exactly without losing correct signs on clean controls.
- [x] Memory, page, pixel and retry limits are tested with oversized inputs.

## M9 Reconstruct unfamiliar tables

**Question.** Can DocuMind recover line items when column order, terminology
and page layout change without adding a supplier-name condition?

### Work

1. Group words into text lines, header blocks, tables, summary blocks and
   footnotes using position, alignment and recurring page structure.
2. Infer columns from headings and numeric alignment. Support wrapped
   descriptions, missing quantity columns, repeated headers, carried balances
   and tables that continue on the next page.
3. Keep row identity, page, original text and cell regions. Remove repeated
   headers without merging identical purchases or suppressing possible duplicates.
4. Rank competing totals using label meaning and section. Distinguish subtotal,
   tax, gross total, payments and balance due. Keep unresolved alternatives when
   evidence is ambiguous. A matching sum alone cannot establish a field's role.
5. Support optional details such as school name, grade and student name only
   when the invoice identifies them. Keep the same row representation for
   tuition, books, freight and parts.

**Speed check.** Sort words once per page and reuse row and column boundaries.
Compare each cell with nearby candidates. Profile a dense page with repeated
headers to detect repeated full-page searches.

**Where to work.** Extend `extract/invoice/items.py`, `details.py`, `totals.py`
and `header.py`. Introduce a shared layout module under `extract/` only when
multiple extractors need it. Test in `tests/integration/test_invoice*.py`.

**Acceptance example.** A synthetic school invoice explicitly lists zero tax
and zero discount. The two charges make up the entire subtotal.

| Printed evidence | Expected extraction |
|---|---|
| Tuition fee, AED 10,000 | First charge of 10,000.00 |
| Book fee, AED 2,000 | Second charge of 2,000.00 |
| Subtotal, AED 12,000 | Sum of the two charges, 12,000.00 |
| Total fees, AED 12,000 | Invoice total of 12,000.00 |
| Payment received, AED 5,000 | Amount paid of 5,000.00 |
| Balance due, AED 7,000 | Remaining balance of 7,000.00 |

**Ready when**

- [x] The example works with reordered columns, a wrapped description and a
      page break. Removing the printed total leaves the observation missing.
- [x] A separate test changes the printed total to AED 13,000. With complete
      supporting evidence, the UI shows AED 12,000 as the calculation and keeps
      the printed amount visible. Flag the balance inconsistency separately.
- [x] On development layouts, whole-table matches increase over M8 without
      reducing row precision. Report which layouts still need manual help.

## M10 Match unfamiliar labels

**Goal.** Recognize new ways of naming familiar fields using short,
explainable rules. Keep the base installation small and work directly with
the words and geometry M9 already produced.

### Matching sequence

1. **Preserve the source.** Build a separate comparison key from label text
   using Unicode normalization, case folding, punctuation and whitespace
   cleanup. Keep digits, signs and abbreviations meaningful to the field.
   Never apply fuzzy substitutions to monetary values or identifiers.
2. **Try exact phrases first.** Build a versioned dictionary of canonical
   fields, aliases, exclusions and section constraints. Compile and index it
   once. Match whole phrases so “subtotal” cannot win a lookup for “total”.
3. **Narrow the search.** Use the document type, table heading, nearby labels,
   expected data type and spatial alignment to select plausible candidates.
   A column headed “Amount” identifies a cell within a row. It cannot by
   itself establish the invoice total.
4. **Handle small variations.** For unmatched labels, compare token overlap
   and bounded edit distance against a short list of candidates. Skip fuzzy
   matching on short ambiguous labels. Stop when the candidate limit is reached.
   Use standard Python utilities first and profile the cost per page.
5. **Check context.** Record positive and negative evidence. Give distinct
   meanings to gross total, prior balance, payments and balance due. Preserve
   the original description for an unknown charge even when its amount is clear.
6. **Return a ranked shortlist.** Pass the best candidates, source spans,
   matching reasons and conflicts to M11. Keep candidate scores internal until
   calibrated. A close match does not establish that two services are equivalent.

| Printed text | Useful context | Expected decision |
|---|---|---|
| “Total incl. VAT” | Summary row with currency and tax | Consider gross invoice total |
| “Total paid” | Payment section | Map to amount paid, exclude gross total |
| “Balance brought forward” | Opening balance | Exclude current invoice total |
| “TotaI incI. VAT” | OCR confused two letters in a long label | Consider a bounded spelling match and verify the surrounding section |
| “Learning resources” | Charge row with an amount | Keep the printed description. Do not assume it means books. |
| “Net payable” | Competing payment and balance labels | Preserve alternatives and request review if context is insufficient |

**Where to work.** Build on the aliases already in `extract/invoice/totals.py`
and `header.py`. Share matching logic under `extract/` when multiple fields
need it. Keep dictionary entries testable and independent of supplier code.

**Ready when**

- [x] Test exact aliases, punctuation, OCR spelling errors, reordered words
      and competing labels. Include negative cases with similar wording.
- [x] Compare exact-only, exact plus context and bounded fuzzy matching on the
      same examples. Retain fuzzy matching only where it recovers missing values
      without reducing critical-field precision or breaking the speed budget.
- [x] A correct printed amount can be extracted even when its charge category
      is unknown. No currency, date, ID or amount changes through fuzzy matching.
- [x] Test pages with many repeated labels and long irrelevant text. Record
      candidate counts and time spent matching. No network, embedding index,
      model download or additional mandatory dependency is required.

## M11 Resolve ambiguity and control latency

**Goal.** Use stronger evidence when available, keep uncertain fields visible
and spend extra processing time only where a better reading is possible.

| Situation | Action | User-visible result |
|---|---|---|
| Clear label, compatible value and no conflicting candidate | Keep the observed field | Original text and highlighted source |
| Faint sign or low-quality OCR amount | Retry once inside the available budget | First reading and any remaining disagreement |
| Similar candidates in different sections | Compare section, alignment and competing labels | Selected source or unresolved alternatives |
| Clear value contradicts printed terms | Preserve the observation and run M12 | Discrepancy, calculation and supporting evidence |
| Missing value or exhausted retry allowance | Return the usable observations and flag the gap | Specific review reason, no guessed value |

### Decision policy

1. Reject candidates with impossible geometry, incompatible units, mismatched
   currency or missing sources. Rank remaining candidates using label strength,
   proximity, alignment, section, source quality and the margin over the runner-up.
2. Tune minimum evidence and separation thresholds by field on calibration
   families. Examine correctness by score band, including the cost of a wrong
   total versus an unresolved one. Keep public confidence null for groups with
   insufficient evidence. OCR confidence alone cannot establish a field's role.
3. Start with a maximum of one additional read per crop and two retries per
   invoice. Prioritize critical monetary signs and digits. Check remaining time,
   memory and pixel limits before rendering. Record why a retry was skipped.
   Never reprocess a whole document to resolve one ambiguous label.
4. When evidence still conflicts, retain the source alternatives and return
   a missing or unresolved value under the existing schema. Show a specific
   reason such as “Two possible invoice totals on page 3”. A calculated
   expectation must never silently become a printed observation.
5. Recompute dependent checks after a changed observation or edit. Share
   decision logic across the SDK, CLI, API and browser. Keep all completed
   documents in human review, including those with no identified discrepancy.

### Speed work

- Measure input reading, native extraction, rendering, preprocessing, recognition,
  matching, validation and retries. Separate user-visible upload-to-result time
  from SDK time. Include cold starts and the API's per-scan worker startup.
- Profile before optimizing. Reuse page-local tokens and coordinates, compile
  matchers once, discard decoded images after each page and avoid rescanning
  unrelated rows after an edit. Never cache private data across documents.
- Run the same dense table at 1, 5 and 10 pages. Track row counts, stage time
  and peak memory. Investigate disproportionate growth and preserve all rows.

**Where to work.** `scanner.py`, `schemas.py`, `ocr/retry.py`, `review.py`,
`apps/api/workers.py` and `apps/web/src/Review.tsx`. Keep instrumentation
lightweight and compare results with it enabled and disabled.

**Ready when**

- [x] Clean native, mixed, uncertain, contradictory and exhausted-budget cases
      take the intended routes. Retry counters cannot exceed the configured caps.
- [x] Field decisions and check outcomes agree across SDK, CLI and HTTP.
      Browser tests cover the reason, highlight, edit, reset and exported result.
- [x] Publish the precision and recall trade-off for the chosen thresholds.
      Record false assignments and unresolved values separately.
- [ ] Demonstrate an improvement in a measured bottleneck without losing
      correct fields, increasing false alarms or exceeding the runtime budgets.

## M12 Verify billing conditions

**Goal.** Extend the existing cargo checks to recognize more ways of stating
the same billing policy. Explain exactly which clause applies and how the
expected amount was calculated.

### Work

1. Extract explicit terms from the invoice. Retain the clause, page, service,
   shipment or waybill, currency, unit, rate and applicable scope. A reference
   to an unavailable purchase order does not establish an agreed price.
2. Map supported clauses to a small set of named operations, such as a fixed
   rate per unit, the higher of two weights, a once-per-waybill fee or a credit.
   Parse only recognized phrases with bounded patterns. Require matching scope,
   units, operands and exclusions before applying a named Python function.
3. Validate quantities and rates separately from multiplication. Reconcile
   printed rows, section subtotals, combined subtotal, tax, payments and balance.
   Preserve each original check independently of proposed corrections.
4. For a failed check, show the printed amount, expected amount, signed
   difference, formula and supporting pages. Link both occurrences of a
   suspected duplicate. Explain when multiple findings depend on the same row.
5. If terms conflict, units differ, the evidence is incomplete or the policy is
   unsupported, report an unresolved condition. Never generate executable rules
   from free text or assume that an absent rate, discount or tax is zero.

### Conditional discounts

For “Shipments exceeding 1,000 kg receive 20% off fuel, excluding refrigerated
cargo”, extract the strict threshold, service, discount and exception together.
With an explicit non-refrigerated shipment of 1,200 kg at AED 2/kg, the expected
fuel charge is AED 1,920.00. At exactly 1,000 kg the discount does not apply.
For a refrigerated shipment, retain the full rate. If the shipment type is
missing, a clause is incomplete or two applicable terms disagree, return
`unknown` and show the clause. A partial phrase match cannot authorize a
discount.

Parse terms once per relevant section and index charges by service and waybill.
Verify time and memory on repeated charges across ten pages. Keep unsupported
policy wording visible for review and count it in the limitations report.

### Six-page cargo acceptance scenario

Build a fictional equivalent of the reported invoice. Use synthetic identifiers
and independently verified values. All amounts below are in AED. The SDK's
signed difference is **expected minus printed**. A negative difference means
the printed charge is higher than the calculation.

| Page and item | Evidence and calculation | Printed | Expected | Difference |
|---|---|---:|---:|---:|
| 1 · Line 01, freight | 1,240 kg × 9.25 | 11,650.00 | 11,470.00 | −180.00 |
| 2 · Line 10, fuel | max(820, 950) kg × 2.00, billed at 1,000 kg | 2,000.00 | 1,900.00 | −100.00 |
| 3 · Shipment subtotal | Sum the printed shipment rows | 19,135.00 | 19,225.00 | +90.00 |
| 4 · Line 27, security | 800 kg × agreed 1.50, billed at 1.75 | 1,400.00 | 1,200.00 | −200.00 |
| 5 · Line 40, documentation | Same waybill as page 2 line 13, charged once per waybill | 320.00 | 0.00 | −320.00 |
| 6 · Line 48, service credit | Credit memo requires a deduction of 150.00 | +150.00 | −150.00 | −300.00 |
| 6 · Invoice total | Printed combined subtotal 84,149.00 + tax 0.00 | 84,549.00 | 84,149.00 | −400.00 |

The last row tests the printed summary in isolation. Do not add all seven
differences to claim a net overcharge. After a reviewer changes a line,
recalculate dependent totals in order and show which discrepancies remain.

**Where to work.** Extend `extract/invoice/cargo.py`, `validate/cargo.py`,
`validate/invoice.py` and `review.py`. Keep reusable arithmetic separate from
how an invoice phrases a billing term.

**Ready when**

- [x] The six-page fixture produces all seven intended findings, each linked
      to its evidence. A corrected counterpart has none of those failures.
- [x] A second supplier layout rephrases the same terms and changes their
      location. A legitimate fee on a different waybill remains valid.
- [x] Missing terms, conflicting rates, mixed units and ambiguous credits
      produce no unsupported correction. Test each case independently.
- [x] Test the threshold below, at and above 1,000 kg with excluded,
      non-excluded and unidentified cargo. A missing exception never becomes
      an automatic discount.
- [x] The UI explains why 1,000 × 2.00 is arithmetically correct yet violates
      the documented weight rule. Editing the billed weight reruns dependent checks.

## Table discovery and verification

### M12.1–M12.6 in the checkout

| Stage | Behavior |
|---|---|
| M12.1 | `ScanResult.tables` stores ordered headings and rows, null cells, raw text, source type, page and normalized boxes. The invoice fields and line items remain separate. Older drafts without the new properties still deserialize. |
| M12.2 | The layout pass uses horizontal gaps and stacked labels to separate left or right sidebars. Footer evidence remains available for supplier conflicts. |
| M12.3 | The table pass groups neighboring words and matches left, right or center alignment. It keeps unfamiliar headings, separates reference and summary tables from charges, and retains unclassified tables for review. |
| M12.4 | `links` points to matching identifier cells using zero-based table, row and column indices. Pages start at one. Waybill separators are normalized for comparisons only. Multiple matching register entries block a unique lookup. |
| M12.5 | The validator applies explicit rates, free units, charge ceilings, per-waybill hour limits, included services and credit references. It compares line components, section subtotals, printed summary entries, tax, receipts and balances separately using Decimal. |
| M12.6 | `coverage` counts charge rows, rows with a conclusive individual check, unknown checks and unclassified tables. The browser shows gaps, evidence and component corrections. Edits rerun validation without changing printed readings. |

**Scope.** This is a geometry-based extractor for English invoices. It works
best with separated, aligned columns and explicit headers. Merged cells,
interleaved notes, multi-line headers, damaged scans and text without stable
alignment can leave gaps. A table can be read without understanding its
financial meaning. The count of checked rows is a lower bound on work performed,
not an estimate of recall. A missing table can escape detection entirely.
Cross-page financial rules currently cover a subset of English shipment terms.
Unsupported wording, units and exclusions still require human review.

### M12.7 layout probes

Run from a development checkout with the development extra installed.

```sh
python -m benchmarks.layouts
python -m pytest -q tests/integration/test_schedules.py
```

The [fictional documents](../benchmarks/layout_samples.py) are separate from
the [expected findings](../benchmarks/layouts.py). Five small clinic, utility,
equipment, contractor and unfamiliar-column examples preserved every supplied
heading and cell. Four produced billable rows. The fifth remained unclassified.
Six-page examples with left and right sidebars each produced nine expected
findings. A corrected control had no failures or unknown checks. Additional
controls cover ambiguous identifiers, currency conflicts and missing caps.
These are development probes, with no claim of general accuracy on unseen
invoices. The separate M14 families remain reserved.

### M12.8 optional language model experiment

The [offline benchmark](../benchmarks/interpret.py) uses twelve fictional
English clauses. Nine have an applicable monetary cap, hour limit or credit,
and three require abstention. The classifier chooses a category only. It never
receives an uploaded document, supplies amounts or runs generated code.

| Approach | Correct applicable categories | Incorrect assignments | Missed applicable cases | Correct abstentions |
|---|---:|---:|---:|---:|
| Rules alone | 3 | 0 | 6 | 3 |
| Rules plus SmolLM2 135M Instruct, int8 | 6 | 4 | 1 | 1 |

In the local CPU trial, loading and verifying the model took 1.62 seconds.
Median time across the twelve decisions with fallback was 66 ms. The extra
false assignments rule out enabling this model in financial validation.
This small test measures classification only. It does not establish the
performance of other models or full rule extraction.

To repeat the comparison, use a separate development environment with
`onnxruntime`, `numpy` and `tokenizers==0.21.4`. Obtain
[`onnx/model_int8.onnx` and `tokenizer.json` from the pinned model revision](https://huggingface.co/HuggingFaceTB/SmolLM2-135M-Instruct/tree/12fd25f77366fa6b3b4b768ec3050bf629380bac)
and put both files directly inside a local model folder. The benchmark
verifies both hashes. The model and tokenizer are excluded from distribution.

```sh
python -m benchmarks.interpret
python -m benchmarks.interpret --model-dir /path/to/local/model
```

## M13 Local AI for unresolved invoice terms

**Implemented in the development checkout through M13.13.** The rules work
with AI off. The published 0.1.0a3 scanner predates these changes.

| Step | Work |
|---|---|
| M13.1 | Group related headings, line items, references and subtotals by section, including several shipments on one page. |
| M13.2 | Define structured billing rules for quantities, rates, dates, units, minimums, caps, credits and exceptions. Require source references. |
| M13.3 | Connect sections across pages using explicit identifiers. Keep ambiguous matches unresolved. |
| M13.4 | Evaluate pretrained Qwen2.5-1.5B-Instruct locally on selected clauses and rows. Start without LoRA. |
| M13.5 | Verify the proposed structure, values, units, scope and references against the original evidence. Python performs all arithmetic. |
| M13.6 | Invoke the model only when enabled and needed. If unavailable, timed out or unsupported by evidence, continue known checks and flag gaps for review. |
| M13.7 | Compare the baseline and AI path on unseen layouts. Record missed discrepancies, false alarms, time, peak memory and how often the model runs. |
| M13.8 | Use the results to decide whether to retain the fallback or test fine-tuning for specific recurring errors. |
| M13.9 | Recognize unfamiliar invoice titles using independent billing labels, charge rows or an explicit invoice total. Preserve conflicting readings for review. |
| M13.10 | Preserve narrow OCR columns, join split descriptions and separate shipment measurements, charge rows, summaries and trailing numbered tariffs. |
| M13.11 | Let local Qwen propose one missing column role or classify an unfamiliar tariff heading. Verify the proposal against the source before using it. |
| M13.12 | Check dimensional weight, rounding, rate thresholds, storage allowances, included services, credit memos and settlement against supported printed terms. |
| M13.13 | Return partial evidence when a later invoice page cannot be read. Report coverage gaps and show when the app skipped or used Qwen. |

### What the scanner checks

For invoices with a shipment register, each section ends with its printed
shipment subtotal. Its waybill and lot must
agree with a unique register entry. A carried amount must also reference the
correct source page. Reconcile each level against printed inputs to isolate
copying mistakes. Keep original spans and use Decimal for money. Unsupported
conditions and ambiguous links stay open for review.

For page-level shipments, read dimensions, piece count, gross weight, days
held and the master waybill separately from the charges. A supported tariff
can specify a volume divisor, a rounding increment and different rates below
and at or above a weight threshold. Use the rounded higher weight for the
specified services. Match the original waybill fee before flagging an
included relay service. Match a credit memo to its route and check that
rebates and deposits are deducted once. Keep the printed total separate
from the balance after payment.

### When local AI runs

Enable `ai="auto"` in the SDK, `--ai auto` in the CLI or the Qwen option in
**Help** before uploading. The scanner allows one local request per invoice
with a 15-second timeout. It considers these tasks in order.

1. **Column mapping.** A detected grid must have exactly one missing role
   among description, quantity, unit price and amount. Qwen receives up to
   eight candidate headings and their value types. Accept a unique mapping
   only if quantity times price equals the printed amount on at least two
   distinct price and amount pairs and at least two thirds of all rows.
   Preserve the other rows for discrepancy checks. Recheck each grid before
   reusing the proposal.
2. **Tariff heading.** Classify one unfamiliar heading using its printed
   clause. The whole clause must match a supported English rule. Check
   order references, currency and units before calculating a charge.
   An unrecognized exception can leave the tariff unresolved.
3. **Storage terms.** For a day-based charge linked to a unique register
   entry, propose which three printed numbers mean free days, daily rate
   and cap. Verify their positions and units before using them.

Qwen cannot restore missing pixels, generate amounts or authorize a payment.
Python calculates the results with Decimal. Review rechecks the evidence
without another model call. Missing weights, timeouts and rejected proposals
leave independent checks available. A missing `timings_ms.local_ai` means
the scanner skipped inference. Inspect `warnings`, `storage_proposal` and
`coverage.gaps` to distinguish a verified mapping from an unresolved one.

### Recovery limits and regression checks

Recovery needs readable text and aligned cells. If a later OCR recognition
pass fails, keep the readable invoice pages, report the page number and
withhold checks that need a complete set of rows. Missing OCR support and
documents without enough invoice evidence can still fail. A row with a
completed arithmetic check can still have an unresolved contract check.

Run these checks in the [development environment](../README.md#run-locally).
The unit tests use synthetic observations and controlled model answers.

```sh
python -m pytest -q tests/unit/test_invoice_recovery.py tests/unit/test_shipments.py
python -m benchmarks.ocr --engines rapidocr
```

In a separate local Qwen smoke test, the scanner recovered an “Extended
billing” amount column, mapped “Warehousing” to a supported storage rule
and rejected an unsupported exception. These examples exercise the new
paths. M14 still needs an independent evaluation of unfamiliar headings,
partly unreadable scans and tariff variants.

### M13.7–M13.8 evaluation and decision

The figures below record the original storage-only experiment, before
column mapping and tariff classification were added.

Run `python -m benchmarks.local_ai` with the checkout's developer and server
extras. Install the model in that environment first to exercise inference.
The benchmark uses 14 synthetic PDFs with varying column orders, clean charges,
exceptions and ambiguous references. Expected discrepancies are separate from
the PDF generator. The initial development cases informed the rules, so these
numbers describe a regression suite and do not estimate production accuracy.

| Local Apple Silicon run | AI off | AI auto |
|---|---:|---:|
| Missed discrepancies out of 7 | 3 | 1 |
| Documents with false alarms | 0 | 0 |
| Documents routed to Qwen | 0 | 7 |
| Verified proposals | 0 | 4 |
| Median scan time | 37.7 ms | 747.6 ms |
| Median scan time when routed | — | 1.58 s |
| Total time for all 14 scans | 0.55 s | 11.58 s |
| Peak sampled process-tree RSS | 65.8 MiB | 1,355.2 MiB |

The remaining miss put the daily rate before the free period. The verifier
left the charge unresolved. Keep Qwen opt-in and defer LoRA. The extra time
and memory are substantial, and this sample is too small to justify training.
Measure more independent clause families before broadening the fallback.
Cross-page links and date boundaries still require explicit evidence.

## Future work · Reuse verified corrections

**Goal.** Help a user with recurring invoices without silently retaining
documents or training on corrections. Start with local, reversible field mappings.

### Example

A reviewer confirms that “Learner level” means “Grade” on a school's invoice.
The next matching invoice says “Learner level 6”. DocuMind may suggest grade 6
using the new document's evidence. It must never copy grade 5 from the previous
student or apply the mapping to another school's unrelated layout.

### Work

1. Keep the existing [stateless review](../src/documind_extract/review.py) as
   the default. Applying an edit changes only the reviewed copy. Provide a
   separate opt-in action to remember a verified mapping.
2. Show a preview of what will be saved. Store only the approved label,
   target field, layout signature, matching anchors and mapping version.
   Treat even these as private. Exclude raw files, full OCR text, student names,
   account numbers, invoice identifiers, old field values and monetary amounts.
3. Store approved mappings in a user-controlled local location outside the
   checkout and package. Keep storage ownership at the application boundary.
   Pass validated hints into the SDK without introducing a database dependency.
4. Require matching layout anchors and fresh source evidence. A mapping can
   suggest a field role. It cannot change arithmetic, overwrite a conflicting
   observation or introduce a new billing rule.
5. Index mappings by supplier and layout signature. Skip lookup entirely
   when disabled. Benchmark zero, 100 and 1,000 unrelated mappings and check
   that match time stays within the native page budget.
6. Let users inspect, disable and delete mappings. Show the reason for a
   suggestion. Revalidate edits and keep original exports reproducible with
   saved mappings disabled.

**Ready when**

- [ ] A normal scan, edit, export and reset writes no persistent learning data.
      An opted-in mapping survives restart and helps a matching new document.
- [ ] Changing supplier, removing the anchor or moving to an incompatible
      layout prevents reuse. Conflicting hints require review.
- [ ] Deleting a mapping restores the original behavior. Malformed mappings
      are rejected safely. No saved mapping appears in logs, Git or packages.
- [ ] Report performance with mappings separately from first-time suppliers.
      Never let a verified test correction influence the unseen-layout score.

## M14 Benchmark and release

**Decision.** Can a user process a new supplier's invoice accurately and
quickly on ordinary hardware? Identify exactly which documents still require
manual interpretation. Report the deterministic baseline separately from
the optional M13 path. Use the same independent, model-free scorer for both.

### Compare the same inputs

| Run | Configuration | Purpose |
|---|---|---|
| A | Released `0.1.0a2`, matching OCR assets | Establish a same-day reference |
| B | Phase 2 with saved mappings off | Measure first-time supplier performance |
| C | Phase 2 on a separate chronological sequence, mappings off and on | Measure the benefit of verified corrections on later invoices |

During development also compare adjacent milestones on identical inputs.
Disable one change at a time to isolate the effect of image cleanup, fuzzy
matching, retries and new validators. Keep the locked test for the final
comparison. Do not choose features using its scores.

### Scoring rules

A field prediction must match its **role, normalized value and source**.
Match predictions one-to-one. For a field that exists, a wrong value counts
as both a false positive and a missed correct value. A missing prediction counts
as a miss. An extra prediction for an absent field counts as a false positive.
An unresolved field is not a prediction. Never count a calculated value as an
extracted observation.

**Example.** Across 100 expected totals, the scanner returns 96 correct,
one wrong and three unresolved. Precision is 96/97 (98.97%) and recall is
96/100 (96%). Suppressing the wrong value alone improves precision but still
leaves four totals for review.

| Measure | Calculation or evidence |
|---|---|
| Precision | Correct predictions divided by all populated predictions, including extras |
| Recall | Correct predictions divided by all expected readable values, including values on failed scans |
| Coverage | Expected readable fields populated, right or wrong, divided by expected readable fields |
| Tables | Match annotated rows once in printed order. Report row precision, recall, exact amounts, signs and whole-table matches. |
| Billing | Match issue type, affected row or section, page and expected amount. Count missed findings, false alarms and unsupported suggestions. |
| Evidence | Audit highlighted pages and regions against annotations. Record wrong cell, wrong page and unsupported attribution. |
| Review effort | Count corrections, missing rows and unresolved fields per invoice. Measure review time separately with varied document order. |
| Reliability | Include every attempt. Count completed reviews, rejected files, failures, timeouts and unreadable inputs. Report undefined rates when denominators are zero. |

Keep v1 scoring unchanged for comparability. Implement these additional
metrics in a separate Phase 2 report, with tests for omissions, duplicates,
wrong signs, wrong source boxes and empty predictions. Define the acceptable
region overlap and normalization rules before calibration. Report readable
and intentionally unreadable cases separately. A confident guess for an
unreadable field is an unsupported prediction.

Publish counts by field, input quality and family, plus overall precision and
recall. Show results for each unseen supplier so a large, easy invoice cannot
hide a failure on a small layout. Estimate uncertainty by resampling whole
families when enough independent families exist. Do not count copies of the
same invoice as independent evidence of generalization.

### Timing and footprint protocol

1. Use the same reference machine, OS, Python, OCR weights, input bytes, thread
   settings and power conditions. Record the code revision and package versions.
   Test Linux installation separately. Keep other workloads quiet.
2. Follow the [M7 timing protocol](release.md#speed-and-memory). Use five cold
   starts, five warm-ups and three shuffled passes with a recorded seed.
   Measure one worker first, then two for throughput and memory. Score accuracy
   once per input and check repeated outputs for unexpected differences.
3. Alternate A and B across three paired sessions. For each group report median
   and p95 document time, p95 time per page, documents per second, retry rate,
   peak worker RSS and stage timings. Compute per-page time as document time
   divided by its page count. Use nearest-rank percentiles. Include timeout
   counts and elapsed time even when a scan fails.
4. Compare the median of the three warm p95 results for each configuration.
   Report the range across sessions. Treat changes within measurement noise
   as inconclusive. Record cold and warm API latency separately from SDK latency.
5. Build both releases in fresh environments on the same platform. Measure
   wheel bytes, change in installed bytes over an empty environment, runtime
   dependency count, OCR assets and peak memory. Exclude build tools and caches.
   Verify a native PDF works offline with the base package alone.

### Remaining limitations report

Publish a section in the release notes called **Where DocuMind still struggles**.
Group each failure by the earliest stage that lost correct information.
For each group, record affected files over total attempts, impact on users,
a reproducible synthetic case, the safest current behavior and the cost of
the next improvement. Include failures that have no practical fix yet.

| Failure group | Example | Measure and follow-up |
|---|---|---|
| Recognition | A faint minus sign disappears | Count sign errors and test whether a crop retry helps within budget |
| Layout | A wrapped description attaches to the next charge | Count shifted or lost rows and inspect the boundary |
| Terminology | “Aggregate payable” has two plausible meanings | Count wrong assignments versus unresolved labels and inspect context |
| Billing scope | A discount excludes refrigerated shipments | Count unsupported clauses and false accusations. Add a tested rule only when scope can be established. |
| Missing evidence | An invoice references a contract that is absent | Count unverifiable checks and explain what evidence is missing |
| Performance | Dense scans trigger excessive retries | Record time, memory, retry yield and the slowest stage |

Rank gaps by affected documents, financial impact and review effort. Distinguish
problems solvable with a better parser from those requiring new source material
or human judgment. Use the findings to prioritize the next release.

### Release decision

- Preserve the v1 critical monetary observations, known mismatch warnings,
  statement balances and signs. Investigate every changed result.
- Check the [performance targets](#performance-targets) separately for native
  and scanned inputs. Compare complete tables and corrections per invoice
  with A. Publish trade-offs even when an aggregate target passes.
- Require all seven cargo findings, clean controls and ambiguous-term tests.
  Block any feature that fabricates evidence or proposes unsupported corrections.
- Reject an optimization that gains speed by skipping rows, excluding slow
  inputs or weakening validation. If a change misses its budget, isolate or
  defer it and repeat the relevant development checks.
- Report release readiness per feature. Keep unverified behavior out of the
  default path. Retain human review and publish time savings only after a timed
  study. Never infer automatic acceptance accuracy from review-only results.

## Implementation and compatibility

Keep the existing [repository structure](plan.md#repository-structure).
Introduce files only in the milestone that needs them.

| Location | Responsibility |
|---|---|
| [SDK](../src/documind_extract/) | Page routing, evidence, parsing, label matching, validation and review |
| [API](../apps/api/) | Upload limits, isolated workers, feature availability and local configuration |
| [Web app](../apps/web/src/) | Show evidence and calculations, collect edits and manage opt-in mappings |
| [Synthetic fixtures](../tests/fixtures/synthetic/) | Reproducible documents, generator seeds and independent labels |
| [Tests](../tests/) and [browser tests](../apps/web/e2e/) | Unit, integration, review, compatibility and offline checks |
| [Benchmarks](../benchmarks/) | Frozen manifests, scoring, comparison reports and environment metadata |
| [Model manifest](../models/manifest.json) | Approved OCR engine and recognition asset metadata only |

The current [schema](../src/documind_extract/schemas.py) is strict and rejects
extra keys. Keep schema `1.0` readable. Reuse existing candidates, warnings,
checks and review reasons where possible. If structured provenance or mapping
metadata needs new fields, define a versioned response, migration examples and
compatibility tests before changing any client. Maintain the original
`native` or `ocr` source for every observation, including mapped fields.

### Verification commands

Run from the repository root with the development environment active. Follow
the [local setup](../README.md#run-locally) and [web setup](../README.md#local-review-app)
for dependencies. These commands exercise existing checks. Add Phase 2 tests
and scoring commands in their owning milestones.

```sh
python -m benchmarks.frozen
python -m pytest -q
python -m ruff check .
python -m ruff format --check .
python -m mypy src/documind_extract benchmarks
python -m benchmarks.release
```

For API or browser changes, install the server and OCR extras, Node.js
dependencies and Playwright Chromium first.

```sh
python -m pytest -q apps/api/tests tests/unit/test_review.py
python -m apps.api.schema
npm --prefix apps/web run build
npm --prefix apps/web test
```

## Release checklist

- [ ] Save the configuration, dataset hashes, code revision, hardware and
      benchmark comparison. Explain regressions, exclusions and remaining gaps.
- [ ] Build the wheel and source archive. Test a clean base installation,
      then the OCR extra with networking disabled during scans. Inspect both
      archives for private data, unintended dependencies and model weights.
- [ ] Exercise an unfamiliar invoice end to end. Verify the original page,
      calculation, edit, reset, reviewed JSON and CSV. Repeat with mappings off.
- [ ] Document configuration, resource costs, limitations, privacy controls,
      mapping deletion and how to run the native-only SDK.
- [ ] Publish the [remaining limitations report](#remaining-limitations-report) and raw measurement counts.
- [ ] Update README, PyPI guide, release notes and diagrams to match shipped
      behavior. Follow the [publishing guide](publishing.md) for an approved release.

## First task for M8

Start with one reproducible failing scan and its clean counterpart. Record the
page method, recognized words, extracted rows, failed checks and original source
boxes on the current release. Identify the first point where the two results
diverge. If the words are correct and the table is wrong, assign the case to
M9 and choose a genuine recognition failure for M8. This keeps image processing
changes tied to problems they can actually solve.
