"""Synthetic cross-industry labels, document layout and conflicting evidence."""

from datetime import date
from decimal import Decimal
from io import BytesIO

import pytest
from PIL import Image
from reportlab.pdfgen.canvas import Canvas

from documind_extract import DocumentScanner, ScanResult
from documind_extract.ocr.base import Word


def document(*pages):
    stream = BytesIO()
    canvas = Canvas(stream, pagesize=(600, 800))
    for page in pages:
        for x, y, text in page:
            canvas.drawString(x, y, text)
        canvas.showPage()
    canvas.save()
    return stream.getvalue()


@pytest.mark.parametrize("label", ["Invoice No.", "Invoice ID", "Invoice #", "Inv No."])
@pytest.mark.parametrize("separate", [False, True])
def test_unpunctuated_header_in_independent_columns(label, separate):
    row = [(30, 750, "TAX INVOICE / RECEIPT")]
    if separate:
        row.extend([(270, 750, label), (380, 750, "FX-07/23")])
    else:
        row.append((270, 750, f"{label} FX-07/23"))
    row.append((485, 750, "Page 1"))
    result = DocumentScanner().scan(
        document(row + [(30, 700, "Client: Sample"), (300, 700, "Invoice date 2026-05-01")])
    )
    number = result.fields["invoice_id"]
    assert number.raw == number.value == "FX-07/23"
    assert number.page == 1 and number.source == "native"
    assert 0.50 < number.bbox[0] < number.bbox[2] < 0.80
    assert "missing_invoice_id" not in result.review_reasons
    assert result.fields["issue_date"].value == date(2026, 5, 1)


def test_header_ignores_prose_and_empty_labels_and_keeps_conflicting_ids():
    page = [
        (30, 750, "Invoice"),
        (270, 750, "Previous invoice no. OLD-19"),
        (30, 710, "Client: Example"),
        (270, 710, "Invoice No."),
        (415, 710, "Due date 2026-08-31"),
        (30, 670, "Quote invoice no. OLD-21 on remittance"),
        (30, 590, "Account"),
        (270, 590, "Invoice Number"),
        (415, 590, "03/04/2026"),
        (30, 100, "Reference"),
        (270, 100, "Invoice No. OLD-22"),
    ]
    assert DocumentScanner().scan(document(page)).fields["invoice_id"] is None
    result = DocumentScanner().scan(
        document(
            page + [(30, 630, "Seller: Sample"), (270, 630, "Invoice No. NX-11")],
            [(30, 750, "Invoice"), (270, 750, "Invoice No. NX-12")],
        )
    )
    field = result.fields["invoice_id"]
    assert field.value is None and field.raw == "NX-11"
    assert [(s.raw, s.page) for s in field.candidates] == [("NX-12", 2)]
    assert "conflicting_invoice_id" in result.review_reasons


def test_payment_summary_delimited_on_one_line_preserves_printed_roles():
    result = DocumentScanner().scan(
        document(
            [
                (30, 750, "Invoice"),
                (30, 710, "Invoice number: Z-17"),
                (30, 180, "Payment status: PAID IN FULL | Balance due: AED 0.00"),
                (30, 150, "Total paid AED 78.00 | Method: Cash"),
            ]
        )
    )
    fields = result.fields
    assert fields["payment_status"].raw == "PAID IN FULL"
    assert fields["balance_due"].raw == "AED 0.00"
    assert fields["balance_due"].value == Decimal("0.00")
    assert fields["balance_due"].bbox[0] > fields["payment_status"].bbox[2]
    assert fields["amount_paid"].value == Decimal("78.00")
    assert fields["currency"].value == "AED"
    assert fields["total"] is None


