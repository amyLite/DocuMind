# DocuMind Phase 3 · Invoice validation across suppliers

**Milestones M15–M21** · [Implementation results and release limits](phase-3-results.md) · [Roadmap](plan.md) · [Phase 2](phase-2.md)

An invoice reviewer should be able to click a disputed charge, see the supported amount and calculation, find the evidence on the original pages and understand how the discrepancy affects the balance. If the evidence is insufficient, the reviewer should know exactly what is missing.

Keep M14 as the independent Phase 2 evaluation. Freeze its baseline before tuning Phase 3. Start with the existing offline Python scanner and optional Qwen2.5-1.5B-Instruct Q4_K_M. Decide whether to change models only after measuring which errors remain.

## Starting evidence

A six-page native PDF produced 36 extracted rows, 16 arithmetic passes, two unresolved checks and zero cross-table links. All 68 compared monetary observations matched the printed amounts, yet none of 23 labelled discrepancies was flagged. Correctly copying a charge and verifying that it is owed are separate tasks.

Five local scans per mode had medians of 119.2 ms with AI off and 120.4 ms with AI auto. Neither invoked Qwen. This is a diagnostic example, not a production latency estimate. The [earlier synthetic experiment](phase-2.md#m137m138-evaluation-and-decision) measured 1.58 s median on routed documents. Measure inference separately.

## Delivery sequence

| Milestone | Deliverable | Depends on |
|---|---|---|
| M15 | Independent fixtures, scoring and timing baseline | Frozen M14 reference |
| M16 | Reliable invoice fields, table roles and cross-page links | M15 |
| M17 | Reusable billing rules and explicit verification coverage | M16 |
| M18 | Reconciled totals and explainable corrections in the existing UI | M17 |
| M19 | One optional local Qwen request for unresolved evidence | M18 baseline |
| M20 | Responsive review and measured latency improvements | M18, M19 |
| M21 | Held-out evaluation and release decision | M20 |

M18 is the first useful end-to-end delivery. Review its accuracy and timing before expanding AI. Ship individual changes only after their checks pass. Preserve the current bank statement path throughout.

## M15 · Build the failing benchmark first

**Work in** `benchmarks/`, `tests/fixtures/synthetic/` and `tests/integration/`.

- [x] Generate a fictional six-page document with a summary, reference register, multi-column charge matrix, service rows, adjustments and terms. Use fresh identifiers, quantities, layouts and amounts. Keep private invoices, drafts and answer keys outside Git and packages.
- [ ] Have a reviewer independently calculate the expected results and verify them against unseen supplier families.
- [x] Never import expected values into the generator, scanner or model prompt. Include 8 matrix errors, 7 service errors, 5 adjustments and 3 settlement errors. Label 17 overcharges and 6 undercharges. Keep the existing seven-finding M12 fixture separate.
- [x] Add a corrected twin, a valid repeated charge, a variant with missing terms and a second layout with reordered pages and renamed columns. Include non-cargo examples such as equipment hire with free hours and procurement with quantity tiers.
- [x] Score one-to-one by document, stable row or lot reference, field and rule. Store printed, locally expected and corrected amounts separately. Extra predictions count as false positives. Record unresolved cases and missing rows, including those the scanner never discovered.
- [x] Record estimated first failures for the synthetic baseline, along with stage timings, AI invocation and peak memory.
- [ ] Independently classify failures from recognition through display on additional unseen billing layouts.

**Exit** — Reproduce the baseline failures without tuning to them. A deliberately removed finding lowers recall, a duplicate prediction lowers precision and a wrong amount fails the amount check. Keep the benchmark runnable while later milestones close the gaps.

## M16 · Recover fields and link evidence

**Extend** `extract/invoice/`, `extract/tables.py`, `extract/relations.py` and `schemas.py` under `src/documind_extract/`.

- [x] Recover invoice ID, issue and due dates, currency, subtotal, invoice total, advances and balance from headings, repeated headers, summary tables and standalone amounts. Keep competing candidates when the date locale, currency or role is ambiguous.
- [x] Distinguish reference, charge, adjustment, settlement and terms sections. Preserve each matrix amount as an addressable cell. Never count a summary or row total as another service.
- [x] Link rows to authoritative facts using explicit references, normalized identifiers and compatible service, period, currency and unit. Preserve the original identifier alongside its normalized key. A collision or missing link requires review. Never rely on page order or row position alone.
- [x] Retain one-based page numbers, normalized source boxes, original text and native/OCR provenance for every operand. Prefer existing schema fields. Version any required extension and test reading existing 1.0 drafts before changing consumers.

**Exit** — All unambiguous critical fields and matrix cells in the development fixtures are addressable. Reordering pages preserves links. Missing pages, colliding references and conflicting dates yield targeted gaps without invented values.

## M17 · Check whether each charge is justified

**Extend** `validate/contract.py`, `tariff.py`, `shipments.py`, `rates.py`, `schedules.py`, `invoice.py` and `coverage.py`. Reuse supported parsers and calculators before adding operators.

| Rule family | Inputs and boundary tests |
|---|---|
| Quantity and rate | Accepted versus billed pieces, chargeable weight, service zone, tariff effective dates and unit conversions |
| Pricing tiers | Progressive versus whole-quantity pricing, premiums, minimums and caps. Test below, at and above each threshold |
| Time charges | Free period, partial blocks, rounding direction, maximum blocks and billable hours. Test exact boundaries and one unit either side |
| Duplicates | Same normalized reference, service and coverage period. Require proof of once-only billing or included service before proposing zero |
| Adjustments | Contract FX rate and direction, credits, reversals, discounts, deposits, prior application and tax basis |

- [x] Use Decimal, currency precision and documented rounding order. Require source evidence for each rule, exception and effective date. Treat document text as data. Never execute document-provided formulas or model-generated code.
- [x] Track arithmetic, contractual and reconciliation checks separately. Report applicable, tested, failed and unresolved counts. An arithmetic pass alone cannot certify contractual correctness. Preserve review when a rate card or service record is absent.
- [x] Test an invoice billing two blocks at 45 each when evidence supports one. Arithmetic passes, the contractual check fails, the expected charge is 45 and the signed SDK difference is −45. Removing the evidence must remove the proposed correction.

**Exit** — Match the 20 independent detail findings in the fully specified synthetic case. Preserve legitimate repetitions. Run at least one non-cargo fixture through the same operators without supplier-specific code.

## M18 · Reconcile the balance and show the correction

**Extend** `validate/invoice.py`, `review.py`, `apps/web/src/Review.tsx`, API contract tests and browser tests.

- [x] First check each printed subtotal, carried amount, invoice total and balance against its immediate printed inputs. Then recompute from corrected underlying charges in dependency order. Track each root cause once. Reject circular dependencies and keep incomplete totals provisional.
- [x] Preserve the SDK convention **difference = expected − printed**. For the final payable balance, **overstatement = printed balance − corrected balance**. Convert external answer-key signs at the scorer boundary. Never sum downstream warnings into the net impact.
- [x] Example: a charge of 110 should be 100. If the summary repeats 110, the only independent error is 10. If the summary instead prints 115, its own copying error is 5 and the final overstatement is 15.
- [x] Reuse the existing expected-value panel. Clicking or focusing a flagged cell must show the printed value, supported amount, currency, plain-language difference, formula and clickable source regions. Distinguish a local arithmetic correction from the fully recalculated payable balance. When evidence is ambiguous, show the gap and withhold the suggested amount.
- [x] Keep edits reversible. Accepting a correction changes the draft only, reruns dependent checks without inference and preserves the original. Verify reset, export and reload. Never mark a partially checked document as fully verified.

**Exit** — Detect all 23 independent findings on the synthetic benchmark, including three settlement errors. Match the independently calculated payable amount to the smallest currency unit. The clean twin produces no false discrepancies. Test click, keyboard navigation, editing and reset in the browser.

## M19 · Use Qwen only for unresolved interpretation

**Extend** `scanner.py`, `mapping.py` and `interpret.py`. Keep AI off by default, optional, local and limited to one request per invoice.

- [x] Run deterministic checks first. Rank unresolved headings, column roles or supported rule clauses by how many checks they block. Select one bounded question and send only the relevant evidence. Skip inference when evidence is missing or conflicting.
- [x] Require a constrained proposal referencing supplied evidence and supported operators. Python verifies the source, units, exceptions and reference, then calculates the amount. Reject unsupported proposals without discarding completed checks.
- [x] Test missing weights, timeouts, malformed output, contradictory evidence and instructions embedded in documents. Preserve offline operation. Record routing reason, elapsed time and verified or rejected outcome without sensitive content.

**Exit** — Compare AI off and auto on identical inputs. Keep a new route only if it recovers correct findings without new unsupported corrections. Consider a larger model only for demonstrated interpretation misses with complete evidence. A missed table or skipped AI request is a pipeline issue.

## M20 · Keep review responsive

- [x] Measure extraction, linking, validation, inference and UI rendering separately. In a local review session, reuse the reference index and unaffected billing rows after edits. Keep HTTP validation stateless. Reuse parsed rules within a document. Defer persistent supplier learning until separately approved.
- [x] If inference delays review, let the web app show preliminary results while optional validation runs in the existing isolated worker. Keep the synchronous SDK compatible. Clearly mark pending checks, disable final verification while pending, cancel superseded work and reject stale results after edits or a new upload.
- [x] Start with the existing timeout as a safety ceiling. Test a shorter interactive budget with safe fallback to review. Treat timeouts as measured outcomes. Never hide them from latency statistics.
- [x] Run paired native timings and separate OCR and model checks on macOS.
- [ ] Complete the release comparison on the reference systems using the [M14 timing protocol](phase-2.md#timing-and-footprint-protocol). Proposed additional warm p95 goals on the reference machine are 500 ms per standard native invoice and 3 s per AI-routed native invoice, including validation. Record time to first review separately. Preserve the tighter existing per-page and regression targets for their original groups. Report OCR, complex multipage cases, cold starts and memory separately.

**Exit** — Publish timing distributions and failure counts for both modes. If a new route misses the budget, keep it opt-in or defer it. Never skip required checks to hit a time target.

## M21 · Decide what can ship

Freeze scoring and thresholds before opening the held-out layouts. Compare the M14 reference, Phase 3 deterministic path and Phase 3 AI auto on the same inputs. Publish raw counts per supplier family and input type, including clean documents, abstentions and timeouts.

| Proposed release gate | Measurement |
|---|---|
| Discrepancy recall ≥95% and precision ≥98% | Match independent issues one-to-one. A review-only warning does not count as a detection |
| Expected amounts ≥99% correct | Exact currency, sign and minor units across matched, calculable findings. Report missing amounts separately |
| Settlement accuracy 100% on fully specified benchmark cases | Match the independently reconciled final balance for each document |
| Zero unsupported corrections | Audit every proposed correction on missing, conflicting and adversarial evidence |
| Compatibility and speed | Preserve M12 and M13 controls, M14 field and timing gates, offline base install, statements and existing draft readability |

A small or unrepresentative sample remains inconclusive. Do not claim production accuracy from the 23-case example. Keep human review in place. Run the [verification commands](phase-2.md#verification-commands) and publish limitations, timing and rollback instructions before release.
