# DocuMind development

Use [the development plan](docs/plan.md) as a roadmap. Work on the requested
milestone only. Create directories as their features begin.

- Keep the installable SDK in `src/documind_extract/` and contract tests in `tests/unit/`.
  Keep web frameworks, databases and OCR runtimes out of the core dependencies.
- Preserve original observations, one-based page numbers and normalized source boxes.
  Use Decimal for money and default to review until calibration is tested.
- Use synthetic or explicitly licensed fixtures. Keep private documents, credentials,
  model binaries and local outputs out of Git and distribution archives.

## Verification

Use Python 3.11+ and install with `python -m pip install -e '.[dev]'` in a virtual
environment. Run from the checkout root.

```sh
python -m pytest -q
python -m ruff check .
python -m ruff format --check .
python -m mypy src/documind_extract benchmarks
python -m build
python examples/invoice.py
python -m benchmarks.run
```

Keep the synthetic PDF generator separate from the hand-reviewed JSON values.
For M1, exercise the clean, paid and conflicting invoices without rendering or OCR.

Keep benchmark PDF sources independent of CSV annotations. Preserve layout-family
splits and use only the development split for tuning. Ignore generated reports.

For OCR changes, install the OCR extra, run the offline rotated-image test
and compare installed engines with `python -m benchmarks.ocr --engines rapidocr`.
Keep model installation separate from document processing.

For packaging changes, install the wheel without extras in a fresh environment
outside the checkout. Check dependencies and import the public SDK as in
`.github/workflows/ci.yml`.
