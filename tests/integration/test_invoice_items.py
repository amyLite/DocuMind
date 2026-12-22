"""Synthetic invoices exercise table geometry, source evidence and reconciliation."""

from decimal import Decimal
from io import BytesIO

import pdfplumber
import pytest
from PIL import Image
from reportlab.pdfgen.canvas import Canvas

from documind_extract import DocumentScanner, ScanResult
from documind_extract.ocr.base import Word


def invoice(*pages):
    stream = BytesIO()
    pdf = Canvas(stream, pagesize=(600, 800))
    for number, lines in enumerate(pages):
        if number == 0:
            pdf.drawString(30, 770, "Invoice ID: TEST-01")
        for y, cells in lines:
            for x, text in cells.items():
                pdf.drawString(x, y, text)
        pdf.showPage()
    pdf.save()
    return stream.getvalue()


def summary(*lines):
    return [(400 - 22 * i, {250: text}) for i, text in enumerate(lines)]


def checks(result):
    return {check.id: check.outcome for check in result.checks}


def test_wrapped_description_repeated_header_and_evidence():
    header = {30: "#", 80: "Fee Description", 330: "Term", 460: "Amount (AED)"}
    data = invoice(
        [
            (700, header),
            (670, {30: "1", 80: "Tuition fee", 330: "Spring", 460: "150.00"}),
            (656, {80: "evening course"}),
            (20, {30: "Page 1 of 2"}),
        ],
        [
            (700, header),
            (670, {30: "2", 80: "Book fee", 330: "Spring", 460: "30.00"}),
            *summary("Subtotal 180.00", "VAT (5%) 9.00", "Total Due 189.00"),
        ],
    )
    result = DocumentScanner().scan(data)
    first, second = result.line_items
    assert first["description"].raw == "Tuition fee"
    assert first["description"].value == "Tuition fee evening course"
    assert first["description"].additional_spans[0].raw == "evening course"
    assert second["term"].value == "Spring"
    assert second["amount"].page == 2
    assert second["amount"].value == Decimal("30.00")
    assert second["amount"].currency == "AED"
    assert result.fields["tax"].value == Decimal("9.00")
    assert result.fields["total"] is None
    assert checks(result) == {
        "items_sum": "pass",
        "invoice_sum": "unknown",
        "payment_balance": "unknown",
    }
    assert ScanResult.model_validate_json(result.model_dump_json()) == result
    with pdfplumber.open(BytesIO(data)) as pdf:
        for row in result.line_items:
            for field in row.values():
                for span in (field, *field.additional_spans):
                    assert span.source == "native"
                    left, top, right, bottom = span.bbox
                    box = (600 * left, 800 * top, 600 * right, 800 * bottom)
                    assert pdf.pages[span.page - 1].crop(box).extract_text() == span.raw


def test_item_and_invoice_adjustments_are_checked_separately():
    result = DocumentScanner().scan(
        invoice(
            [
                (
                    700,
                    {
                        30: "Description",
                        170: "Qty",
                        230: "Unit Price",
                        310: "Discount",
                        390: "Net Amount",
                        470: "VAT",
                        530: "Total",
                    },
                ),
                (
                    670,
                    {
                        30: "Paper",
                        170: "1.5",
                        230: "10.01",
                        310: "1.00",
                        390: "14.02",
                        470: "0.70",
                        530: "14.72",
                    },
                ),
                *summary(
                    "Subtotal 14.02",
                    "Discount -2.00",
                    "Shipping 1.00",
                    "VAT 0.70",
                    "Grand total USD 13.72",
                    "Paid 3.00",
                    "Due 10.72",
                ),
            ]
        )
    )
    (row,) = result.line_items
    assert row["quantity"].value == "1.5"
    assert row["unit_price"].value == Decimal("10.01")
    assert row["net_amount"].value == Decimal("14.02")
    assert row["tax"].value == Decimal("0.70")
    assert result.fields["fees"].value == Decimal("1")
    assert result.fields["discount"].value == Decimal("-2")
    assert checks(result) == {
        "item_1_amount": "pass",
        "item_1_gross": "pass",
        "items_sum": "pass",
        "invoice_sum": "pass",
        "payment_balance": "pass",
    }