def test_school_invoice_with_conflicting_footer_and_parallel_columns():
    data = document(
        [
            (35, 755, "School Name:"),
            (400, 755, "FEE INVOICE"),
            (35, 738, "Orchard School"),
            (35, 720, "Tel: +1 555 0101 | Email: hello@example.org"),
            (35, 650, "Student Name:"),
            (170, 650, "Sample Student"),
            (320, 650, "Invoice No:"),
            (470, 650, "INV-05"),
            (35, 630, "Grade / Class:"),
            (170, 630, "Grade 4, Term 2"),
            (320, 630, "Invoice Date:"),
            (470, 630, "2026-05-01"),
            (35, 610, "Academic Year:"),
            (170, 610, "2026 - 2027"),
            (320, 610, "Due Date:"),
            (470, 610, "May 31, 2026"),
            (35, 590, "Student ID:"),
            (170, 590, "00017"),
            (320, 590, "Currency:"),
            (470, 590, "USD"),
            (35, 540, "Description"),
            (310, 540, "Term"),
            (470, 540, "Amount"),
            (35, 520, "Lab: materials"),
            (310, 520, "Annual"),
            (470, 520, "15.00"),
            (350, 450, "Subtotal: 15.00"),
            (350, 425, "VAT (0%): 0.00"),
            (350, 400, "Total Due: USD 15.00"),
            (35, 30, "OTHER ACADEMY - EAST | Official Statement"),
        ]
    )
    result = DocumentScanner().scan(data)
    fields = result.fields
    expected = {
        "school_name": "Orchard School",
        "school_phone": "+1 555 0101",
        "school_email": "hello@example.org",
        "student_id": "00017",
        "student_name": "Sample Student",
        "grade": "Grade 4",
        "term": "Term 2",
        "academic_year": "2026 - 2027",
        "invoice_id": "INV-05",
        "issue_date": date(2026, 5, 1),
        "due_date": date(2026, 5, 31),
        "tax_rate": "0%",
        "tax": Decimal("0"),
        "balance_due": Decimal("15"),
    }
    for key, value in expected.items():
        field = fields[key]
        assert field.value == value, key
        assert field.page == 1 and field.source == "native"
    assert fields["student_id"].bbox[2] < fields["currency"].bbox[0]
    assert fields["grade"].bbox[2] < fields["term"].bbox[0]
    assert fields["total"] is None and "lab" not in fields
    assert fields["supplier"].raw == fields["school_name"].raw
    assert fields["supplier"].value is None
    (footer,) = fields["supplier"].candidates
    assert footer.raw == "OTHER ACADEMY" and footer.bbox[1] > 0.9
    assert "conflicting_supplier" in result.review_reasons
    assert result.status == "review"
    assert result.line_items[0]["term"].value == "Annual"
    assert ScanResult.model_validate_json(result.model_dump_json()) == result


def test_unlabeled_clinic_header_and_arbitrary_fields():
    result = DocumentScanner().scan(
        document(
            [
                (40, 760, "Meadow Clinic"),
                (410, 760, "INVOICE"),
                (40, 700, "Invoice ID: MC-001"),
                (350, 700, "Due Date: 03/04/2026"),
                (40, 665, "Bill to: Orchard School"),
                (40, 635, "Patient Ref: 0002"),
                (320, 635, "Visit Type: Follow-up"),
                (40, 610, "Insurance Plan:"),
                (40, 590, "Sample Gold"),
                (40, 565, "Care Unit / Wing: North 2"),
                (40, 540, "Record URL: https://example.org/a"),
                (40, 520, "Total USD 45.00"),
                (40, 30, "MEADOW CLINIC"),
            ]
        )
    )
    fields = result.fields
    assert fields["supplier"].value == "Meadow Clinic"
    assert not fields["supplier"].candidates
    assert fields["invoice_id"].value == "MC-001"
    assert fields["customer"].value == "Orchard School"
    assert fields["patient_ref"].value == "0002"
    assert fields["visit_type"].value == "Follow-up"
    assert fields["care_unit_wing"].value == "North 2"
    assert fields["record_url"].value == "https://example.org/a"
    assert fields["insurance_plan"].raw == "Sample Gold"
    assert fields["due_date"].kind == "date" and fields["due_date"].value is None
    assert "ambiguous_due_date" in result.review_reasons


