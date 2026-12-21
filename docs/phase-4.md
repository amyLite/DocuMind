# Phase 4 · Invoice terminology and speed

[Roadmap](plan.md) · [Phase 3 evidence](phase-3-results.md) · [Results](#results)

**Goal.** Keep the meaning of a charge when a supplier changes the wording.
Prioritize small local computations. A label can suggest a role, but the
printed cells, reference register, units, currency and contract must support
any proposed correction. Keep human review, original wording and page boxes.
Do not train on user uploads, make network requests during scanning or add
a mandatory model download.

## Delivery order

| Step | Work | Evidence needed to proceed |
|---|---|---|
| M22 | Freeze terminology probes and measure the current scanner before editing it. | Compare findings, exact amounts, false positives, unresolved checks, balance, AI calls and native latency. |
| M23 | Build a small local text classifier from synthetic examples. Use context to distinguish identifiers, periods, monetary fields and pricing sections. Keep direct matches fast. | Test novel word combinations, competing roles and misleading qualifiers. Preserve the printed header. |
| M24 | Combine column predictions with table contents, repeated values and cross-page evidence. Use the same roles for extraction, linking and review. | Reordered grids and changed headings retain their links. Ambiguous columns or conflicting periods cannot authorize a correction. |
| M25 | Recognize pricing sections from headings and nearby clauses. Normalize equivalent units and phrasing only during interpretation. | Equivalent terms lead to the same Decimal calculation. Exceptions, unknown scope and missing evidence remain open. |
| M26 | Give optional local Qwen one bounded interpretation task when the fast path has insufficient confidence and supporting evidence exists. | Keep AI off by default. Recheck the proposal locally, handle rejection and timeouts and preserve results without inference on edits. |
| M27 | Compare both modes with the baseline and run regression, performance and packaging checks. | Publish counts and limitations. Keep independent supplier testing open until separately reviewed examples exist. |

## Evaluation

Use the Phase 3 scorer and unchanged answer key. Change words without
changing numbers. Include the previous failures, combined substitutions,
a reordered document, a clean twin, non-freight charges, missing evidence,
negative wording and deliberately conflicting columns. Keep generator,
annotations and scanner separate. Synthetic variants of one document are
correlated. They measure wording robustness, not supplier-wide accuracy.

Target all 23 exact findings and USD 700 payable for supported equivalent
freight variants with zero additional findings. A clean variant must remain
clean. Withhold a recalculated balance when important evidence is missing.
Keep the existing field and statement controls. Compare median and p95 on
identical warmed inputs. Investigate a repeatable increase above 10% on
unchanged native documents. Preserve the Phase 3 target of 500 ms p95 on
standard native invoices. Report model calls separately from the fast path.

## Design constraints

- Use reusable features, document context and the existing calculation
  operators. Avoid per-supplier branches and a lookup table for test phrases.
- Keep the in-memory text index small. Bound work per heading, reuse known
  features and avoid retaining document text between scans.
- Never relax a numeric comparison to make a proposed role fit. Keep units,
  negations, pricing tiers, rounding and conditions meaningful. An unfamiliar
  contract can require manual review even if the table is readable.
- Keep the public SDK, API, draft format and statement path compatible. No
  automatic payment approval, persistent supplier profiles or new document
  types in this phase.

## Results

**Implemented locally through M27 on 21 December 2026.** Keep the scanner
in human review mode. No new mandatory runtime, weights or service were added.

### M22–M25 · What changed

M22 saved a comparison copy of the pre-change scanner and used the Phase 3
annotations for 14 synthetic PDFs. The following table reports exact matches
on the printed and expected amounts. The two modes agreed on all 14 cases.

| Probe | Before | Phase 4 |
|---|---:|---:|
| Original six-page invoice | 23/23 | 23/23 |
| Billing period | 8/23 | 23/23 |
| Lot number | 8/23 | 23/23 |
| Agreed pricing | 2/23 | 23/23 |
| Hours written in full | 20/23 | 23/23 |
| Commenced blocks | 20/23 | 23/23 |
| Authorized hours | 21/23 | 23/23 |
| Advance applied | 21/23 | 23/23 |
| All seven changes combined | 1/23 | 23/23 |
| Reordered pages with three different headings | 2/23 | 23/23 |
| Equipment hire and procurement | 0/2 | 2/2 |
| Missing contract, two independently checkable issues | 1/2 | 2/2 |
| Clean twin | 0 false alarms, no payable | 0 false alarms, USD 700 payable |

Phase 4 returned USD 700 on every fully specified freight example. The
missing-contract version left 24 checks open and withheld the payable.
There were no extra findings on the 14 probes. The original figures are
development results from the local Phase 3 working tree.

**M23** builds a small word index in [semantics.py](../src/documind_extract/extract/semantics.py).
Each role has a vector learned from short synthetic examples. Less common
words carry more weight. Similarity and the margin over the next role
help reject ambiguous readings. The scores are ranking signals, not
calibrated probabilities. Unknown modifiers can trigger abstention.

**M24** uses the original header and cell values to resolve register keys
and billing periods. Duplicate identifiers, colliding headings and
incompatible periods cannot support a unique link. For charge tables,
[columns.py](../src/documind_extract/extract/invoice/columns.py) checks
candidate assignments against at least two distinct printed price and
amount pairs and at least two thirds of the rows. A four-column table
with a completely unfamiliar amount heading needs at least three rows,
known operands and an immediately following, independently matching
subtotal. Keep individual mismatches even if the table was recovered.

**M25** uses nearby rate clauses to support an unfamiliar pricing heading.
It keeps the original wording and source location. The calculator normalizes
equivalent expressions for units, approval and started blocks before
applying existing Decimal operators. It still requires a supported complete
clause. Tests include joint section titles, draft rates, exceptions, wrong
units, conflicting IDs, reset and draft reload.

### M26 · Optional local model and browser

The app requests an eligibility check with the first scan. The server uses
the SDK's question selection logic without invoking Qwen. A review gap by
itself no longer causes a second upload. If a question is eligible, the
stateless app still performs a second scan, which can repeat OCR. The
five-second interactive deadline can expire on slow scans. The original
results remain accessible.

For two unknown headings, the scanner tests the two possible assignments
against the rows. It asks one question only when one assignment survives.
The prompt uses stable heading order and coarse value types. It excludes
cell contents. Never infer the order of an unknown quantity and unit price
from their product alone. A conflicting answer leaves the mapping unresolved.

On a separate synthetic grid, the first local Qwen prompt gave inconsistent
answers when columns were reversed. With the revised prompt, both orders
recovered all three rows and preserved an incorrect amount of 40 with an
expected amount of 48. Local inference took 2.34 and 1.64 seconds. These
are two smoke tests. None of the 14 terminology probes needed inference.

### M27 · Speed and compatibility

The following figures are median p50 and p95 times in milliseconds per
document across three paired sessions on macOS arm64, Python 3.11.1,
with AI off. Each process warmed up five times per cohort. The cohorts
used the same input bytes and shuffled order before and after. The order
of the scanners was reversed in the middle session.

| Unchanged native inputs | Timed scans per session | Before p50 / p95 | Phase 4 p50 / p95 |
|---|---:|---:|---:|
| 20 frozen invoices | 80 | 5.06 / 6.54 | 5.08 / 6.55 |
| Three frozen statements | 60 | 7.60 / 12.98 | 7.59 / 13.12 |
| Four six-page freight controls | 32 | 34.32 / 35.33 | 34.55 / 36.12 |

The separate Phase 4 wording run used five shuffled passes. With AI off,
the 60 six-page scans measured 34.69 ms median and 40.76 ms p95. The
ten standard scans measured 8.68 ms median and 9.33 ms p95. Auto mode
measured 42.09 ms and 15.32 ms p95 respectively. These native PDF
measurements exclude browser rendering and OCR.

Verification passed 384 Python and API tests, 16 Chrome tests, static
checks, the web build, both distribution builds and the core-only offline
installation test. The frozen native invoice run retained 146/148 fields,
98/100 critical fields and 28/28 rows. The API tests still report a
Starlette test client deprecation warning.

Run the comparison from the checkout with developer dependencies installed.

```sh
python -m benchmarks.phase4 --passes 5
python -m benchmarks.phase3
python -m benchmarks.frozen
python -m benchmarks.run
python -m pytest -q tests apps/api/tests
```

The local report is written to `benchmarks/reports/phase4.json`. The
historical baseline is recorded above. To compare another revision,
run the same probes and scorer against both scanner versions.

**Remaining work.** The small English vocabulary cannot resolve arbitrary
supplier language. An unfamiliar rate structure, missing authoritative
records or conflicting evidence still requires review. Before any broader
release claim, independently label invoices from new suppliers, including
scans and ordinary invoices with no errors. Measure timeouts, incorrect
suggestions and missed issues by supplier. Keep those evaluation examples
separate from the vocabulary and development fixtures.