@pytest.mark.parametrize(
    "label,discount,tax,total",
    [
        ("Net after discount", "Discount 10.00", "Tax 4.50", "94.50"),
        ("Subtotal incl. VAT", "Discount 10.00", "VAT 4.00", "80.00"),
        ("Subtotal", "Discount (included in net) 10.00", "VAT (included) 4.00", "90.00"),
    ],
)
def test_included_amounts_are_never_applied_twice(label, discount, tax, total):
    result = DocumentScanner().scan(
        invoice(
            summary(f"{label} 90.00", discount, tax, f"Total USD {total}", f"Grand total {total}")
        )
    )
    assert result.fields["total"].value == Decimal(total)
    assert not result.fields["total"].candidates
    assert result.fields["tax"].value is not None
    assert result.fields["discount"].value == Decimal("10")
    assert checks(result)["invoice_sum"] == "pass"


@pytest.mark.parametrize(
    "raw,reason",
    [
        ("1,234", "ambiguous_amount"),
        ("1.234,00", "ambiguous_amount"),
        ("10 00", "ambiguous_amount"),
        ("EUR 10.00", "currency_mismatch"),
        ("", "missing_amount"),
    ],
)
def test_missing_or_unclear_amount_never_becomes_zero(raw, reason):
    result = DocumentScanner().scan(
        invoice(
            [
                (700, {30: "Description", 460: "Amount"}),
                (670, {30: "Ink", 460: "10.00"}),
                (640, {30: "Paper", 460: raw}),
                *summary("Subtotal USD 10.00", "Tax 0.00", "Total USD 10.00"),
            ]
        )
    )
    _, second = result.line_items
    cell = second["amount"]
    if raw:
        assert cell.raw == raw
    else:
        assert cell is None
    assert result.status == "review"
    assert f"item_2_{reason}" in result.review_reasons
    assert checks(result)["items_sum"] == "unknown"


def test_missing_decimal_and_signed_returns_keep_their_printed_values():
    result = DocumentScanner().scan(
        invoice(
            [
                (700, {30: "Description", 460: "Amount"}),
                (670, {30: "Paper", 460: "2000"}),
                (640, {30: "Return", 460: "-1.00"}),
                (610, {30: "Return", 460: "(1.00)"}),
                *summary("Subtotal USD 18.00", "VAT 0", "Total USD 18.00"),
            ]
        )
    )
    assert [item["amount"].value for item in result.line_items] == [
        Decimal("2000"),
        Decimal("-1"),
        Decimal("-1"),
    ]
    assert "items_sum_mismatch" in result.review_reasons
    assert checks(result)["items_sum"] == "fail"


class TableEngine:
    name = "stub"
    version = "test"

    def recognize(self, image, *, single_line=False):
        width, height = image.size
        return [
            Word(text, (x * width, y * height, (x + 0.15) * width, (y + 0.03) * height), 0.99)
            for x, y, text in [
                (0.05, 0.16, "Description"),
                (0.76, 0.16, "Amount"),
                (0.05, 0.23, "Binding"),
                (0.76, 0.23, "4.00"),
                (0.05, 0.30, "Subtotal"),
                (0.76, 0.30, "USD 10.00"),
            ]
        ]


