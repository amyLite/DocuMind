# Phase 5 evaluation · Unfamiliar invoices

**21 December 2026 · Review only · Independent evaluation pending**

[Development plan and gates](phase-5.md) · [Phase 4 baseline](phase-4.md#results)

DocuMind recovered the printing rows in all 24 column orders and caught
the USD 20 excess without local AI. The consulting invoice still passes
3 × USD 80 = USD 240. Its agreement gives one free hour, so the service
should cost USD 160. The other services total USD 220. The corrected
invoice total is USD 380. The SDK reports a difference of −80.00.

A second version splits the three hours between two rows. DocuMind shows
one group correction and leaves the allocation to the reviewer. If the
allowance applies per visit, each affected row needs a visit identifier.
An expired term, missing external agreement or missing visit identifier
produces a review gap and no corrected total.

## What was measured

The [generator](../benchmarks/unseen_samples.py) creates fictional PDF
documents. [Expected values](../benchmarks/unseen_gold.py) are maintained
separately. The [scorer](../benchmarks/phase5.py) matches each row by
description, quantity, price and amount. A finding must match the charge,
printed value and expected amount once. Duplicate predictions count as
extras. A warning earns no detection credit. Derived totals are scored
separately. The tests also change column order, introduce competing values,
split allowances, edit identifiers and check restrictions.

The development set has 12 invoices. Translation and equipment rental
were reserved as two additional examples. All use a shared generator.
The implementation author supplied the expected values. There was no
independent annotator or real supplier sample. Scanned copies reuse the
same underlying invoices. These counts describe regression tests and
cannot establish accuracy across unfamiliar suppliers.

## Results by family

Each cell gives **exact rows / exact discrepancies**. Each native PDF and
its rendered PNG gave the same counts. Phase 4 off and auto agreed. The
two columns on the right show Phase 5.

| Synthetic family | Documents per format | Expected | Phase 4 | AI off | AI auto |
|---|---:|---:|---:|---:|---:|
| Design | 1 | 3 / 1 | 3 / 1 | 3 / 1 | 3 / 1 |
| Printing | 3 | 9 / 2 | 0 / 0 | 6 / 1 | 9 / 2 |
| Consulting | 8 | 25 / 3 | 25 / 0 | 25 / 2 | 25 / 3 |
| Translation, reserved | 1 | 3 / 1 | 0 / 0 | 3 / 1 | 3 / 1 |
| Rental, reserved | 1 | 2 / 1 | 2 / 0 | 2 / 1 | 2 / 1 |
| **Total per format** | **14** | **42 / 8** | **30 / 1** | **39 / 6** | **42 / 8** |

The additional mixed PDF has a native charge table and a scanned agreement.
All scanners read its three rows. Both Phase 5 modes found the missed allowance
and returned USD 380. Phase 4 missed the clause in both modes.

| Outcome per format | Phase 4 | AI off | AI auto |
|---|---:|---:|---:|
| Multiplication discrepancies found | 1/4 | 3/4 | 4/4 |
| Service allowance discrepancies found | 0/4 | 3/4 | 4/4 |
| Exact recalculated totals on eligible invoices | 0/4 | 3/4 | 4/4 |
| Unsupported corrections | 1 | 0 | 0 |
| Missed or unchecked conditions with no condition warning | 8 | 0 | 0 |
| Explicit abstentions, including incomplete agreements | 2 | 5 | 3 |
| Completed scans with an inference timeout | 0 | 0 | 0 |

Phase 4 suggested reversing a correctly discounted amount. Phase 5 raised
no false mismatches or review warnings on the three clean controls. In auto
mode, two of 14 invoices used Qwen. One asked about a monetary heading and
one about an expression for a waived service unit. The other three unresolved
cases required missing evidence or clarification. A separate exploratory
heading, “Extended billing”, resulted in abstention. The local model can
still miss plausible labels. It cannot supply a charge or payable.

## Speed and memory

Measured on macOS arm64, Python 3.11.1. Three paired sessions used identical
shuffled inputs, five warm-ups per cohort and reversed scanner order for the
middle session. Values are the median session p50 and p95 in milliseconds
per document, with AI off. The unchanged standard invoice p95 rose by about 2%.

| Native control | Scans per session | Phase 4 p50 / p95 | Phase 5 p50 / p95 |
|---|---:|---:|---:|
| 20 frozen invoices | 80 | 5.13 / 6.59 | 5.23 / 6.71 |
| Three statements | 60 | 7.57 / 13.06 | 7.61 / 13.32 |
| Four six-page freight variants | 32 | 34.70 / 36.72 | 34.60 / 36.08 |

- The first printing scan in a fresh process took 20.95 ms before and
  21.36 ms after. Peak process RSS for the short native run changed from
  58.84 to 59.56 MiB. This single comparison includes runtime noise.
- On the 12 development PNGs with AI off, median OCR time was 1,095 ms
  before and 1,170 ms in the final run. Median end-to-end time was 1,224
  and 1,305 ms. The mixed document took 173 ms, including 155 ms for OCR.
- An initial native model request took 3.11 seconds, above the proposed
  three-second target. After one warm-up, ten alternating native requests
  reached preliminary SDK results at 7.44 / 10.72 ms p50 / p95 and final
  results at 1.30 / 1.36 seconds. The largest model child used about 1,305
  MiB RSS. The browser and upload time are outside these SDK measurements.
- The browser now makes one upload. An instrumented two-page OCR scan
  counted two page recognitions, two layout discoveries and one model call.
  Draft review made no inference calls. The interactive budget is five
  seconds after the preview. The SDK inference timeout is 15 seconds.
  A cold worker hit the interactive deadline during testing. The app keeps
  preliminary evidence on timeout. Tests exercise both outcomes.

## Reproduce

Run from the checkout with developer dependencies. Install the OCR extra
for image probes and set up the optional local model to measure verified
auto-mode recoveries. Scans never install weights.

```sh
python -m benchmarks.phase5
python -m benchmarks.phase5 --ocr
python -m benchmarks.phase5 --held-out --ocr
python -m benchmarks.phase4 --passes 5
python -m benchmarks.phase3
python -m benchmarks.frozen
python -m benchmarks.run
python -m pytest -q tests apps/api/tests
```

The ignored reports in `benchmarks/reports/phase5*.json` include fingerprints
of scanner sources, generator, inputs, scorer and labels. Use `--output` to
keep separate runs. The Phase 4 comparison used a pre-change source snapshot
with the same scorer and identical input hashes.

The final comparison used scanner fingerprints `03ccc5cb5a` and
`42f2943e45` and scorer `c4ec069d97` (prefixes). The paired speed runs
preceded the last change to preserve visit identifiers. Repeating the full
synthetic comparison after that change gave the same finding counts.

## Verification

397 Python and API tests and 18 Chrome tests passed. The API test client
emitted a Starlette deprecation warning. Ruff, mypy, the web build, source
and wheel checks, and a clean core-only offline install passed. The frozen
invoice run retained 146/148 fields, 98/100 critical fields and 28/28 rows.
Phase 3 and 4 freight controls retained the expected findings and balances.

## Release decision

**Inconclusive for new suppliers.** Keep human review enabled and local AI
opt-in. Missing terms may escape discovery, especially indirect wording,
unusual typography or poor scans. General service checks cover explicit
English units, supported scopes, free quantities, included services,
minimums, caps and started blocks. The corrected invoice total is restricted
to reconciled, zero-tax examples without unclear adjustments. Reference
links are available to the reviewer. Unfamiliar grids still rely on local
column and product evidence for role assignment.

Before a broader release, collect independently labelled supplier families,
include real scan degradation and invoices with no discrepancies, and repeat
latency and memory measurements across supported machines. Keep the
[release criteria](phase-5.md#release-criteria) fixed through that evaluation.
