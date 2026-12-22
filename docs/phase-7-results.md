# Phase 7 · Passport review results

**22 December 2026 · Local development checkout · Independent UAT pending**

[Development plan](phase-7.md) · [SDK and UI instructions](../README.md#passport-review) · [Benchmark](../benchmarks/phase7.py)

## What is available

The [international layout study](passport-layouts.md) records a separate
development run on ten public images and lists the limits of that evidence.

- **M44** adds automatic and manual routing, an SDK allow-list, worker
  enforcement and an unknown result for unclear input. The router can
  look beyond an initial unlabelled register for invoice evidence.
- **M45–M48** read one TD3 identity page, preserve original observations,
  check the MRZ, compare it with visible fields and rerun checks after edits.
  Passport scans bypass Qwen. A two-digit year alone stays unresolved.
  A matching second page now adds address, family and document history
  fields with separate evidence. The original performance measurements
  below cover single-page examples only.
- **M49** adds the upload selector, a separate review screen, original
  source highlights, retry, corrections and redacted JSON by default.
- **M50** includes privacy checks, generated fixtures, a local benchmark
  and a manually triggered SDK benchmark for macOS, Windows and Linux.
  The measurements below cover one Mac. The release gates remain open.

The MRZ implementation follows the eighth edition of ICAO Doc 9303.
[Part 3, section 4.9](https://www.icao.int/sites/default/files/publications/DocSeries/9303_p3_cons_en.pdf)
includes amendments 1 and 2 through 20 March 2024.
[Part 4, section 4.2](https://www.icao.int/sites/default/files/publications/DocSeries/9303_p4_cons_en.pdf)
includes amendments 1 and 2 through 20 February 2026. The
[fixed parser tests](../tests/unit/test_passport.py) cover individual
check digits, the composite digit, optional data, damaged rows, incomplete
dates, extended numbers and truncated names. No identity or authenticity
decision is made.

## Measurement method

The [generator](../benchmarks/passport_samples.py) creates two fictional
identities with different layouts. One uses inline labels. The other
reverses the field order and places values below labels in two columns.
Both use English labels, Latin-script names and a three-letter nationality.
The [answer set](../benchmarks/passport_gold.py) is maintained separately.
These are development examples created and checked during implementation.
They do not constitute an independent evaluation.

One local arm64 Mac ran Python 3.11.1, RapidOCR 3.10.1 and the bundled
ONNX models. The benchmark blocked Python socket connections. Timing starts
with document bytes in memory and includes routing, OCR, any retry,
extraction and validation. Images were rendered before timing. Each
variant has two first scans for accuracy and six warm SDK observations
for timing, three per identity. With six observations p95 is the slowest.
Repeated scans and transformed images provide no additional independent
identities. The first native scan took 9.8 ms. The first PNG scan, including
OCR setup, took 1.66 s. Peak process memory was 708 MiB across the run.

| Input | Exact fields / 22 | MRZ format passed / 2 | Warm p50 | Warm p95 |
|---|---:|---:|---:|---:|
| Native PDF | 22 | 2 | 7 ms | 13 ms |
| PNG | 22 | 2 | 903 ms | 951 ms |
| JPEG | 22 | 1 | 900 ms | 1,133 ms |
| Scanned PDF | 22 | 1 | 924 ms | 1,195 ms |
| Rotated PNG | 22 | 2 | 881 ms | 921 ms |
| Skewed PNG | 22 | 2 | 1,018 ms | 1,090 ms |
| Blurred PNG | 20 | 1 | 866 ms | 1,355 ms |
| Simulated glare | 22 | 0 | 1,044 ms | 1,124 ms |
| Cropped PNG | 22 | 0 | 919 ms | 989 ms |

Both documents routed to passport for each variant. Passport number,
birth date and expiry matched all six expected values per variant. The
blurred samples returned 21 of 22 fields, with one wrong and one missing.
The glare and crop controls obscured the MRZ while leaving the printed
values visible. Each pair produced 14 unresolved checks. A complete set
of visible fields can coexist with an unreadable MRZ.

The initial OCR run confused the letter O and zero in the nationality
code. When the rest of a 44-character line is aligned, DocuMind can
reread the three-character region once. A recovered code must agree with
an independent printed code. The original line, cropped reading and warning
remain available for review. A conflicting code stays uncertain. One JPEG
and one scanned PDF still failed the format check. All image cases needed
a retry in this small run. Native pages needed none.

## Browser and regression checks

In Chrome the first upload of a generated PNG reached the visible number
and image in 2,407 ms. The next three took 1,864, 1,828 and 1,817 ms.
This includes upload and the local API's fresh worker per scan. Tests also
exercise mobile drop, type mismatches, retry, source highlights, edits,
reset, redaction, explicit full export and clearing the session.

The paired baseline used the checkout before M44 on the same machine.
The existing RapidOCR corpus retained 60 of 60 critical values across 12
documents. Per-page p95 went from 1,028 to 1,002 ms. Native statement p95
went from 13.6 to 14.6 ms. An invoice with line items went from 4.86 to
4.87 ms. One paid invoice exceeded the 10% investigation threshold in the
first 50-scan run, from 8.59 to 9.74 ms. Two subsequent 100-scan comparisons
in reverse order measured 8.64 to 9.37 ms and 8.74 to 8.81 ms. The increase
above 10% did not repeat.

## Reproduce and decide on release

From the checkout with the development and OCR extras installed, run the
following commands. The browser suite also requires the server extra and
a built web app as described in the [setup guide](../README.md#local-review-app).

```sh
python -m pytest -q tests apps/api/tests
python -m benchmarks.phase7 --ocr --passes 3
python -m benchmarks.ocr --engines rapidocr
npm --prefix apps/web test
```

The Phase 7 report contains counts and timings only. The SDK, CLI and local
API return sensitive observations and require private handling. Default web
exports omit values and raw evidence. Only synthetic data belongs in tests.

Keep passport support in developer review. Before release, run the
cross-platform workflow, independently annotate a larger set of authorized
samples, reserve unseen issuers and layouts, and measure unsupported-document
routing, camera distortion, multilingual labels, false matches and missing
values by cohort. Measure UI latency on additional machines. The 99%
accuracy goals cannot be established from two identities.
