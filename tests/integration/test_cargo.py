"""Independent synthetic shipments. Each defect has its own source and arithmetic."""

from decimal import Decimal
from io import BytesIO

from reportlab.pdfgen.canvas import Canvas

from documind_extract import DocumentScanner, Edit, ScanResult, review_document


def cargo_invoice(*, terms=True, corrected=False, conflict=False):
    pdf = BytesIO()
    canvas = Canvas(pdf, pagesize=(600, 800), invariant=True)
    # Same charge on different waybills is legitimate. The sixth line reuses
    # the first shipment's reference in a different section.
    first, second, third = "123-00000001", "123-00000002", "123-00000003"
    shipments = [
        (
            first,
            [
                ("11", "Air freight", first, "KG", "20", "3.00", "60.00" if corrected else "65.00"),
                ("12", "AWB documentation", first, "AWB", "1", "25.00", "25.00"),
            ],
            "85.00" if corrected else "90.00",
        ),
        (
            second,
            [
                (
                    "21",
                    "Fuel surcharge",
                    second,
                    "KG",
                    "20" if corrected else "30",
                    "2.50",
                    "50.00" if corrected else "75.00",
                ),
                ("22", "AWB documentation", second, "AWB", "1", "25.00", "25.00"),
            ],
            "75.00" if corrected else "96.00",
        ),
        (
            third,
            [
                (
                    "31",
                    "Security screening",
                    third,
                    "KG",
                    "20",
                    "1.25" if corrected else "1.75",
                    "25.00" if corrected else "35.00",
                ),
                (
                    "32",
                    "AWB documentation",
                    third if corrected else first,
                    "AWB",
                    "1",
                    "25.00",
                    "25.00",
                ),
                (
                    "33",
                    "Service credit",
                    third,
                    "CR",
                    "1",
                    "10.00",
                    "-10.00" if corrected else "10.00",
                ),
            ],
            "40.00" if corrected else "70.00",
        ),
    ]
    for page, (awb, lines, subtotal) in enumerate(shipments, 1):
        canvas.setFont("Helvetica", 9)
        canvas.drawString(400, 770, "AIR CARGO INVOICE")
        canvas.drawString(400, 753, f"TEST-123 / Page {page} of 3")
        canvas.drawString(25, 730, "Invoice date: 2026-01-01")
        canvas.drawString(25, 710, "Supplier: Example Cargo Ltd")
        canvas.drawString(25, 695, "ABC / XYZ")
        canvas.drawString(150, 695, f"City to Port {page}")
        canvas.drawString(25, 680, f"Air waybill {awb}")
        for x, key, value in [
            (25, "GROSS WEIGHT", "10 kg" if page == 2 else "20 kg"),
            (155, "VOLUME WEIGHT", "20 kg" if page == 2 else "10 kg"),
            (300, "CHARGEABLE", "20 kg"),
            (430, "PO FREIGHT RATE", "3.00 AED/kg"),
        ]:
            canvas.drawString(x, 650, key)
            canvas.drawString(x, 630, value)
        header = ("LINE", "SERVICE", "AIR WAYBILL", "UNIT", "QTY", "RATE", "AMOUNT (AED)")
        for i, line in enumerate([header, *lines]):
            for x, value in zip((25, 80, 220, 320, 375, 430, 515), line, strict=True):
                canvas.drawString(x, 595 - i * 22, value)
        canvas.drawString(300, 480, f"Page {page} subtotal")
        canvas.drawString(515, 480, subtotal)
        if terms:
            for i, term in enumerate(
                [
                    "PO BILLING TERMS",
                    "Bill the higher of gross and volume weight.",
                    "All kg charges use that chargeable weight.",
                    "Fuel surcharge AED 2.50/kg",
                    "Security screening AED 2.75/kg"
                    if conflict and page == 1
                    else "Security screening AED 1.25/kg",
                    "Documentation AED 25.00 once per AWB",
                    "Service credits reduce the amount due.",
                ]
            ):
                canvas.drawString(25, 440 - 16 * i, term)
        if page == 3:
            canvas.drawString(25, 310, "Credit memo TEST-C")
            canvas.drawString(25, 293, "Agreed rebate of AED 10.00 for damage.")
            canvas.drawString(
                25, 225, "Subtotal, pages 1-3 " + ("200.00" if corrected else "256.00")
            )
            canvas.drawString(25, 205, "Tax 0.00")
            canvas.drawString(25, 185, "Invoice total " + ("200.00" if corrected else "260.00"))
            canvas.drawString(25, 165, "Payments received 0.00")
            canvas.drawString(25, 145, "Balance due " + ("200.00" if corrected else "260.00"))
        canvas.drawString(25, 30, "Service period 2026-01-01 to 2026-01-31")
        canvas.showPage()
    canvas.save()
    return pdf.getvalue()


