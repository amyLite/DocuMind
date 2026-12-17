import json
from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from documind_extract import SCHEMA_VERSION, Check, Field, Page, ScanResult, Span

NATIVE = Page(number=1, method="native")
BOX = (0.62, 0.81, 0.90, 0.85)


def observed(**changes: object) -> Field:
    evidence = dict(raw="AED 1,050.00", page=1, bbox=BOX, source="native")
    return Field.model_validate(
        {**evidence, "kind": "money", "currency": "AED", "value": Decimal("1050.00"), **changes}
    )


def test_round_trip_preserves_evidence_and_types() -> None:
    result = ScanResult(
        document_type="invoice",
        pages=(NATIVE,),
        fields={
            "total": observed(),
            "invoice_id": Field(raw="0012", value="0012", page=1, bbox=BOX, source="native"),
            "issue_date": Field(
                raw="17 Dec 2026",
                kind="date",
                value=date(2026, 12, 17),
                page=1,
                bbox=BOX,
                source="native",
            ),
            "due_date": None,
        },
        checks=(Check(id="invoice_sum", outcome="pass"),),
        timings_ms={"native": 12.5},
        engine_versions={"example": "0.1"},
    )
    payload = result.model_dump_json()
    data = json.loads(payload)
    assert data["schema_version"] == SCHEMA_VERSION == "1.0"
    assert data["status"] == "review"
    assert data["review_reasons"] == ["uncalibrated_policy"]
    assert data["fields"]["total"] == {
        "kind": "money",
        "raw": "AED 1,050.00",
        "value": "1050.00",
        "currency": "AED",
        "page": 1,
        "bbox": list(BOX),
        "source": "native",
        "confidence": None,
        "additional_spans": [],
        "candidates": [],
    }
    assert data["fields"]["invoice_id"]["value"] == "0012"
    assert data["fields"]["issue_date"]["value"] == "2026-12-17"
    assert data["fields"]["due_date"] is None
    assert ScanResult.model_validate_json(payload) == result


def test_unresolved_observation_keeps_evidence() -> None:
    field = Field(raw="01/02/26", value=None, kind="date", page=1, bbox=BOX, source="native")
    assert field.model_dump(mode="json")["value"] is None
    assert field.raw == "01/02/26"


def test_mixed_page_keeps_wrapped_spans_and_disagreement() -> None:
    second = Span(raw="00", page=2, bbox=BOX, source="ocr")
    alternative = Span(raw="1,850", page=1, bbox=BOX, source="ocr")
    result = ScanResult(
        pages=(Page(number=1, method="mixed"), Page(number=2, method="ocr")),
        document_type="invoice",
        fields={"total": observed(additional_spans=(second,), candidates=(alternative,))},
        checks=(Check(id="invoice_sum", outcome="fail"),),
        review_reasons=("conflicting_total",),
    )
    assert ScanResult.model_validate_json(result.model_dump_json()) == result


@pytest.mark.parametrize("amount", ["-0.05", "0.00", "9007199254740993.27"])
def test_exact_money(amount: str) -> None:
    field = observed(value=amount)
    assert field.value == Decimal(amount)
    assert json.loads(field.model_dump_json())["value"] == amount


@pytest.mark.parametrize(
    "changes",
    [
        {"bbox": (-0.01, 0, 1, 1)},
        {"bbox": (0, 0, 1, 1.01)},
        {"bbox": (1, 0, 0, 1)},
        {"bbox": (0, 1, 1, 1)},
        {"page": 0},
        {"page": True},
        {"raw": "  "},
        {"source": "guess"},
        {"confidence": 1.01},
        {"confidence": -0.01},
        {"confidence": float("nan")},
        {"value": 1.05},
        {"value": "invalid"},
        {"value": Decimal("Infinity")},
        {"kind": "date", "value": "03/04/2026"},
        {"kind": "date", "value": "2026-02-30"},
        {"currency": "AE"},
        {"unknown_key": 12},
    ],
)
def test_invalid_fields(changes: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        observed(**changes)


@pytest.mark.parametrize(
    "changes",
    [
        {"schema_version": "2.0"},
        {"document_type": "receipt"},
        {"review_reasons": ()},
        {"pages": ()},
        {"pages": (NATIVE, NATIVE)},
        {"timings_ms": {"native": -1}},
        {"status": "accepted"},
        {"status": "accepted", "review_reasons": (), "fields": {"total": None}},
        {"status": "accepted", "review_reasons": (), "checks": (Check(id="sum", outcome="fail"),)},
        {"fields": {"total": observed(page=2)}},
        {"line_items": ({"price": observed(source="ocr")},)},
        {
            "transactions": (
                {"amount": observed(candidates=(Span(raw="0", page=2, bbox=BOX, source="ocr"),))},
            )
        },
    ],
)
def test_invalid_results(changes: dict[str, object]) -> None:
    base = dict(document_type="invoice", pages=(NATIVE,), fields={"total": observed()})
    with pytest.raises(ValidationError):
        ScanResult.model_validate({**base, **changes})


def test_passing_checks_do_not_supply_confidence() -> None:
    with pytest.raises(ValidationError, match="uncalibrated"):
        ScanResult(
            document_type="invoice",
            pages=(NATIVE,),
            status="accepted",
            review_reasons=(),
            fields={"total": observed()},
            checks=(Check(id="invoice_sum", outcome="pass"),),
        )


def test_explicit_decision_round_trip() -> None:
    result = ScanResult(
        document_type="invoice",
        pages=(NATIVE,),
        status="accepted",
        review_reasons=(),
        fields={"total": observed(confidence=0.99)},
        checks=(Check(id="invoice_sum", outcome="pass"),),
    )
    assert ScanResult.model_validate_json(result.model_dump_json()) == result
