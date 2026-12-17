import json
from datetime import date
from decimal import Decimal
from io import BytesIO
from pathlib import Path

import pdfplumber
import pytest
from pdfplumber.page import Page as PDFPage
from PIL import Image
from reportlab.pdfgen.canvas import Canvas

from documind_extract import (
    DocumentLimitError,
    DocumentScanner,
    EngineUnavailableError,
    InvalidDocumentError,
    ScanResult,
)

FIXTURES = Path(__file__).parents[1] / "fixtures" / "synthetic"


def pdf_bytes(*lines: str, password: str | None = None) -> bytes:
    stream = BytesIO()
    pdf = Canvas(stream, encrypt=password)
    for i, line in enumerate(lines):
        pdf.drawString(40, 760 - 24 * i, line)
    pdf.save()
    return stream.getvalue()


@pytest.mark.parametrize("name", ["clean", "paid", "conflict"])
def test_synthetic_invoices(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    def no_render(*args: object, **kwargs: object) -> None:
        pytest.fail("Native extraction must not render the PDF")

    monkeypatch.setattr(PDFPage, "to_image", no_render)
    path = FIXTURES / f"{name}.pdf"
    expected = json.loads(path.with_suffix(".json").read_text())
    result = DocumentScanner().scan(path)
    assert result.document_type == "invoice"
    assert result.status == "review"
    assert list(result.review_reasons) == expected["review_reasons"]
    assert {c.id: c.outcome for c in result.checks} == expected["checks"]
    assert [p.method for p in result.pages] == ["native"] * expected["pages"]
    assert set(result.engine_versions) == {"pdfplumber"}
    assert ScanResult.model_validate_json(result.model_dump_json()) == result
    assert {k for k, v in result.fields.items() if v is not None} == expected["fields"].keys()

    with pdfplumber.open(path) as doc:
        for key, (raw, value, number, baseline) in expected["fields"].items():
            field = result.fields[key]
            assert field is not None
            assert field.raw == raw
            assert field.model_dump(mode="json")["value"] == value
            assert field.page == number and field.source == "native"
            assert field.confidence is None
            if key in ("total", "subtotal", "tax", "amount_paid", "balance_due"):
                assert field.currency == expected["fields"]["currency"][1]
                assert isinstance(field.value, Decimal)
            # Verify both the annotated position and the text within the actual highlight.
            page = doc.pages[number - 1]
            left, top, right, bottom = field.bbox
            assert top < 1 - baseline / page.height < bottom
            if key == "tax_rate":
                assert 0 < left < right < 0.5  # The rate is embedded in the VAT label.
            else:
                assert 0.5 < left < right < 1
            # Avoid including a touching glyph (e.g. a closing parenthesis)
            # when normalized coordinates round-trip to PDF points.
            crop = page.crop(
                (
                    left * page.width + 0.001,
                    top * page.height,
                    right * page.width - 0.001,
                    bottom * page.height,
                )
            )
            assert crop.extract_text() == raw

    from_bytes = DocumentScanner().scan(path.read_bytes(), document_type="invoice")
    assert from_bytes.fields == result.fields


def test_missing_fields_and_ambiguous_date() -> None:
    data = pdf_bytes("INVOICE", "Issue date: 02/03/2026", "PO number: 991", "Total due: USD 20")
    result = DocumentScanner().scan(data)
    assert (
        result.fields["supplier"] is result.fields["invoice_id"] is result.fields["total"] is None
    )
    assert result.fields["balance_due"].value == Decimal("20")
    assert result.fields["issue_date"].value is None
    assert result.fields["issue_date"].raw == "02/03/2026"
    assert result.checks[0].outcome == "unknown"
    assert {
        "missing_supplier",
        "missing_invoice_id",
        "ambiguous_issue_date",
        "missing_total",
    } <= set(result.review_reasons)
    for locale, expected in [("en-US", date(2026, 2, 3)), ("en-GB", date(2026, 3, 2))]:
        assert DocumentScanner().scan(data, locale=locale).fields["issue_date"].value == expected


def test_distinct_gross_candidates_are_unresolved() -> None:
    data = pdf_bytes("Invoice ID: 0007", "Total: USD 20.00", "Grand total: USD 30.00")
    result = DocumentScanner().scan(data)
    assert result.fields["invoice_id"].value == "0007"
    total = result.fields["total"]
    assert total.value is None and total.raw == "USD 20.00"
    assert total.candidates[0].raw == "USD 30.00"
    assert "conflicting_total" in result.review_reasons


def test_missing_tax_and_inconsistent_payment() -> None:
    result = DocumentScanner().scan(
        pdf_bytes("Invoice", "Subtotal 10.00", "Total USD 10.00", "Paid 3.00", "Amount due 8.00")
    )
    assert [c.outcome for c in result.checks] == ["unknown", "fail"]
    assert "payment_balance_mismatch" in result.review_reasons


def test_never_reconcile_mixed_currencies() -> None:
    data = pdf_bytes("Invoice", "Subtotal USD 50.00", "Tax AED 2.50", "Total USD 52.50")
    result = DocumentScanner().scan(data)
    assert result.fields["currency"].value is None
    assert "conflicting_currency" in result.review_reasons
    assert result.checks[0].outcome == "unknown"


def test_image_only_page_needs_ocr() -> None:
    stream = BytesIO()
    pdf = Canvas(stream)
    pdf.drawString(50, 700, "Invoice")
    pdf.showPage()
    pdf.drawInlineImage(Image.new("RGB", (30, 30), "white"), 50, 50)
    pdf.save()
    with pytest.raises(EngineUnavailableError, match="Page 2"):
        DocumentScanner().scan(stream.getvalue())


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"\x89PNG",
        b"%PDF-1.4\ninvalid",
        pdf_bytes("Invoice", password="sample"),
        pdf_bytes("Bank Statement", "Opening balance: 500.00"),
    ],
)
def test_invalid_input(data: bytes) -> None:
    with pytest.raises(InvalidDocumentError):
        DocumentScanner().scan(data, document_type="invoice")