def test_utility_multiple_pages_conflicts_and_wrapped_addresses():
    address = [(40, 650, "Service Address:"), (210, 650, "Unit 12"), (210, 635, "North Street")]
    result = DocumentScanner().scan(
        document(
            [
                (40, 760, "Invoice"),
                (40, 710, "Provider Name: River Utilities"),
                (40, 680, "Meter Serial: 001-A"),
                *address,
                (40, 580, "Billing Cycle: May"),
                (40, 550, "Total: USD 9.00"),
            ],
            [
                (40, 760, "Invoice"),
                (40, 680, "Meter Serial: 001-B"),
                *address,
                (40, 580, "Billing Cycle: May"),
                (40, 550, "Total: USD 9.00"),
            ],
        )
    )
    fields = result.fields
    assert fields["supplier"].value == "River Utilities"
    assert fields["service_address"].value == "Unit 12 North Street"
    assert fields["service_address"].additional_spans[0].raw == "North Street"
    assert fields["billing_cycle"].value == "May"
    assert fields["meter_serial"].value is None
    assert fields["meter_serial"].raw == "001-A"
    (alternative,) = fields["meter_serial"].candidates
    assert alternative.raw == "001-B" and alternative.page == 2
    assert "conflicting_meter_serial" in result.review_reasons
    assert fields["total"].value == Decimal("9.00")


def test_blank_and_reserved_labels_cannot_supply_other_fields():
    result = DocumentScanner().scan(
        document(
            [
                (40, 760, "Invoice"),
                (40, 720, "Bill to:"),
                (40, 705, "Example Hospital"),
                (40, 660, "Referral:"),
                (40, 640, "Policy Number: 00011"),
                (40, 610, "Tax Included: no"),
                (40, 590, "Discount Included: no"),
                (40, 570, "Currency: $"),
                (40, 540, "Subtotal: 12.00"),
                (40, 510, "VAT: 1.00"),
                (40, 480, "Total: 13.00"),
            ]
        )
    )
    assert result.fields["supplier"] is None
    assert result.fields["customer"].value == "Example Hospital"
    assert "referral" not in result.fields
    assert result.fields["currency"].value is None
    assert result.checks[0].outcome == "unknown"
    assert result.fields["tax_included"] is None
    assert result.fields["discount_included"] is None


class LabelEngine:
    name = "label-test"
    version = "1"

    def recognize(self, image, *, single_line=False):
        w, h = image.size
        return [
            Word(text, (x * w, y * h, (x + 0.2) * w, (y + 0.03) * h), 0.99)
            for text, x, y in [
                ("Invoice", 0.1, 0.1),
                ("Invoice No.", 0.5, 0.1),
                ("RX-421", 0.75, 0.1),
                ("Reference Code:", 0.1, 0.25),
                ("ABC-12", 0.1, 0.30),
                ("Zone: East", 0.6, 0.30),
            ]
        ]


def test_rotated_ocr_details_use_original_coordinates():
    image = BytesIO()
    Image.new("RGB", (280, 320), "white").save(image, format="PNG")
    result = DocumentScanner(ocr=LabelEngine()).scan(image.getvalue(), rotation=90)
    number = result.fields["invoice_id"]
    assert number.value == "RX-421" and number.source == "ocr"
    assert number.bbox == pytest.approx((0.10, 0.05, 0.13, 0.25))
    ref = result.fields["reference_code"]
    assert ref.value == "ABC-12" and ref.source == "ocr"
    assert ref.bbox == pytest.approx((0.30, 0.70, 0.33, 0.90))
    assert result.fields["zone"].value == "East"


def test_school_contact_scope_stops_at_customer_block():
    result = DocumentScanner().scan(
        document(
            [
                (40, 770, "Invoice"),
                (40, 750, "School Name: North School"),
                (40, 730, "Email: office@example.org"),
                (40, 710, "Bill to: Client Name"),
                (40, 690, "Company Name: Example LLC"),
                (40, 670, "Email: client@example.org"),
                (40, 620, "Postal Address:"),
                (40, 600, "Flat 4"),
                (40, 585, "Example Road"),
            ]
        )
    )
    fields = result.fields
    assert fields["school_email"].value == "office@example.org"
    assert fields["email"].value == "client@example.org"
    assert fields["company_name"].value == "Example LLC"
    assert fields["supplier"].value == "North School"
    assert fields["postal_address"].value == "Flat 4 Example Road"
    assert fields["postal_address"].additional_spans[0].raw == "Example Road"


