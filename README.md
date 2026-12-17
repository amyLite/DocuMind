# DocuMind

DocuMind is a Python project for extracting financial data locally and linking each
value to the text and page region it came from.

**M0 provides the SDK contracts.** You can construct, validate and serialize
results. `DocumentScanner` is a typing protocol. Reading PDF invoices starts in
M1. See the [development plan](docs/plan.md) for later milestones.

## Install from a checkout

Use Python 3.11 or later. The core requires Pydantic 2. No OCR models, PDF
libraries or web services are needed.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
```

## Create a result from sample data

```python
from decimal import Decimal

from documind import Field, Page, ScanResult

total = Field(
    kind="money",
    raw="AED 1,050.00",
    value=Decimal("1050.00"),
    currency="AED",
    page=1,
    bbox=(0.62, 0.81, 0.90, 0.85),
    source="native",
)
result = ScanResult(
    document_type="invoice",
    pages=(Page(number=1, method="native"),),
    fields={"total": total},
)
print(result.model_dump_json(indent=2))
```

Schema `1.0` defaults to `review` with reason `uncalibrated_policy`.
The example supplies the observation by hand. M0 makes no acceptance decisions.

- Pages start at 1. Boxes use normalized left, top, right and bottom coordinates
  from the upper left of the upright page.
- A field's `kind` distinguishes text, money and dates. JSON preserves amounts as
  decimal strings and dates as `YYYY-MM-DD`. An absent field is null. An unresolved
  observation keeps its evidence with a null value.
- Use `ScanResult.model_validate_json(payload)` to read a result and
  `ScanResult.model_json_schema(mode="serialization")` to inspect the output contract.
  The schema and Python package have separate versions.

## Development

With the virtual environment active, run these commands from the repository root.

```sh
python -m pip install -e '.[dev]'
python -m pytest -q
python -m ruff check .
python -m ruff format --check .
python -m mypy src/documind
python -m build
```

## License

DocuMind is licensed under the [Apache License 2.0](LICENSE).
