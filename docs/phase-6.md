# Phase 6 · Fast, evidence-backed invoice review

**21 December 2026 · Development in progress · Review only**

[Initial measurements](phase-6-results.md) · [Roadmap](plan.md) · [Phase 5 evaluation](phase-5-results.md)

## Product decision

Show a reviewer the first defensible discrepancy as soon as it is available.
Keep looking for other errors and calculate the full impact in the background.
The first finding can justify a hold. Only the customer can decide whether to
contact a supplier, reject an invoice or release a payment.

Our six-page development example exposed the gap. Phase 5 read all 54 charge
rows and checked four subtotals, yet caught none of 30 labelled discrepancies.
The arithmetic expressions were inside single cells. The agreement and
settlement were only partly recognized. The model received no question.
An exploratory multiplication pass also produced a false alarm on a valid
capped fee. Both the misses and the false alarm belong in regression testing.

## Implementation status

M35 has a paired native benchmark and a first feasibility decision. Parts
of M36 and M37 now preserve numbered clauses, check inline arithmetic and
trace explicit page references. M38 has an offline prototype. It classified
only two of seven clauses correctly on the six-page example in its original
order. Keep it out of live checks. The next step is to test source-linked
operation selection and abstention. Full relationship binding, a persistent
session worker, progressive results for these checks and independent UAT
remain open.

## Target workflow

```mermaid
flowchart TD
    Input["Native text or local OCR once"] --> Source["Cells, clauses and references with source boxes"]
    Source --> Fast["Test directly supported arithmetic and rollups"]
    Source --> Compact["Group unresolved services and terms, omit unrelated text"]
    Fast --> Guard{"Could a limit or adjustment explain the difference?"}
    Guard -->|No| Early["Show verified findings and remaining gaps"]
    Guard -->|Yes or unclear| Compact
    Compact --> Route{"Local AI enabled and useful?"}
    Route -->|Yes| Batch["Session model interprets related conditions together"]
    Route -->|No| Gap["Retain explicit review gaps"]
    Batch --> Proof{"Do references, units, scope and operands agree with the source?"}
    Proof -->|No| Gap
    Proof -->|Yes| Math["Apply verified operations across rows with Decimal"]
    Math --> Final["Reconcile charges, adjustments and payments once"]
    Gap --> Final
    Early --> Final
    Final --> Review["Review findings, evidence and coverage"]
```

A multiplication pass establishes only arithmetic. A correct rate, quantity,
entitlement or payment requires separate evidence. A missing record stays
unresolved. Emit a preliminary finding only if later interpretation cannot
reasonably invalidate it. Preserve the original observations and the SDK
sign convention of expected minus printed.

## Delivery sequence

| Milestone | Implementation and exit test |
|---|---|
| M35 · Baseline and feasibility | Compare identical inputs before and after. Measure first correct finding, completion, clean controls, false corrections and misses. Test the installed Qwen model on a compact batch without the labels. Separate classification, executable checks and financial accuracy. |
| M36 · Compact evidence | Keep the existing page maps. Index expression operands, source fields, service groups, clauses and reference links once. Bound the model input, omit unrelated data and expose truncation. Prove reordered rows and repeated clauses keep their provenance. |
| M37 · Fast checks | Parse complete inline products across industries. Reuse Decimal precision. Separate adjustments, ambiguity, exchange rates and caps from plain extensions. Regression tests must catch simple arithmetic errors and spare valid capped charges. Recheck edits without model calls. |
| M38 · Batched interpretation | Compare a single constrained batch with individual questions, shuffled options and abstention. Use one verified local model instance for repeated work in a bounded session. Measure cold load, warm latency, peak memory, invalid replies and ordering sensitivity. Gate any live route on measured benefit. |
| M39 · Relationships | Bind quantities, effective dates, rates, receipts and prior charges to typed source references. Resolve only unique matches. Test duplicate names, split services, normalized identifiers, multiple periods and equal but legitimate charges. |
| M40 · Verified operations | Map proposed operations to a closed set of calculators. Verify scope, conditions, currency and units before execution. Support tiers, periods, allowances, floors, caps, inclusions, FX, reversals and payments in measured increments. Reuse an operation for every eligible row. Compare printed rollups locally and calculate a separate corrected balance without double counting. |
| M41 · Progressive review | Extend the existing single-upload stream. Run independent work concurrently where profiling shows a gain. Keep JSON clients compatible. Show first evidence, remaining coverage and a final result. Cancel pending work on edit, clear, replacement, timeout or disconnect. Preserve completed checks. |
| M42 · Runtime and privacy | Isolate a lazy model worker with an idle timeout, explicit close, bounded memory and a restart path. Clear inference context between jobs. Retain weights only. Test crash recovery and no cross-document leakage. Profile 1,000+ rows in memory. Defer persistent supplier caches until invalidation and opt-in storage are designed. |
| M43 · Independent UAT | Freeze scoring and thresholds. Evaluate unseen suppliers across industries, native, mixed and degraded scans. Compare AI off and auto on each machine. Publish failures and abstentions alongside successes. Keep insufficient samples inconclusive. |

