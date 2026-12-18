"""Previously unseen school and parts layouts, including ambiguous summaries."""

from decimal import Decimal
from io import BytesIO

import pytest
from reportlab.pdfgen.canvas import Canvas

from documind_extract import DocumentScanner


def document(*pages):
    output = BytesIO()
    pdf = Canvas(output, pagesize=(600, 800), invariant=True)
    for i, lines in enumerate(pages):
        if not i:
            pdf.drawString(30, 780, "Invoice ID: UX-9")
            pdf.drawString(30, 760, "Currency: AED")
        for y, cells in lines:
            for x, text in cells.items():
                pdf.drawString(x, y, text)
        pdf.showPage()
    pdf.save()
    return output.getvalue()


@pytest.mark.parametrize("total", ["12000.00", "13000.00", None])
def test_school_reordered_columns_and_carry(total):
    summary = [
        "Subtotal 12000.00",
        "Tax 0.00",
        "Discount 0.00",
        *([f"Total fees {total}"] if total else []),
        "Payment received 5000.00",
        "Balance due 7000.00",
    ]
    source = document(
        [
            (705, {30: "School: Ridge Academy"}),
            (680, {30: "Grade: 5"}),
            (640, {30: "Charges (AED)", 260: "Charge description"}),
            (600, {30: "10000.00", 260: "Tuition"}),
            (585, {260: "fee"}),
            (545, {30: "Balance carried forward", 460: "10000.00"}),
        ],
        [
            (760, {30: "Balance brought forward", 460: "10000.00"}),
            (720, {30: "2000.00", 260: "Book fee"}),
            *((600 - 22 * i, {30: label}) for i, label in enumerate(summary)),
        ],
    )
    result = DocumentScanner().scan(source)
    assert [(r["description"].value, r["amount"].value) for r in result.line_items] == [
        ("Tuition fee", 10000),
        ("Book fee", 2000),
    ]
    assert result.line_items[1]["amount"].page == 2
    assert result.fields["grade"].value == "5"
    assert result.fields["amount_paid"].value == 5000
    assert result.fields["balance_due"].value == 7000
    if not total:
        assert result.fields["total"] is None
    else:
        assert result.fields["total"].value == Decimal(total)
        failed = {c.id: c.calculation.expected for c in result.checks if c.calculation}
        assert failed == (
            {"invoice_sum": "12000.00", "payment_balance": "8000.00"} if total == "13000.00" else {}
        )


def test_stacked_parts_require_explicit_unit_formula_and_own_amount():
    source = document(
        [
            (710, {30: "Invoice total AED 1800.00"}),
            (640, {30: "ENGINE FILTER"}),
            (620, {30: "AED 500.00 per unit × 2"}),
            (600, {445: "AED 1000.00"}),
            (540, {30: "OIL PUMP"}),
            (520, {30: "AED 800.00 per unit × 1"}),
            (500, {445: "AED 800.00"}),
            (450, {30: "REFERENCE"}),
            (430, {30: "AED 99.00 per unit × 1"}),
            (410, {30: "Amount paid 99.00"}),
        ]
    )
    rows = DocumentScanner().scan(source).line_items
    assert len(rows) == 2
    assert rows[0]["description"].raw == "ENGINE FILTER"
    assert rows[0]["unit_price"].value == 500 and rows[0]["quantity"].raw == "2"
    assert rows[0]["amount"].value == 1000 and rows[1]["amount"].value == 800


def test_split_row_preserves_source_pages_and_repeated_charges():
    source = document(
        [
            (630, {30: "Description", 450: "Amount"}),
            (595, {30: "Freight", 450: "10.00"}),
            (550, {30: "Documentation"}),
            (515, {30: "Continued on page 2"}),
        ],
        [
            (755, {30: "Description", 450: "Amount"}),
            (725, {450: "25.00"}),
            (695, {30: "Freight", 450: "10.00"}),
        ],
    )
    rows = DocumentScanner().scan(source).line_items
    assert len(rows) == 3
    assert rows[1]["description"].page == 1 and rows[1]["amount"].page == 2
    assert [r["amount"].value for r in rows] == [10, 25, 10]


@pytest.mark.parametrize(
    "label",
    [
        "Invoice Gross Total",
        "TOTAL INCLUDING VAT",
        "TotaI incI. VAT",
        "Gross invoice amount",
        "Total after tax",
        "Total-Invoice Value",
        "Invoice totai",
    ],
)
def test_summary_aliases_and_spelling(label):
    data = document(
        [
            (710, {30: "Subtotal 10.00"}),
            (685, {30: "VAT 1.00"}),
            (660, {30: label, 440: "11.00"}),
            (640, {30: "Total paid 4.00"}),
            (620, {30: "Outstanding balance 7.00"}),
        ]
    )
    f = DocumentScanner().scan(data).fields
    assert f["total"].value == 11 and f["total"].raw == "11.00"
    assert f["amount_paid"].value == 4 and f["balance_due"].value == 7


@pytest.mark.parametrize(
    "label",
    [
        "Previous invoice total",
        "Net payable",
        "Subtotal",
        "Total paid",
        "Total amount due",
        "Total excluding VAT",
        "Invoice total payable",
        "Invoice total 2026",
        "Balance brought forward",
        "Credit total",
    ],
)
def test_never_infer_gross_from_ambiguous_or_excluded_label(label):
    data = document([(740, {30: "Tax 0.00"}), (700, {30: label, 430: "15.00"})])
    observed = DocumentScanner().scan(data).fields["total"]
    assert observed is None or observed.value is None


def test_label_mistake_does_not_change_value_or_id():
    data = document(
        [
            (700, {30: "Learner name: Alex"}),
            (680, {30: "Grade level: 5"}),
            (640, {30: "Tax 0.00"}),
            (610, {30: "Invoice totai 1O.00"}),
        ]
    )
    f = DocumentScanner().scan(data).fields
    assert f["invoice_id"].value == "UX-9" and f["student_name"].value == "Alex"
    assert f["grade"].value == "5" and f["total"] is None


def test_close_label_needs_context_and_conflicting_observations_survive():
    unclear = (650, {30: "Invoice totai", 460: "40.00"})
    assert DocumentScanner().scan(document([unclear])).fields["total"] is None
    context = (675, {30: "Tax 0.00"})
    result = DocumentScanner().scan(document([context, unclear]))
    assert result.fields["total"].value == 40
    assert "approximate_total_label" in result.warnings
    result = DocumentScanner().scan(
        document([context, unclear, (610, {30: "Invoice total 42.00"})])
    )
    total = result.fields["total"]
    assert total.raw == "42.00" and total.value is None and total.confidence is None
    assert [s.raw for s in total.candidates] == ["40.00"]
    assert "conflicting_total" in result.review_reasons


def test_summary_after_table_with_unknown_charge():
    result = DocumentScanner().scan(
        document(
            [
                (700, {30: "Description", 430: "Amount"}),
                (670, {30: "Learning resources", 430: "30.00"}),
                (640, {30: "Total before tax", 430: "30.00"}),
                (610, {30: "Tax", 430: "0.00"}),
                (580, {30: "Invoice gross total", 430: "30.00"}),
            ]
        )
    )
    assert len(result.line_items) == 1
    assert result.line_items[0]["description"].value == "Learning resources"
    assert result.fields["subtotal"].value == result.fields["total"].value == 30
