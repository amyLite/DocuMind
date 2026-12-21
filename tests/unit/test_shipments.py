"""M13 contracts on fictional documents. These tests never require model weights."""

import subprocess
from types import SimpleNamespace

import pytest

from benchmarks.shipment_samples import shipment_invoice
from documind_extract import DocumentScanner, ScanResult, interpret
from documind_extract.review import Edit, review_document
from documind_extract.schemas import StorageProposal

ALT = "1 complimentary day followed by 14.00/day up to 42.00 per shipment."


def failed(result):
    return {c.id: c.calculation.expected for c in result.checks if c.calculation}


@pytest.mark.parametrize("reverse", [True, False])
def test_register_and_independent_reconciliations(reverse, monkeypatch):
    monkeypatch.setattr(interpret, "propose", lambda _: pytest.fail("unexpected inference"))
    result = DocumentScanner(ai="auto").scan(shipment_invoice(reverse=reverse))
    assert len(result.line_items) == 8
    assert result.coverage.checked_rows == 8 and not result.coverage.gaps
    assert [t.role for t in result.tables] == ["reference", "charges", "charges", "summary"]
    assert result.line_items[0]["shipment"].raw == "R"
    assert result.line_items[4]["shipment"].raw == "S"
    assert result.line_items[4]["air_waybill"].page == 2
    assert result.fields["summary_s_amount"].page == 3
    assert failed(result) == {"item_2_storage_charge": "42.00"}
    assert result.checks == review_document(result, []).checks
    assert not failed(DocumentScanner().scan(shipment_invoice(clean=True, reverse=reverse)))


def test_contract_corrections_and_independent_carry():
    result = DocumentScanner().scan(shipment_invoice(clean=True))
    edits = [
        Edit(field="amount", row=i, value=v)
        for i, v in enumerate(
            ["110.00", "42.00", "12.00", "35.00", "40.00", "4.00", "24.00", "14.00"]
        )
    ]
    edits.extend(
        [
            Edit(field=k, value=v)
            for k, v in [
                ("shipment_r_subtotal", "181.00"),
                ("summary_s_amount", "56.00"),
                ("adjustment_dn-4", "-9.00"),
                ("adjustment_z-5", "5.00"),
                ("balance_due", "200.00"),
            ]
        ]
    )
    review = review_document(result, edits)
    assert failed(review) == {
        "item_1_carriage_charge": "100.00",
        "item_4_fuel_charge": "30.00",
        "item_5_carriage_charge": "30.00",
        "item_6_screening_charge": "9.00",
        "item_7_handling_charge": "16.00",
        "item_8_storage_charge": "0.00",
        "shipment_r_subtotal": "199.00",
        "shipment_s_subtotal": "82.00",
        "summary_r_amount": "181.00",
        "summary_s_amount": "55.00",
        "page_subtotals_sum": "240.00",
        "adjustment_dn-4": "-10.00",
        "adjustment_z-5": "-5.00",
        "payment_balance": "194.00",
        "invoice_sum": "235.00",
    }


def test_explicit_duplicate_requires_matching_original_and_inclusion():
    result = DocumentScanner().scan(shipment_invoice(clean=True))
    for ref in ("123 00123 456", "12300123456", "999-99999999"):
        review = review_document(
            result,
            [
                Edit(row=6, field="description", value=f"E-filing / {ref}"),
                Edit(row=6, field="unit", value="file"),
            ],
        )
        if ref.startswith("123"):
            assert failed(review) == {"item_7_duplicate_documentation": "0.00"}
        else:
            assert not failed(review)
            assert review.coverage.unresolved_checks


@pytest.mark.parametrize(
    "kwargs", [{"repeated": True}, {"other_currency": True}, {"wrong_page": True}]
)
def test_unclear_scope_never_supplies_correction(kwargs):
    result = DocumentScanner().scan(shipment_invoice(clean=True, **kwargs))
    assert result.coverage.unresolved_checks and not failed(result)


def test_verified_ai_uses_one_clause_and_rechecks_evidence(monkeypatch):
    data = shipment_invoice(ALT)
    calls = []

    def synthetic(*args, **kwargs):
        calls.append(kwargs["input"])
        return SimpleNamespace(stdout=b"A")

    monkeypatch.setattr(interpret.subprocess, "run", synthetic)
    baseline = DocumentScanner().scan(data)
    assert not calls and not failed(baseline)
    assert baseline.coverage.unresolved_checks == 2
    for options in ({"repeated": True}, {"other_currency": True}):
        DocumentScanner(ai="auto").scan(shipment_invoice(ALT, **options))
    assert not calls
    result = DocumentScanner(ai="auto").scan(data)
    assert calls == [("Storage " + ALT).encode()]
    assert failed(result) == {"item_2_storage_charge": "42.00"}
    parsed = ScanResult.model_validate_json(result.model_dump_json())
    assert parsed.storage_proposal == StorageProposal(
        free_days="1", daily_rate="14.00", cap="42.00"
    )
    assert failed(review_document(parsed, [])) == failed(result)
    altered = parsed.model_copy(
        update={"storage_proposal": StorageProposal(free_days="1", daily_rate="14.00", cap="1.00")}
    )
    assert not failed(review_document(altered, []))
    assert not failed(
        review_document(parsed, [Edit(field="terms_storage", value="Storage discontinued")])
    )
    assert len(calls) == 1


@pytest.mark.parametrize(
    "response,status",
    [
        (b"B", "unverified"),
        (b"A extra", "unverified"),
        (b"X", "unverified"),
        (OSError(), "unavailable"),
        (subprocess.TimeoutExpired("qwen", 1), "timeout"),
    ],
)
def test_ai_failure_preserves_known_checks(response, status, monkeypatch):
    def synthetic(*args, **kwargs):
        if isinstance(response, Exception):
            raise response
        return SimpleNamespace(stdout=response)

    monkeypatch.setattr(interpret.subprocess, "run", synthetic)
    result = DocumentScanner(ai="auto").scan(shipment_invoice(ALT))
    assert result.warnings == ("local_ai_" + status,)
    assert result.coverage.unresolved_checks == 2 and result.coverage.checked_rows == 6
    assert not failed(result) and not result.storage_proposal
    assert any(c.id == "item_1_carriage_charge" and c.outcome == "pass" for c in result.checks)


def test_exception_invalidates_even_a_well_formed_proposal(monkeypatch):
    monkeypatch.setattr(interpret.subprocess, "run", lambda *a, **kw: SimpleNamespace(stdout=b"A"))
    result = DocumentScanner(ai="auto").scan(shipment_invoice(ALT + " Except for fragile goods."))
    assert not result.storage_proposal and not failed(result)
    assert result.coverage.unresolved_checks == 2


def test_reordered_local_proposal_must_bind_the_right_units(monkeypatch):
    clause = "14.00 daily after 1 free day, capped at 42.00 per AWB."
    monkeypatch.setattr(interpret.subprocess, "run", lambda *a, **kw: SimpleNamespace(stdout=b"C"))
    result = DocumentScanner(ai="auto").scan(shipment_invoice(clause))
    assert failed(result) == {"item_2_storage_charge": "42.00"}
    assert result.storage_proposal.daily_rate == "14.00"
