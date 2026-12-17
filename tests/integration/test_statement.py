"""Statement annotations are independent of the PDF generator and invoice benchmarks."""

import json
from datetime import date
from decimal import Decimal
from io import BytesIO
from pathlib import Path

import pytest
from reportlab.pdfgen.canvas import Canvas

from documind_extract import (
    DocumentScanner,
    Edit,
    InvalidDocumentError,
    ScanResult,
    review_document,
    review_invoice,
)

SAMPLES = Path(__file__).parents[1] / "fixtures/synthetic"
EXPECTED = json.loads((SAMPLES / "statements.json").read_text())
COLUMNS = ("posting_date", "value_date", "description", "reference", "amount", "balance")


@pytest.mark.parametrize("name", ["statement", "statement_reverse", "statement_gap"])
@pytest.mark.parametrize("mode", ["auto", "bank_statement"])
def test_statement_fixtures(name, mode):
    result = DocumentScanner().scan(SAMPLES / (name + ".pdf"), document_type=mode)
    assert result.document_type == "bank_statement"
    assert result.status == "review" and not result.line_items
    assert all(page.method == "native" for page in result.pages)
    assert "123456789012" not in result.model_dump_json()
    assert ScanResult.model_validate_json(result.model_dump_json()) == result
    assert {k: str(v.value) for k, v in result.fields.items()} == EXPECTED["fields"]
    for row, expected in zip(result.transactions, EXPECTED[name], strict=True):
        assert [str(row[k].value) for k in COLUMNS] == expected[:-1]
        assert isinstance(row["posting_date"].value, date)
        assert isinstance(row["amount"].value, Decimal)
        assert row["balance"].currency == row["amount"].currency == "AED"
        for field in row.values():
            assert field.page == expected[-1] and field.source == "native"
            x, y, right, bottom = field.bbox
            assert 0 <= x < right <= 1 and 0 <= y < bottom <= 1
    outcomes = {c.id: c.outcome for c in result.checks}
    assert len(outcomes) == len(result.transactions) + 1
    if name == "statement_gap":
        assert outcomes == {
            "transaction_1_balance": "pass",
            "transaction_2_balance": "fail",
            "closing_balance": "fail",
        }
        assert "closing_balance_mismatch" in result.review_reasons
    else:
        assert set(outcomes.values()) == {"pass"}
        assert result.review_reasons == ("uncalibrated_policy",)
    if name == "statement":
        assert result.transactions[2]["description"].additional_spans[0].raw == "Online store"
    if name == "statement_reverse":
        assert [r["amount"].raw for r in result.transactions] == [
            "25.00 CR",
            "(25.50)",
            "100.00 DR",
        ]


def ledger(*entries, metadata=(), signed=False, title="Account Statement"):
    stream = BytesIO()
    pdf = Canvas(stream, pagesize=(600, 800))
    pdf.setFont("Helvetica", 10)
    for i, line in enumerate(
        (
            title,
            "Example Bank",
            "Account No: 1234 5678",
            "Period: 2026-01-01 - 2026-01-31",
            "Opening Balance: USD 100.00",
            "Closing Balance: USD 90.00",
            *metadata,
        )
    ):
        pdf.drawString(30, 760 - 18 * i, line)
    heading = (
        "Date",
        "Narrative",
        "Amount" if signed else "Debit",
        "" if signed else "Credit",
        "Running Balance",
    )
    for i, row in enumerate((heading, *entries)):
        for x, text in zip((30, 130, 300, 385, 475), row, strict=True):
            pdf.drawString(x, 500 - i * 20, text)
    pdf.save()
    return stream.getvalue()


def test_ambiguous_date_and_missing_page_remain_in_review():
    data = ledger(("01/02/2026", "Purchase", "10.00", "", "90.00"), metadata=("Page 1 of 2",))
    result = DocumentScanner().scan(data)
    assert result.transactions[0]["posting_date"].value is None
    assert "missing_or_misordered_pages" in result.review_reasons
    corrected = review_document(result, [Edit(field="posting_date", row=0, value="2026-01-02")])
    assert corrected.review_reasons == ("uncalibrated_policy", "missing_or_misordered_pages")
    assert DocumentScanner().scan(data, locale="en-US").transactions[0][
        "posting_date"
    ].value == date(2026, 1, 2)


