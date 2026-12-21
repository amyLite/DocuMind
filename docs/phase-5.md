# Phase 5 · Understanding unfamiliar invoices

**Development progress · M28–M34 · 21 December 2026**

[Results, timings and limitations](phase-5-results.md)

M28–M33 are implemented for the supported cases below. M34 has a synthetic
comparison. Independent evaluation remains open. The unchecked items below
describe work that is only partially complete.

- M28 uses separately authored answer keys and reserved synthetic families.
  There is no independent human review of these labels.
- M29 discovers candidate service terms alongside the existing schedule
  extraction. Unfamiliar clauses without any recognized signal can still be missed.
- M30 uses existing column alignment, the text classifier, value profiles,
  explicit rate evidence and bounded product checks. Cross-table references
  remain available for verification. They do not yet rank unfamiliar grids.
- M31 verifies a limited set of English clauses and preserves qualifiers.
  Unknown exceptions and unlinked terms remain unresolved.
- M32 uses local Qwen for one eligible question. The allowance route only
  accepts a narrow set of expressions with independently verifiable operands.
- M33 streams results from one isolated job. Editing, clearing or timing
  out stops optional work. The JSON endpoint remains available.

[Roadmap](plan.md) · [Phase 4 results](phase-4.md#results) · [Release criteria](#release-criteria)

## Goal

A reviewer should be able to upload an invoice from a new supplier, see
which charges DocuMind could verify and identify what still needs a human
decision. Keep routine scans fast and local. Avoid adding a parser for each
supplier or a new exact phrase for each failed test.

**Fix silent misses first.** When the arithmetic works but a relevant billing
condition remains unchecked, show the condition and the affected charge.
When the evidence supports a correction, show the original amount, calculation
and source locations. Keep the original document unchanged.

## Starting evidence

Three exploratory native PDF scans after Phase 4 recovered the supplier,
invoice number, date, currency and total. AI off and auto returned the same
findings. No case triggered Qwen. Recreate these examples as synthetic
regression fixtures in M28 before changing the scanner.

| Example | Current behavior | Required outcome |
|---|---|---|
| Design services | Read 3/3 rows and caught a USD 260 charge for 3 × USD 80. | Preserve the USD 240 suggestion and USD 20 overcharge without inference. |
| Printing | Found a three-row grid under “Run cost”, “Print job”, “Per copy” and “Copies”. Extracted 0/3 charge rows. | Recover 3/3 rows. For 80 copies at USD 3, preserve the printed USD 260 and show USD 240 expected. |
| Consulting | Read 3/3 rows and passed 3 × USD 80 = USD 240. Missed the complimentary first advisory hour and reported no gap. | Keep the multiplication pass. Check the agreement separately and show USD 160 expected, or flag the unresolved clause if its scope cannot be verified. |

These are development examples. The 23 findings in the Phase 4 freight
benchmark also come from a shared invoice family. Neither set measures
accuracy across new suppliers.

## Workflow

```mermaid
flowchart TD
    Read["Read native text or run offline OCR once"] --> Evidence["Retain cells, text, page references and source boxes"]
    Evidence --> Tables["Rank possible column roles using layout, values and wording"]
    Evidence --> Terms["Find possible billing conditions throughout the invoice"]
    Tables --> Link["Link charges, contract terms and supporting records"]
    Terms --> Link
    Link --> Checks["Check arithmetic, contract terms and totals separately"]
    Checks --> Gap{"Unresolved interpretation with enough evidence?"}
    Gap -->|No| Report
    Gap -->|Yes| Enabled{"Local AI enabled and within budget?"}
    Enabled -->|No| Report
    Enabled -->|Yes| Qwen["Ask Qwen one bounded question"]
    Qwen --> Verify{"Can Python verify the proposal against the source?"}
    Verify -->|Yes| Recheck["Recalculate affected checks with Decimal"]
    Verify -->|No or timeout| Report
    Recheck --> Report["Show verified findings and explicit coverage gaps"]
    Report --> Review["Review evidence, edit the draft and export"]
```

The scanner should distinguish **missing evidence** from **unclear meaning**.
A missing rate card requires evidence from the reviewer. An unfamiliar
heading over a consistent column of values may justify local inference.
Both paths must preserve checks that already succeeded.

## Delivery order

| Step | Deliverable | Exit test |
|---|---|---|
| M28 | Reproducible baseline and independent evaluation split | Reproduce the three outcomes above and detect deliberately broken predictions. |
| M29 | Visibility into unchecked charges and clauses | The consulting example can no longer appear fully checked while its condition is ignored. |
| M30 | Table recovery driven by document evidence | Recover the printing rows under changed wording and order. Leave ambiguous operands unresolved. |
| M31 | Contract interpretation and charge allocation | Apply a supported free allowance exactly once and explain the result across split rows. |
| M32 | Selective local Qwen fallback | Recover additional verified findings on unfamiliar wording within one request per invoice. |
| M33 | Fast review without repeated OCR | Show preliminary results, reuse evidence, cancel stale work and preserve edits. |
| M34 | Independent evaluation and release decision | Publish results by supplier family and input type, including misses, unsafe suggestions and latency. |

Complete each exit test before advancing. M29 is the first useful safety
improvement. Evaluate the M30–M31 results with AI off before deciding which
questions to send to Qwen.

### M28 · Freeze the baseline

Work in [benchmarks](../benchmarks/) and [integration tests](../tests/integration/).

- [x] Fingerprint the current scanner, generator, input bytes and answer
  keys. Capture the three examples in both modes. Store generated reports
  outside version control. Keep private documents out of fixtures and packages.
- [x] Create corrected twins, reordered columns, split services, misleading
  totals, missing agreements, conflicting dates and irrelevant prose. Include
  native PDFs, scanned pages and mixed documents. Keep ground truth separate
  from generators, prompts and runtime code.
- [ ] Split by supplier and layout family before tuning. Keep all variants
  and scans of one source together. Reserve independently reviewed, licensed
  or synthetic families for M34. Record who checked the expected amounts.
- [x] Extend the [billing scorer](../benchmarks/billing.py) to count missing
  rows, unrecognized relevant clauses, false alarms, unsupported corrections,
  incorrect amounts and documents that appear fully checked despite a miss.
  A duplicate prediction counts as an extra finding. A review warning never
  earns detection credit.

### M29 · Make missed checks visible

Extend [invoice extraction](../src/documind_extract/extract/invoice/),
[coverage](../src/documind_extract/validate/coverage.py) and
[the review panel](../apps/web/src/Review.tsx).

- [ ] Inventory candidate charge grids and billing sentences before assigning
  roles. Include footnotes, sidebars, agreement paragraphs and continuations
  on later pages. Exclude boilerplate using nearby service, quantity, timing
  and pricing evidence. Measure false warnings on ordinary payment instructions.
- [x] Track each candidate through discovery, linking and verification. Record
  the source and a reason when it cannot be checked. Distinguish unreadable
  cells, ambiguous roles, missing records, unclear scope and unsupported terms.
- [x] Keep arithmetic, contractual and reconciliation coverage separate.
  Show “3 rows checked for arithmetic · 1 billing condition unresolved” when
  appropriate. Link the reviewer to the clause and possible affected rows.
  Withhold any final payable that depends on unresolved evidence.
- [x] Keep existing draft readers working. Test no terms present, a relevant
  unresolved clause, a missing external agreement and an unrelated note.
  Do not manufacture a contract failure simply because no agreement appears.

### M30 · Recover unfamiliar tables without templates

Extend [column inference](../src/documind_extract/extract/invoice/columns.py),
[text classification](../src/documind_extract/extract/semantics.py) and
[cross-table links](../src/documind_extract/extract/relations.py).

- [ ] Build a compact profile per column using amount formats, currency,
  units, text shape, repetition, alignment and references shared with other
  sections. Reuse the current text classifier as one signal. Unknown words
  should lower confidence without discarding usable structural evidence.
- [x] Rank whole-table assignments. Initially retain up to three candidates
  per role and 32 joint assignments per grid. Measure recall and cost before
  adjusting those limits. Avoid enumerating all column permutations.
- [ ] Test repeated products, subtotals and cross-page matches independently.
  Allow incorrect rows to survive mapping. Never select the interpretation
  merely because it makes the disputed charge or grand total balance.
- [x] Require independent cues for quantity versus price. Multiplication is
  commutative. A unit, currency or clear heading can distinguish the operands.
  If only the amount is supported, return it with the other roles unresolved.
- [x] Test all 24 orders of the printing grid, an extra tax column, identical
  competing totals, missing cells, fractional quantities and a deliberately
  wrong subtotal. Preserve raw headers, values and coordinates.

### M31 · Interpret and verify billing conditions

Extend [billing](../src/documind_extract/validate/billing.py),
[contract checks](../src/documind_extract/validate/contract.py) and
[reconciliation](../src/documind_extract/validate/invoice.py).

- [ ] Represent a possible term with its service, operation, operands, units,
  currency, scope, validity period, exceptions and supporting spans. Link it
  to charge rows by service and reference. Keep competing matches visible.
- [x] Start with free quantities, included services, caps, minimums and
  time blocks. Reuse existing calculators. Separate language interpretation
  from the small set of financial operations Python is allowed to perform.
- [x] Allocate shared allowances by the stated invoice, visit, shipment or
  period. If a total is known but its distribution across rows is ambiguous,
  show the supported group total and withhold individual corrections.
- [x] Use Decimal and currency precision. Preserve the SDK convention
  `difference = expected − printed`. Recompute dependent totals once per
  underlying discrepancy. Never execute text or formulas supplied by a
  document or a model.

**Consulting acceptance case.** The first advisory hour on this invoice is
complimentary. The remaining hours cost USD 80 each. Three hours support
`max(3 − 1, 0) × 80 = 160`. The printed amount is USD 240, the SDK difference
is −80 and the overcharge is USD 80. The other USD 220 of charges stays
unchanged. With zero tax and no further adjustments, the corrected invoice
total is USD 380. Splitting those three hours across two lines must preserve
the same allowance. A first-hour discount per visit requires visit evidence.

### M32 · Ask Qwen only when it can help

Extend [mapping](../src/documind_extract/mapping.py),
[interpretation](../src/documind_extract/interpret.py) and
[scanner routing](../src/documind_extract/scanner.py).

- [x] Use the existing local Qwen model with AI off by default. Rank eligible
  questions by affected checks and available evidence. Include unclassified
  grids with several unclear headings and unlinked billing sentences even
  when all arithmetic passes.
- [x] Send at most one bounded question per invoice. Supply only the needed
  heading types or relevant clause and candidate references. Ask for a
  choice among supported interpretations or abstention. Keep personal data
  and unrelated document text out of prompts and logs.
- [x] Independently check the chosen references, units, scope, exceptions
  and printed operands. Reject invented numbers, ambiguous answers, malformed
  output and embedded instructions. Never let the model set a payable amount.
- [x] Compare off and auto on identical inputs. Test missing weights, a slow
  model, unsupported terms, reordered options and prompt injection. Retain a
  route only if it adds exact findings without new unsupported corrections.
  Defer larger models and fine-tuning until independent evidence justifies them.

### M33 · Keep the review experience fast

Extend the [local API](../apps/api/), [web app](../apps/web/src/) and
[draft review](../src/documind_extract/review.py).

- [x] Profile the existing second scan. Prefer a single isolated worker
  that emits preliminary evidence and then optional verified results within
  the same request. Prototype streaming before choosing the transport.
  Keep the synchronous SDK and existing JSON endpoint compatible.
- [x] Reuse the page text, OCR boxes, table profiles and reference index for
  that request. Avoid a second upload or OCR pass for interpretation. Keep
  document evidence in memory only for the current job. Discard it on
  completion, cancellation, timeout or disconnect.
- [x] Preserve the five-second interactive inference budget and 15-second SDK
  ceiling. Start the interactive clock after preliminary results. On timeout,
  retain completed checks and mark remaining questions unresolved.
- [x] Prove that editing, resetting, clearing or replacing an invoice cannot
  apply a stale model result. Test keyboard access, source links, JSON export,
  draft reload and recalculation without inference. Count OCR passes and model
  calls directly in tests.

### M34 · Evaluate on unseen supplier families

Freeze the scorer and thresholds before opening the reserved set. Compare
Phase 4, Phase 5 with AI off and Phase 5 with AI auto on identical bytes.
Publish raw counts by supplier family, native versus OCR input and billing
operation. Report clean invoices, abstentions, failures and timeouts separately.
If independent labels are unavailable or too sparse, keep the release
decision inconclusive and report only development results.

## Release criteria

These targets govern the [evaluation](phase-5-results.md). Use paired
warm runs on the same hardware as the baseline. Report cold starts, peak
memory, OCR duration, time to first review and total latency separately.

| Measure | Proposed gate |
|---|---|
| Existing controls | Preserve Phase 3 and 4 findings, balances, clean twins, statement behavior and draft readability. |
| Row recovery | At least 95% recall and 98% precision on independently labelled charge rows. Missing tables count as misses. |
| Independent discrepancies | At least 95% recall and 98% precision, matched once per underlying issue. |
| Correct amounts | At least 99% exact among matched calculable findings. Report missing suggestions separately. |
| Review safety | Zero unsupported corrections and zero silent contract misses on the labelled safety controls. Report false review warnings on clean invoices. |
| Settlement | Exact corrected totals on every fully specified benchmark case. Withhold dependent balances on incomplete cases. |
| Native speed | Standard invoice warm p95 under 500 ms and no repeatable regression above 10% on unchanged Phase 4 cohorts. |
| AI and OCR | Target routed native p95 under 3 seconds. Include timeouts. At most one model call and no repeated full-page OCR for AI. |
| Footprint | No additional mandatory runtime or weights. Preserve offline core installation and report incremental peak memory. |

Run the [existing verification commands](phase-4.md#results) throughout
development. Add `python -m benchmarks.phase5` in M28 and document its
inputs and outputs alongside the scorer. Before release, rerun API, Chrome,
static, package and clean-install checks. If a new route fails its gates,
disable that route and retain the coverage warning.

**Out of scope.** Automatic payment approval, cloud inference, persistent
supplier learning, passport extraction and new document types. Keep human
review in place throughout Phase 5.
