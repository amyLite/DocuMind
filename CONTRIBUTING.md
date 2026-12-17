# Contributing to DocuMind

Use Python 3.11 or later and follow the [development checks](README.md#development).
For app changes, also run the [API and browser tests](README.md#browser-and-api-tests).
Keep optional engines, web servers and model downloads out of the core SDK.

Use synthetic documents with independently written expected values. Include
a failing test for a bug, then check the field's original text, normalized value,
page and source box. Exercise a mismatch as well as a successful calculation.
Keep uncalibrated scans in review, including after corrections.

Run `python -m benchmarks.frozen` before comparing results. Tune only on the
development split. Keep each layout family together. If an input or annotation
needs correction, document why, review it independently and version the corpus
and baseline together. Do not refresh hashes just to make a failing check pass.

Keep personal documents, screenshots, raw exports, model weights, credentials
and local reports out of patches. See [security reporting](SECURITY.md).