@pytest.mark.parametrize("rotation", [0, 90])
def test_table_continues_from_native_pdf_to_scanned_page(rotation):
    stream = BytesIO()
    pdf = Canvas(stream, pagesize=(600, 800))
    pdf.drawString(30, 770, "Invoice")
    pdf.drawString(30, 700, "Description")
    pdf.drawString(460, 700, "Amount")
    pdf.drawString(30, 670, "Paper")
    pdf.drawString(460, 670, "6.00")
    pdf.showPage()
    pdf.drawInlineImage(Image.new("RGB", (50, 50), "white"), 0, 0, 600, 800)
    pdf.save()
    result = DocumentScanner(ocr=TableEngine()).scan(stream.getvalue(), rotation=rotation)
    assert [p.method for p in result.pages] == ["native", "ocr"]
    first, second = result.line_items
    assert first["amount"].source == "native"
    assert second["amount"].source == "ocr" and second["amount"].page == 2
    box = (0.76, 0.23, 0.91, 0.26) if rotation == 0 else (0.23, 0.09, 0.26, 0.24)
    assert second["amount"].bbox == pytest.approx(box)
    assert checks(result)["items_sum"] == "pass"


@pytest.mark.parametrize(
    "discount,expected", [("10.00", "pass"), ("8.00", "fail"), ("", "unknown")]
)
def test_distinct_subtotal_discount_and_net(discount, expected):
    result = DocumentScanner().scan(
        invoice(
            summary(
                "Subtotal 100.00",
                f"Discount: {discount}",
                "Net after discount 90.00",
                "VAT 4.50",
                "Total USD 94.50",
            )
        )
    )
    assert result.fields["subtotal"].value == Decimal("100")
    assert result.fields["net_amount"].value == Decimal("90")
    assert checks(result) == {"net_sum": expected, "invoice_sum": "pass"}
    assert ("net_sum_mismatch" in result.review_reasons) == (expected == "fail")


def test_missing_discount_cell_and_continuation_without_repeated_heading():
    result = DocumentScanner().scan(
        invoice(
            [
                (
                    700,
                    {30: "Description", 180: "Qty", 260: "Price", 360: "Discount", 460: "Amount"},
                ),
                (670, {30: "Ink", 180: "1", 260: "6.00", 360: "1.00", 460: "5.00"}),
                (20, {30: "Page 1 of 2"}),
            ],
            [
                (740, {30: "Invoice continuation"}),
                (700, {30: "Paper", 180: "1", 260: "5.00", 460: "5.00"}),
                *summary("Subtotal USD 10.00", "VAT 0.00", "Total USD 10.00"),
            ],
        )
    )
    first, second = result.line_items
    assert first["discount"].value == Decimal("1")
    assert second["discount"] is None and second["description"].page == 2
    assert checks(result)["item_2_amount"] == "unknown"
    assert "item_2_missing_discount" in result.review_reasons
    assert checks(result)["items_sum"] == "pass"


def test_ambiguous_tax_basis_is_reviewed():
    result = DocumentScanner().scan(
        invoice(
            [
                (700, {30: "Description", 330: "VAT", 460: "Amount"}),
                (670, {30: "Ink", 330: "1.00", 460: "10.00"}),
                *summary("Subtotal USD 10.00", "VAT 1.00", "Total USD 11.00"),
            ]
        )
    )
    (row,) = result.line_items
    assert row["tax"].value == Decimal("1.00")
    assert "item_1_unclear_tax_basis" in result.review_reasons
    assert checks(result)["items_sum"] == "unknown"


def test_mixed_page_disagreement_keeps_both_amounts():
    stream = BytesIO()
    pdf = Canvas(stream, pagesize=(600, 800))
    pdf.drawInlineImage(Image.new("RGB", (50, 50), "white"), 0, 0, 600, 800)
    pdf.drawString(30, 760, "Invoice")
    pdf.drawString(30, 656, "Description")
    pdf.drawString(456, 656, "Amount")
    pdf.drawString(30, 600, "Binding")
    pdf.drawString(456, 600, "9.00")
    pdf.save()
    result = DocumentScanner(ocr=TableEngine()).scan(stream.getvalue(), rotation=0)
    (row,) = result.line_items
    assert result.pages[0].method == "mixed"
    assert row["amount"].value is None and row["amount"].raw == "9.00"
    assert row["amount"].candidates[0].source == "ocr"
    assert row["amount"].candidates[0].raw == "4.00"
    assert "item_1_ambiguous_amount" in result.review_reasons
    assert checks(result)["items_sum"] == "unknown"