Implement these as independent, reversible changes. Keep AI optional, local
and off by default. No supplier names, invoice IDs, line IDs or answer keys
belong in runtime decisions. Use synthetic or licensed material for committed
tests. Keep local samples and reports outside distribution archives.

### Model contract and go/no-go decision

Group candidate clauses and service types with opaque source IDs. Ask for
operation types and references. The model cannot supply money, executable
text, policy or a final verdict. Reject missing references, conflicting dates,
unknown units, unsupported exceptions and document instructions. Missing
evidence cannot be recovered by asking a larger model. Do not promote a
classification experiment to live checks based on category accuracy alone.

Benchmark once with fresh weights and repeatedly in a warm session. Reset
the model context between requests. Record model and prompt size, timeouts,
per-operation accuracy, exact verified findings added, and false positives.
If the small model misses the budget or fails verification, retain the fast
path and visible gaps. Compare alternatives on the same labelled inputs
before changing model size, adding an embedding runtime or fine-tuning.

## Proposed UAT gates

Measure p50 and p95 on named reference hardware. Start at upload, include
rendering and OCR, and record extraction, model load, inference, verification,
first visible correct finding and final rendering separately. Report SDK-only
timings separately. A missed finding is a miss and never a zero-millisecond
success. Measure time to first review on clean documents.

| Workload | First useful result, warm p95 | Complete, warm p95 |
|---|---:|---:|
| Simple digital invoice | 100 ms | 500 ms |
| Complex digital invoice | 300 ms | 2 s |
| Six-page digital invoice | 500 ms | 3 s |
| Single scanned page | 2 s | 4 s |
| Six scanned pages | Report by page | 10 s |
| Repeated similar documents | 200 ms | 1 s |

- Flag at least 99% of incorrect documents with a **correct** finding.
  A review gap, timeout or unrelated false alarm earns no detection credit.
- Target at least 99% finding precision and 90% individual issue recall.
  Match once by source, issue and amount. Record unsupported corrections,
  missing suggestions, false holds and incorrectly cleared documents.
- Target under 1% false alarms on clean invoices and exact calculations on
  supported operations. Require zero silent skips and zero unsupported
  corrections on safety controls. Never infer a clean bill from zero checks.
- Compare existing native p95 with the Phase 5 baseline and investigate a
  repeatable regression above 10%. No repeated full-page OCR for inference.
  Keep the current five-second interactive and 15-second SDK inference limits
  until the new route proves its budget.

Start with at least 100 independently annotated invoices across ten industries.
Include clean twins, errors that cancel each other, legitimate duplicates,
missing records and unusual layouts. Split by supplier and layout before
tuning. Report confidence intervals and denominators by cohort. One hundred
documents alone cannot substantiate a sub-1% false-alarm rate. Every example
used for development moves permanently into regression testing.

## Review outcomes

1. **Verified discrepancy** — show the printed value, supported calculation,
   difference, source and remaining untested areas.
2. **Insufficient evidence** — explain what could not be verified and why.
3. **No discrepancy in completed checks** — show coverage and preserve human
   review. This outcome is unavailable if material checks are unresolved.
