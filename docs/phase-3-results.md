# Invoice review results for M15–M21

21 December 2026 · [Milestone plan](phase-3.md)

**Decision — continue with human review.** The offline scanner can suggest evidence-backed amounts for supported layouts. There is no automatic acceptance or supplier-wide accuracy claim. The optional local model remains off by default. No additional model, hosted service, database or mandatory dependency was added.

## How to try it

Open an invoice in the local review app. Open **Checks**, choose a mismatch or focus the flagged amount under **Line items**. Compare the original page with the calculated amount and select the source links to inspect the rate or register. **Use calculated amount** fills the editor. **Apply** changes the draft. **Reset** removes the edit. Exported JSON retains the original scan, individual corrections and review status.

The immediate correction answers what the printed inputs support at that step. **Recalculated payable** separately answers what the document would owe after supported corrections. The local difference is expected minus printed. The overstatement is printed balance minus corrected balance. A carried subtotal and its underlying errors must never be added together. An incomplete calculation stays pending evidence.

The stateless API recomputes checks from observations on each request, without rerunning extraction or AI. A local Python caller can also keep a single in-memory review session, reuse unaffected billing rows and discard it when done. Each call supplies the current set of edits.

```python
from documind_extract import DocumentScanner, Edit, ReviewSession

original = DocumentScanner().scan("invoice.pdf")
session = ReviewSession(original)
initial = session.review([])
# Example for a draft where the reviewer has checked the first line.
changed = session.review([Edit(row=0, field="amount", value="45.00")])
reset = session.review([])
```

## M15–M18 results

The pre-change working tree already contained local Phase 2 work. It was preserved as the comparison snapshot. Before changes, the original synthetic layout yielded 16 rows, no links, two missing summary fields, zero of 23 expected findings and one false alarm. Its earliest estimated misses were 4 missing row references, 1 missing field, 11 linking gaps, 5 rule gaps and 2 reconciliation gaps. The first measured scan took 67.25 ms, including 38.77 ms native reading, 7.45 ms layout, 11.96 ms matching, 5.55 ms extraction and 3.01 ms validation. These diagnostics identify investigation priorities, not independently annotated causes.

The generator, annotations and scorer are separate. Matching uses document, reference, field and rule. Amount checks require both printed and expected values, with currency and sign. Two cargo layouts reuse the same 23 labels, so their results must not be treated as 46 distinct business cases. An independent human review of the synthetic labels remains open.

| Native development input | Baseline hits / false positives | Current hits / expected | Wrong amounts | False positives | Unresolved checks | Corrected payable |
|---|---:|---:|---:|---:|---:|---|
| Six-page freight | 0 / 1 | 23 / 23 | 0 | 0 | 0 | USD 700.00 |
| Reordered freight | 0 / 1 | 23 / 23 | 0 | 0 | 0 | USD 700.00 |
| Corrected twin | 0 / 0 | 0 / 0 | 0 | 0 | 0 | USD 700.00 |
| Missing agreement | 0 / 1 | 2 / 2 | 0 | 0 | 24 | Withheld |
| Equipment hire | 0 / 0 | 1 / 1 | 0 | 0 | 0 | No balance supplied |
| Procurement, progressive | 0 / 0 | 1 / 1 | 0 | 0 | 0 | No balance supplied |
| Procurement, whole quantity | 0 / 0 | 1 / 1 | 0 | 0 | 0 | No balance supplied |

Both modes returned the same counts on these seven documents, with no inference or timeout. The complete freight inputs each have 11 register links, 8 component findings, 7 service findings, 5 journal findings and 3 settlement findings. Printed balance USD 804.00 less corrected balance USD 700.00 gives USD 104.00 overstatement. The missing-agreement case still checks summary copying and balance arithmetic. No charge is corrected solely because two values repeat.

## M19–M20 results

The deterministic pass runs first. Auto mode ranks unresolved interpretations and can ask local Qwen2.5-1.5B-Instruct Q4_K_M one bounded question. Python validates the returned choice against source evidence. It owns all financial calculations. The web app displays preliminary results during the optional second scan. Editing or clearing the document cancels that request. The interactive deadline is five seconds. A timeout retains preliminary checks and a visible warning.

On 14 synthetic shipment controls, deterministic mode missed 3 findings and auto missed 1. Neither mode raised a false alarm. Auto routed 7 documents and verified 4 proposals. There were no SDK timeouts or unavailable-model results. Two runs measured routed p50 of 1.80 and 2.15 s, p95 of 6.09 and 6.08 s, and peak combined process RSS of 1,330 and 1,264 MiB. The 3 s routed p95 target was missed. Browser timeout recovery was separately exercised with a deliberately stalled response.

## M21 release checks

The frozen v1 evaluation contains 30 hashed inputs. Tests ran on macOS arm64 with Python 3.11.1 and eight logical CPUs, based on the local working tree at c7046864. The unchanged M14 test split covers native field extraction. Both modes and the pre-change scanner scored 14/14 boxed fields and 12/14 letterhead fields, with 7/7 rows. It contains no independently labelled supplier-wide billing truth.

| Frozen cohort | Files | Fields | Rows | Cold p50 / p95 ms | Warm p50 / p95 ms per page | Peak single-worker MiB |
|---|---:|---:|---:|---:|---:|---:|
| Native invoices | 20 | 146/148 | 28/28 | 16.06 / 16.10 | 4.91 / 5.66 | 56.8 |
| Native statements | 3 | 21/21 | 8/8 | 17.71 / 18.52 | 6.72 / 7.73 | 56.7 |
| 200 dpi development invoices | 12 | 92/92 | 15/15 | 1,291 / 1,773 | 690 / 1,064 | 592.5 |

