# Phase 6 · First measurements

**21 December 2026 · Development examples only**

[Plan and acceptance targets](phase-6.md) · [Scanner benchmark](../benchmarks/phase6.py) · [Model experiment](../benchmarks/phase6_model.py)

On the six-page exercise, the scanner now finds **4 of 30** labelled
discrepancies. The first correct result arrived within **148 ms at p95** in
the Python SDK. It arrived with the completed scan. There was no earlier
preview on this input. The remaining 26 issues are misses. The result is
enough to send the document for review, with no reliable corrected balance.

## What changed

The scanner preserves whole calculation cells, compares their products
against printed amounts and follows explicit references to earlier section
subtotals. Each check uses the original source boxes. It abstains when
conflicting evidence, a possible adjustment or an ambiguous reference
prevents a supported calculation. Numbered agreement clauses remain visible
even when DocuMind cannot execute them.

| Source in the six-page exercise | Printed AED | Supported AED | Expected minus printed |
|---|---:|---:|---:|
| FA, multiplication | 3,276 | 3,264 | −12 |
| FG, multiplication | 7,738 | 7,750 | +12 |
| T02, carried subtotal from page 3 | 2,456 | 2,384 | −72 |
| T03, carried subtotal from page 4 | 2,063 | 2,090 | +27 |

The two multiplication errors cancel each other in the total. A totals-only
check would miss both. The valid AED 250 capped fee was left for review
even though the uncapped product is AED 270. The scanner checked arithmetic
on 41 of 54 charge rows. A matching product leaves the quantity, price and
contractual entitlement open to further checks.

## Paired native PDF runs

Each column used identical PDF bytes, one initial scan and 20 measured
scans per case on the local arm64 Mac with Python 3.11.1. The baseline
used the working tree saved immediately before Phase 6. Timing starts with
PDF bytes in memory and ends at the SDK callback or return. The runs exclude
upload, rendering, browser work and scoring. No OCR was required. These
measurements do not establish end-to-end latency or performance on scans.

| Development case | Labelled | Before, exact / extra | Now, exact / extra | Completion p95, before → now |
|---|---:|---:|---:|---:|
| Inline products | 2 | 0 / 0 | 2 / 0 | 9.5 → 7.9 ms |
| Reversed columns and renamed heading | 2 | 0 / 0 | 2 / 0 | 6.9 → 6.9 ms |
| Clean products | 0 | 0 / 0 | 0 / 0 | 7.0 → 7.0 ms |
| Three-page summary | 1 | 0 / 2 | 1 / 0 | 10.1 → 10.1 ms |
| Clean summary | 0 | 0 / 2 | 0 / 0 | 9.9 → 10.0 ms |
| Local six-page exercise | 30 | 0 / 0 | 4 / 0 | 146.4 → 147.9 ms |

AI off and auto returned the same counts on all cases. Auto took 144.5 ms
at p95 on the six-page exercise. The experimental batch classifier was
disabled in both. The local case had no correct finding in all 20 baseline
runs and at least one in all 20 subsequent runs. Its median completion time
went from 134.9 to 135.7 ms with AI off.

The scorer matches page, row ID, printed and expected amounts once and checks
the signed difference. Duplicate and unmatched failures count as extras.
It currently scores ID-labelled charge and summary rows. It excludes derived
corrected totals and does not assess every type of financial error. Missing
detections have no first-finding time. Repeated timings are observations of
the same document, never independent accuracy samples.

## Local Qwen experiment

The offline experiment loaded Qwen2.5-1.5B-Instruct Q4_K_M once per run.
It sent only seven numbered clauses to the model and reset the context
between requests. The task was to identify each clause's main topic. The
model had no access to annotations. We reversed both the clauses and the
menu of choices and restored the answers to original order before scoring.

| Six-page exercise | Short codes | Named categories |
|---|---:|---:|
| Input tokens | 327 | 344 |
| Load / first batch after load | 952 / 898 ms | 931 / 1,919 ms |
| Warm batch p50 / p95 | 879 / 885 ms (5 runs) | 1,893 / 1,975 ms (3 runs) |
| Seven single calls, one trial | 2,252 ms | 3,273 ms |
| Batch correct / reordered correct | 2 of 7 / 1 of 7 | 2 of 7 / 4 of 7 |
| Single calls correct | 3 of 7 | 5 of 7 |
| Peak process memory | 1,285 MiB | 1,294 MiB |

The generated example scored 4/7 with short codes and 1/7 with names.
Both dropped to 0/7 when reordered. Categories are simpler than complete,
executable billing conditions. These two small tests cannot establish model
quality across invoices. **Keep this route offline.** The next experiment
should supply source-linked candidate operations and ask for a bounded
selection or abstention. Verify every selected operation in Python and
measure the additional correct findings, false corrections and latency.

## Reproduce from the checkout

Use the development environment. The final two commands also require the
optional local AI runtime and installed weights.

```sh
python -m benchmarks.phase6 --passes 20
python -m benchmarks.phase6 --passes 20 --auto --output benchmarks/reports/phase6-auto.json
python -m benchmarks.phase6_model --passes 5
python -m benchmarks.phase6_model --named --passes 3
```

The first two commands use generated PDFs. To include a local labelled
exercise, supply both `--pdf PATH` and `--key PATH`. The key contains an
`issues` array with `page`, `reference`, `printed_aed` and `expected_aed`.
Use decimal strings for the amounts. The key goes only to the scorer.
The model command accepts `--pdf PATH` alone and returns unscored categories
for local data. Keep private files and generated reports outside Git.