def test_fee_invoice_title_is_not_the_multiline_supplier():
    fields = (
        DocumentScanner()
        .scan(
            document(
                [
                    (40, 760, "Supplier:"),
                    (410, 760, "Fee Invoice"),
                    (40, 740, "Lakeside Learning Centre"),
                    (40, 710, "VAT Rate: 5%"),
                    (40, 680, "Total Due: USD 10.50"),
                ]
            )
        )
        .fields
    )
    assert fields["supplier"].value == "Lakeside Learning Centre"
    assert fields["tax_rate"].value == "5%" and "vat_rate" not in fields
    assert fields["total"] is None


def test_parallel_headings_and_party_blocks_keep_their_own_values():
    data = document(
        [
            (25, 770, "Garden"),
            (445, 770, "INVOICE"),
            (25, 752, "Tools LLC"),
            (444, 752, "GT-2112"),
            (25, 710, "Invoice Date"),
            (150, 710, "Due Date"),
            (260, 710, "Purchase Order"),
            (410, 710, "Terms"),
            (495, 710, "Currency"),
            (25, 690, "03/25/2026"),
            (150, 690, "04/24/2026"),
            (260, 690, "P-481"),
            (410, 690, "Net 30"),
            (495, 690, "USD"),
            (25, 650, "Supplier"),
            (220, 650, "Bill To"),
            (405, 650, "Ship To"),
            (25, 630, "Garden Tools LLC"),
            (220, 630, "Test Buyer"),
            (405, 630, "Warehouse"),
            (25, 610, "12 West Road"),
            (220, 610, "145 Central Lane"),
            (405, 610, "4 East Street"),
            (25, 590, "info@example.org"),
            (220, 590, "buyer@example.org"),
            (405, 590, "Attn. Receiving"),
            (25, 570, "TRN 12345678"),
            (220, 570, "TRN 87654321"),
            (25, 530, "PO date 03/04/2026"),
            (240, 530, "Delivery 03/20/2026"),
            (440, 530, "Note X-12"),
            (25, 370, "Supplier quote Q-123"),
            (25, 350, "Delivery terms Pickup, 4 East Street"),
            (25, 330, "Reference"),
            (170, 330, "GT-2112"),
            (360, 330, "Invoice total"),
            (500, 330, "214.00"),
            (360, 310, "Balance due (USD)"),
            (500, 310, "214.00"),
        ]
    )
    result = DocumentScanner().scan(data, locale="en-US")
    fields = result.fields
    expected = {
        "invoice_id": "GT-2112",
        "issue_date": date(2026, 3, 25),
        "due_date": date(2026, 4, 24),
        "purchase_order": "P-481",
        "terms": "Net 30",
        "currency": "USD",
        "supplier": "Garden Tools LLC",
        "customer": "Test Buyer",
        "ship_to": "Warehouse",
        "supplier_address": "12 West Road",
        "supplier_email": "info@example.org",
        "customer_email": "buyer@example.org",
        "ship_to_attention": "Receiving",
        "supplier_trn": "12345678",
        "customer_trn": "87654321",
        "po_date": date(2026, 3, 4),
        "delivery_date": date(2026, 3, 20),
        "delivery_note": "X-12",
        "supplier_quote": "Q-123",
        "delivery_terms": "Pickup, 4 East Street",
        "total": Decimal("214"),
        "balance_due": Decimal("214"),
    }
    for key, value in expected.items():
        assert fields[key].value == value, key
    assert fields["total"].bbox[0] > 0.8
    assert fields["supplier"].bbox[2] < fields["customer"].bbox[0]
    assert DocumentScanner().scan(data).fields["po_date"].value is None


def test_delivery_fee_is_not_a_delivery_date():
    result = DocumentScanner().scan(
        document([(40, 700, "Invoice"), (40, 600, "Delivery fee USD 10.00")])
    )
    assert "delivery_date" not in result.fields
    assert result.fields["fees"].value == Decimal("10.00")