@pytest.mark.parametrize(
    "label", ["Total Fee", "Total Fees", "Total Fee Amount", "Grand Total Fees"]
)
def test_fee_total_is_separate_from_payments_and_balance(label):
    data = invoice(
        [
            (700, {40: "Fee Description", 450: "Amount (AED)"}),
            (670, {40: "Tuition Fee", 450: "900.00"}),
            (640, {40: "Book Fee", 450: "75.00"}),
            (610, {300: label, 450: "975.00"}),
            (580, {300: "Total Fees Paid:", 450: "100.00"}),
            (550, {300: "Total Fees Due:", 450: "875.00"}),
        ]
    )
    result = DocumentScanner().scan(data)
    assert len(result.line_items) == 2
    assert result.fields["total"].value == Decimal("975")
    assert result.fields["total"].currency == "AED"
    assert result.fields["amount_paid"].value == Decimal("100")
    assert result.fields["balance_due"].value == Decimal("875")
    assert checks(result)["payment_balance"] == "pass"
    assert "missing_total" not in result.review_reasons


@pytest.mark.parametrize("label", ["Total Due", "Total Fee Due", "Fees Due", "Amount Due"])
def test_due_only_difference_is_flagged_without_guessing_payment(label):
    from documind_extract import Edit, review_invoice

    data = invoice(
        [
            (700, {40: "Fee Description", 450: "Amount (AED)"}),
            (670, {40: "Tuition Fee", 450: "1,500.00"}),
            (640, {40: "Books", 450: "50.00"}),
            *summary("Subtotal: AED 1,550.00", "VAT (0%): AED 0.00", f"{label} 1,450.00"),
        ]
    )
    result = DocumentScanner().scan(data)
    assert [row["amount"].value for row in result.line_items] == [Decimal("1500"), Decimal("50")]
    assert result.fields["total"] is None and result.fields["amount_paid"] is None
    assert result.fields["balance_due"].value == Decimal("1450")
    assert checks(result)["items_sum"] == "pass"
    assert checks(result)["payment_balance"] == "unknown"
    (failed,) = [c for c in result.checks if c.outcome == "fail"]
    assert failed.id == "calculated_balance"
    assert failed.calculation.expected == "1550.00"
    assert failed.calculation.difference == "100.00"
    assert "before any unlisted payment or credit" in failed.calculation.basis
    assert "unexplained_balance_difference" in result.review_reasons
    fixed = review_invoice(result, [Edit(field="balance_due", value=failed.calculation.expected)])
    assert "unexplained_balance_difference" not in fixed.review_reasons
    assert "fail" not in checks(fixed).values()
    assert failed in review_invoice(result, []).checks
    assert result.fields["balance_due"].value == Decimal("1450")


def test_due_suggestion_includes_adjustments_and_is_withheld_for_conflicting_payments():
    lines = ["Subtotal AED 100.00", "Discount 10.00", "Tax 5.00", "Total Due AED 110.00"]
    result = DocumentScanner().scan(invoice(summary(*lines)))
    (failed,) = [c for c in result.checks if c.outcome == "fail"]
    assert failed.id == "calculated_balance"
    assert failed.calculation.expected == "95.00"
    assert failed.calculation.difference == "-15.00"

    conflict = DocumentScanner().scan(invoice(summary(*lines, "Paid 10.00", "Paid 20.00")))
    assert conflict.fields["amount_paid"].value is None
    assert "calculated_balance" not in checks(conflict)


@pytest.mark.parametrize("adjustment", ["Discount 10", "Paid 10"])
def test_discount_or_payment_can_explain_lower_due(adjustment):
    result = DocumentScanner().scan(
        invoice(summary("Subtotal AED 100", adjustment, "Tax 5", "Total Due AED 95"))
    )
    assert result.fields["total"] is None
    assert "unexplained_balance_difference" not in result.review_reasons
    if adjustment.startswith("Paid"):
        assert checks(result)["calculated_balance"] == "pass"