The table reports a single frozen run with five fresh workers for cold first-document timings, five warm-ups and three shuffled passes. The 12 rasterized invoices reuse development layouts. No cohort failed consistency or review-status checks. No OCR retries occurred. The two native misses were supplier fields on the synthetic frames and panel cases. Critical native fields scored 98/100. A field match ratio alone does not establish precision on unseen suppliers.

### Paired native performance

Three paired sessions alternated the pre-change snapshot and current scanner on identical hashed input bytes. Each billing session used five warm-ups, three shuffled passes with seed 3169 and nearest-rank percentiles. Each mode had nine standard and twelve six-page timed scans per session. The following figures are medians across sessions, in milliseconds. Auto mode did not invoke Qwen on this group.

| Group | Before p50 / p95 | Current p50 / p95 | Current p95 range |
|---|---:|---:|---:|
| Standard, off | 9.29 / 11.24 | 9.20 / 11.90 | 9.48–12.32 |
| Standard, auto | 11.74 / 12.06 | 9.24 / 24.29 | 17.12–25.76 |
| Six-page, off | 36.13 / 55.74 | 37.10 / 69.81 | 62.96–73.04 |
| Six-page, auto | 46.88 / 61.62 | 37.11 / 47.57 | 38.59–48.46 |

Both standard groups met the proposed 500 ms absolute target. The more variable standard auto and six-page off results warrant a larger sample. On the original synthetic layout with AI off, median linking took 0.20 ms and validation 0.56 ms. One Chrome run took 290 ms from upload request to first review frame, including 12.2 ms from data availability to that frame. This is a single observation including API startup overhead per scan.

On the frozen set, warm invoice p95 per page changed from 7.81 to 8.26 ms. Statement p95 moved from 8.44 to 10.89 ms, outside the 10% relative target on nine timed scans per session. Native reading dominated. A separate three-pair check with 90 statement scans per session measured 11.00 ms before and 10.74 ms after. The short-suite discrepancy remains inconclusive. No statement parsing behavior changed.

The local verification passed 314 Python tests, a separate 23-test API and review run, 15 Chrome tests, Ruff, mypy, TypeScript and the web build. The API suite emitted a Starlette test-client deprecation warning. Both source and wheel archives were built and checked for unexpected files. A fresh core-only installation passed the offline SDK and CLI smoke test on macOS.

## Where DocuMind still struggles

- **Missing proof.** The missing-contract control cannot establish a final payable balance. Missing pages, conflicting lot references, ambiguous dates and unsupported conditions must remain in review. Obtain the register or authoritative rate schedule before relying on a suggested amount.
- **Interpretation.** One alternate storage clause remained unresolved in the 14-case AI comparison. A bigger model has not been shown to improve it. The current grammar is limited to supported English clauses, currency directions, rate units and explicitly documented exceptions. Arbitrary tax and discount policies cannot be inferred from a summary.
- **Coverage.** The development cases meet the proposed numerical billing gates, including 3/3 fully specified balances. There is no independent supplier billing cohort for estimating production recall, precision, amount accuracy or unsupported-correction risk. Collect independently reviewed examples, including valid repeated charges and exceptions, before reconsidering acceptance.
- **Performance.** The isolated model process can exceed the interactive deadline. Keep AI optional. Linux installation and a same-day paired OCR comparison remain unverified. No speedup claim is made.

The local run also produced ignored reports under `benchmarks/reports/`. The files `phase3.json` and `billing.json` contain synthetic case results. The local `phase3-evaluation.json` captures the pre-change comparison, paired native measurements, OCR profile and model controls. No user documents are included.

## Reproduce and roll back

Run from the repository root with the development environment active. The OCR suite, browser and local AI controls require their respective installed extras and local assets. Benchmark reports contain synthetic cases only.

```sh
python -m benchmarks.frozen
python -m benchmarks.billing
python -m benchmarks.phase3
python -m benchmarks.local_ai
python -m benchmarks.release --ocr
python -m benchmarks.run
python -m pytest -q
python -m pytest -q apps/api/tests tests/unit/test_review.py
python -m ruff check .
python -m ruff format --check .
python -m mypy src/documind_extract benchmarks
python -m apps.api.schema
npm --prefix apps/web run build
CHROME_CHANNEL=chrome npm --prefix apps/web test
python -m build
```

Disable optional inference in **Scan settings** or use the default SDK mode. For a full rollback, restore the previously tested SDK and corresponding web build together. Preserve original documents and draft exports. Rescan originals to regenerate checks with the restored version. The on-disk scan schema remains 1.0. No data migration or model change is required.

## Files changed for these milestones

| Area | Files relative to the indicated folder |
|---|---|
| SDK under `src/documind_extract/` | `__init__.py`, `scanner.py`, `mapping.py`, `review.py` |
| Extraction under `src/documind_extract/extract/` | `relations.py`, `invoice/__init__.py`, `invoice/evidence.py`, `invoice/items.py`, `invoice/sections.py`, `invoice/totals.py` |
| Rules under `src/documind_extract/validate/` | `billing.py`, `numbered.py`, `coverage.py`, `invoice.py` |
| Local app under `apps/` | `api/tests/test_api.py`, `web/src/main.tsx`, `web/src/Review.tsx`, `web/src/style.css`, `web/e2e/review.spec.ts` |
| Evaluation under `benchmarks/` | `billing.py`, `billing_gold.py`, `billing_samples.py`, `local_ai.py`, `phase3.py` |
| Tests under `tests/` | `integration/test_benchmark.py`, `integration/test_billing.py`, `unit/test_billing.py` |
| Documentation under `docs/` | `plan.md`, `phase-3.md`, `phase-3-results.md` |