def test_input_limits() -> None:
    path = FIXTURES / "paid.pdf"
    with pytest.raises(DocumentLimitError):
        DocumentScanner(max_pages=1).scan(path)
    for source in (path, path.read_bytes()):
        with pytest.raises(DocumentLimitError):
            DocumentScanner(max_bytes=64).scan(source)
    with pytest.raises(InvalidDocumentError):
        DocumentScanner().scan(path, document_type="bank_statement")


def test_compact_id_and_total_amount_labels() -> None:
    result = DocumentScanner().scan(
        pdf_bytes("Invoice #INV-102", "Total Amount: 10.00 USD", "Total amount due: 5.00 USD")
    )
    assert result.fields["invoice_id"].value == "INV-102"
    assert result.fields["total"].value == Decimal("10.00")
    assert result.fields["balance_due"].value == Decimal("5.00")


def test_type_hint_cannot_override_statement_heading() -> None:
    with pytest.raises(InvalidDocumentError):
        DocumentScanner().scan(
            pdf_bytes("Account Statement", "Invoice number: A-100"), document_type="invoice"
        )


def test_right_column_invoice_labels() -> None:
    stream = BytesIO()
    pdf = Canvas(stream)
    for y, left, right in [
        (700, "Customer: Example", "Invoice No: INV-478"),
        (680, "Order: PO-123", "Invoice Date: 2026-02-12"),
        (660, "Reference: R-52", "Due Date: 2026-03-12"),
        (640, "Account: Sample", "Currency: USD"),
    ]:
        pdf.drawString(40, y, left)
        pdf.drawString(320, y, right)
    pdf.drawString(320, 560, "Total Due: 80.00")
    pdf.save()
    result = DocumentScanner().scan(stream.getvalue())
    assert result.fields["invoice_id"].value == "INV-478"
    assert result.fields["issue_date"].value == date(2026, 2, 12)
    assert result.fields["currency"].value == "USD"
    for key in ("invoice_id", "issue_date", "currency"):
        assert result.fields[key].bbox[0] > 0.5
    assert result.fields["total"] is None
    assert result.fields["balance_due"].value == Decimal("80.00")