def test_part_columns_page_breaks_and_page_subtotal_corrections():
    from documind_extract import Edit, review_invoice

    table = {
        25: "Line",
        75: "Part No.",
        165: "Description",
        310: "Qty",
        365: "UOM",
        420: "Unit price",
        520: "Amount",
    }
    data = invoice(
        [
            (700, table),
            (
                670,
                {
                    25: "01",
                    75: "G-124",
                    165: "Pots",
                    310: "5",
                    365: "EA",
                    420: "2.00",
                    520: "10.00",
                },
            ),
            (620, {25: "Page 1 subtotal", 520: "10.00"}),
            (585, {25: "Order details", 350: "Cumulative subtotal / USD"}),
            (550, {25: "Buyer reference B-10", 520: "10.00"}),
            (35, {150: "Continued on page 2"}),
        ],
        [
            (770, {25: "Invoice date", 480: "Currency"}),
            (750, {25: "2026-01-23", 480: "USD"}),
            (700, table),
            (
                670,
                {
                    25: "02",
                    75: "G-124",
                    165: "Pots",
                    310: "5",
                    365: "EA",
                    420: "2.00",
                    520: "12.00",
                },
            ),
            (620, {25: "Page 2 subtotal", 520: "10.00"}),
            (590, {25: "Remittance details", 330: "Subtotal, pages 1-2", 520: "20.00"}),
            (565, {25: "Payment method Transfer", 330: "VAT (5%)", 520: "1.00"}),
            (540, {25: "Prepared by Test", 330: "Invoice total", 520: "22.00"}),
            (515, {330: "Balance due (USD)", 520: "22.00"}),
        ],
    )
    scan = DocumentScanner().scan(data)
    first, second = scan.line_items
    assert first["line_number"].value == "01" and second["line_number"].value == "02"
    assert first["part_number"].value == second["part_number"].value == "G-124"
    assert first["part_number"].bbox[0] > first["line_number"].bbox[2]
    assert second["part_number"].page == 2
    assert scan.fields["page_2_subtotal"].value == Decimal("10")
    assert scan.fields["page_2_subtotal"].page == 2
    assert scan.fields["subtotal"].value == Decimal("20")
    assert scan.fields["total"].value == Decimal("22")
    assert scan.fields["tax_rate"].value == "5%"
    assert checks(scan)["page_1_subtotal"] == "pass"
    assert {c.id: c.calculation.expected for c in scan.checks if c.calculation} == {
        "item_2_amount": "10.00",
        "page_2_subtotal": "12.00",
        "items_sum": "22.00",
        "invoice_sum": "21.00",
    }
    assert {c.id for c in scan.checks if c.outcome == "fail"} == {
        "item_2_amount",
        "page_2_subtotal",
        "items_sum",
        "invoice_sum",
    }
    fixed = review_invoice(scan, [Edit(field="amount", row=1, value="10.00")])
    assert checks(fixed)["page_2_subtotal"] == "pass"
    assert checks(fixed)["items_sum"] == "pass"
    assert checks(fixed)["invoice_sum"] == "fail"
    assert scan.line_items[1]["amount"].value == Decimal("12")
    assert (
        checks(review_invoice(scan, [Edit(field="page_2_subtotal", value="12.00")]))[
            "page_2_subtotal"
        ]
        == "pass"
    )
    with pytest.raises(ValueError):
        review_invoice(scan, [Edit(field="page_2_subtotal", value="unknown")])


@pytest.mark.parametrize("gross", [True, False])
def test_payment_suggestion_solves_for_the_remaining_balance(gross):
    lines = ["Subtotal USD 100.00", "VAT 5.00", "Paid 20.00", "Total due 80.00"]
    if gross:
        lines.append("Invoice total 105.00")
    result = DocumentScanner().scan(invoice(summary(*lines)))
    (failed,) = [check for check in result.checks if check.outcome == "fail"]
    assert failed.id == ("payment_balance" if gross else "calculated_balance")
    assert failed.calculation.expected == "85.00"
    assert failed.calculation.difference == "5.00"
