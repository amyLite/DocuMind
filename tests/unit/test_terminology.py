"""Exercise combinations outside the example phrases and require safe abstentions."""

import pytest

from documind_extract.extract.semantics import predict


@pytest.mark.parametrize(
    "phrase,role",
    [
        ("Batch identifier", "lot"),
        ("Lot number", "lot"),
        ("Service cycle", "period"),
        ("Invoice period", "period"),
        ("Commercial terms", "pricing"),
        ("Agreed pricing", "pricing"),
        ("Advance applied", "payment"),
        ("Billed count", "quantity"),
        ("Price per item", "unit_price"),
        ("Extended value", "amount"),
        ("Service performed", "description"),
    ],
)
def test_composed_roles(phrase, role):
    assert predict(phrase).role == role


@pytest.mark.parametrize(
    "phrase",
    [
        "Draft pricing",
        "Payment terms",
        "Previous period",
        "Payment period",
        "Billing service",
        "Commercial invoice",
        "Proposed contract rates",
        "Advance due",
        "Tax amount",
        "Amount + tax",
        "Not agreed pricing",
        "Deposit requested",
        "Amount amount",
        "x " * 1024,
    ],
)
def test_unsafe_or_mixed_roles(phrase):
    assert predict(phrase) is None


def test_register_keeps_source_labels_and_fails_closed_on_collisions():
    from benchmarks.billing_samples import invoice
    from documind_extract import DocumentScanner, review_document

    wording = (("Period", "Service cycle"), ("Lot", "Batch identifier"))
    scanner = DocumentScanner()
    doc = scanner.scan(invoice(wording=wording))
    assert len(doc.links) == 11
    assert doc.tables[0].headers[0].raw == "Batch identifier"
    assert doc.line_items[0]["term"].raw == "Jan"
    assert review_document(doc, []).checks == doc.checks
    for options in ({"collision": True}, {"replace": ("Zone", "Lot number")}):
        risky = scanner.scan(invoice(wording=wording, **options))
        assert not any(c.id == "corrected_payable" and c.calculation for c in risky.checks)
        assert risky.coverage.unresolved_checks


def test_multiple_unseen_column_combinations_retain_real_amounts():
    from benchmarks.billing_samples import invoice
    from documind_extract import DocumentScanner

    doc = DocumentScanner(ai="auto").scan(
        invoice(
            wording=(
                ("Service", "Service performed"),
                ("Qty", "Billed count"),
                ("Rate", "Price per item"),
                ("Amount", "Extended value"),
            )
        )
    )
    assert "local_ai" not in doc.timings_ms
    row = next(r for r in doc.line_items if r.get("line_number") and r["line_number"].raw == "W1")
    assert row["amount"].raw == "90.00"
    assert row["quantity"].raw == "2"
    assert row["unit_price"].raw == "45.00"
    assert row["description"].raw == "Storage"