def failures(result):
    return {c.id: c.calculation for c in result.checks if c.outcome == "fail"}


def test_shipment_checks_and_source_links():
    result = DocumentScanner().scan(cargo_invoice())
    assert result.fields["invoice_id"].value == "TEST-123"
    assert len(result.line_items) == 7
    assert result.line_items[5]["air_waybill"].page == 3
    assert result.line_items[5]["air_waybill"].raw == "123-00000001"
    assert result.line_items[5]["description"].value == "AWB documentation"
    assert result.fields["page_2_volume_weight_kg"].page == 2
    assert result.fields["po_security_screening"].raw == "Security screening AED 1.25/kg"
    assert result.fields["amount_paid"].value == Decimal(0)
    failed = failures(result)
    assert {k: (v.expected, v.difference) for k, v in failed.items()} == {
        "item_1_amount": ("60.00", "-5.00"),
        "item_3_chargeable_weight": ("50.00", "-25.00"),
        "page_2_subtotal": ("100.00", "4.00"),
        "item_5_po_rate": ("25.00", "-10.00"),
        "item_6_duplicate_documentation": ("0.00", "-25.00"),
        "item_7_service_credit": ("-10.00", "-20.00"),
        "invoice_sum": ("256.00", "-4.00"),
    }
    duplicate = failed["item_6_duplicate_documentation"].basis
    assert "page 1, line 12" in duplicate and "123-00000003" in duplicate
    assert "City to Port 1" in duplicate and "City to Port 3" in duplicate
    assert "20 kg × 2.50" in failed["item_3_chargeable_weight"].basis
    assert (
        review_document(ScanResult.model_validate_json(result.model_dump_json()), []).checks
        == result.checks
    )


def test_recheck_corrected_values_and_preserve_printed_amounts():
    result = DocumentScanner().scan(cargo_invoice())
    edits = [
        Edit(row=i, field="amount", value=v)
        for i, v in [(0, "60.00"), (2, "50.00"), (4, "25.00"), (5, "0.00"), (6, "-10.00")]
    ]
    changed = failures(review_document(result, edits))
    assert changed["item_3_quantity"].expected == "20"
    assert changed["item_5_unit_price"].expected == "1.25"
    assert changed["page_3_subtotal"].expected == "15.00"
    assert not any(k.startswith(("item_6_", "item_7_")) for k in changed)
    assert result.line_items[6]["amount"].value == Decimal("10.00")
    edits.extend(
        [Edit(row=2, field="quantity", value="20"), Edit(row=4, field="unit_price", value="1.25")]
    )
    for key, value in [
        ("page_1_subtotal", "85.00"),
        ("page_2_subtotal", "75.00"),
        ("page_3_subtotal", "15.00"),
        ("subtotal", "175.00"),
        ("total", "175.00"),
        ("balance_due", "175.00"),
    ]:
        edits.append(Edit(field=key, value=value))
    assert not failures(review_document(result, edits))


def test_only_apply_explicit_unambiguous_terms():
    scan = DocumentScanner().scan
    clean = scan(cargo_invoice(corrected=True))
    assert clean.status == "review" and all(c.outcome == "pass" for c in clean.checks)
    no_terms = failures(scan(cargo_invoice(terms=False)))
    assert set(no_terms) == {"item_1_amount", "page_2_subtotal", "invoice_sum"}
    conflict = scan(cargo_invoice(conflict=True))
    assert "conflicting_po_security_screening" in conflict.review_reasons
    assert "item_5_po_rate" not in failures(conflict)