@pytest.mark.parametrize(
    "debit,credit", [("10.00 CR", ""), ("", "-10.00"), ("10.00", "5.00"), ("- 10.00", "")]
)
def test_ambiguous_signs_are_never_repaired_from_balances(debit, credit):
    result = DocumentScanner().scan(ledger(("2026-01-04", "Shop", debit, credit, "90.00")))
    assert result.transactions[0]["amount"].value is None
    assert "transaction_1_ambiguous_amount" in result.review_reasons
    assert all(c.outcome == "unknown" for c in result.checks)
    if debit == "- 10.00":
        assert "detached_sign" in result.review_reasons


def test_independent_balance_checks_and_stateless_corrections():
    result = DocumentScanner().scan(ledger(("2026-01-04", "Shop", "-10.00", "", ""), signed=True))
    assert [c.outcome for c in result.checks] == ["unknown", "pass"]
    fixed = review_document(result, [Edit(field="balance", row=0, value="90.00")])
    assert all(c.outcome == "pass" for c in fixed.checks)
    assert fixed.transactions[0]["balance"] == "90.00"
    assert fixed.corrections[0].before is None and result.transactions[0]["balance"] is None
    for edit in (
        Edit(field="amount", row=0, value="EUR 10.00"),
        Edit(field="account_reference", value="12345"),
        Edit(field="posting_date", row=0, value="tomorrow"),
    ):
        with pytest.raises(ValueError):
            review_document(result, [edit])
    with pytest.raises(ValueError):
        review_invoice(result, [])


def test_order_ambiguity_and_incomplete_row():
    result = DocumentScanner().scan(
        ledger(
            ("2026-01-04", "Shop", "5.00", "", ""),
            ("2026-01-04", "Shop", "5.00", "", ""),
            ("2026-01-04", "Lost", "", "", "90.00"),
        )
    )
    assert "ambiguous_transaction_order" in result.review_reasons
    assert "incomplete_transaction" in result.review_reasons
    assert len(result.transactions) == 2


def test_reject_unsupported_accounts_and_contradictory_document_hints():
    with pytest.raises(InvalidDocumentError):
        DocumentScanner().scan(SAMPLES / "statement.pdf", document_type="invoice")
    for document in (
        ledger(title="Loan Statement"),
        ledger(title="Credit Card Statement"),
        ledger(metadata=("Account: 99995678",)),
    ):
        with pytest.raises(InvalidDocumentError):
            DocumentScanner().scan(document)


def test_offsetting_omissions_and_repeated_account_number():
    result = DocumentScanner().scan(
        ledger(
            ("2026-01-03", "Transfer 12345678", "10.00", "", "90.00"),
            metadata=("Total transactions: 3",),
        )
    )
    assert [c.outcome for c in result.checks] == ["pass", "pass", "fail"]
    assert "transaction_count_mismatch" in result.review_reasons
    assert "12345678" not in result.model_dump_json()
    assert result.transactions[0]["description"].value == "Transfer ****5678"


def test_reverse_dates_with_same_day_in_original_order():
    result = DocumentScanner().scan(
        ledger(
            ("2026-01-05", "Refund", "", "+5.00", "90.00"),
            ("2026-01-04", "Purchase", "12.00", "", "88.00"),
            ("2026-01-04", "Shop", "3.00", "", "85.00"),
        )
    )
    assert result.review_reasons == ("uncalibrated_policy",)
    assert all(c.outcome == "pass" for c in result.checks)
    assert result.transactions[0]["description"].value == "Refund"


def test_balances_are_checked_in_the_document_currency_only():
    result = DocumentScanner().scan(ledger(("2026-01-01", "Purchase", "EUR 10.00", "", "90.00")))
    assert "mixed_or_unresolved_currency" in result.review_reasons
    assert all(c.outcome == "unknown" for c in result.checks)


def test_unlabeled_statement_recognized_from_ledger_and_balances():
    result = DocumentScanner().scan(
        ledger(("2026-01-02", "Books", "10.00", "", "90.00"), title="Current account")
    )
    assert result.document_type == "bank_statement"
    assert result.review_reasons == ("uncalibrated_policy",)
