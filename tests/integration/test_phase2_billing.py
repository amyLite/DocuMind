"""Fictional six-section freight invoice and independent contract controls."""

from io import BytesIO

import pytest
from reportlab.pdfgen.canvas import Canvas

from documind_extract import DocumentScanner, Edit, review_document

TERMS = (
    "Use the greater of gross and volumetric weight.",
    "All per kg charges use chargeable weight.",
    "Fuel surcharge: AED 2.00 per kg",
    "Security screening rate: AED 1.50 per kg",
    "Documentation AED 320.00 once per air waybill",
    "Service credits are deducted from the amount due.",
)
DISCOUNT = "Shipments exceeding 1,000 kg receive 20% off fuel, excluding refrigerated cargo."


def cargo(
    *,
    fixed=False,
    alternate=False,
    discount=None,
    weight=950,
    kind=None,
    extra=(),
    unit="KG",
    memo=True,
):
    out = BytesIO()
    pdf = Canvas(out, pagesize=(600, 800), invariant=True)
    waybills = [f"999-0000000{i}" for i in range(1, 7)]
    # A known, fixed ledger. Do not infer the expected checks from the parser.
    subtotals = (
        [13780, 8220, 19225, 12400, 15400, 14114]
        if fixed
        else [13960, 8320, 19135, 12600, 15720, 14414]
    )
    for page, awb in enumerate(waybills, 1):
        pdf.setFont("Helvetica", 9)
        pdf.drawString(25, 775, "Air cargo invoice")
        pdf.drawString(25, 758, "Invoice ID: SYN-CARGO-12")
        pdf.drawString(25, 741, "Supplier: Example Air Logistics")
        pdf.drawString(25, 724, "Invoice date: 2026-01-02")
        pdf.drawString(25, 707, f"AWB: {awb}")
        if page == 2 and kind:
            pdf.drawString(280, 707, f"Cargo type: {kind}")
        for x, lab, val in [
            (25, "Gross weight", 820 if page == 2 else 1240 if page == 1 else 800),
            (182, "Volumetric weight", weight if page == 2 else 790),
        ]:
            pdf.drawString(x, 685, lab)
            pdf.drawString(x, 668, f"{val} kg")
        pdf.drawString(25, 643, "ABC / XYZ")
        pdf.drawString(145, 643, f"Origin to City {page}")
        for i in range(9):
            number = (page - 1) * 8 + i
            if not i:
                values = ("Line", "Service", "AWB", "Unit", "Qty", "Rate", "Amount (AED)")
            else:
                amount = [330, 1000, 2400, 1600, 2200, 2000][page - 1]
                if number == 24:
                    amount = 2425
                if number == 47:
                    amount = 2264
                values = (
                    str(number).zfill(2),
                    "Warehouse",
                    awb,
                    "EA",
                    "1",
                    f"{amount}.00",
                    f"{amount}.00",
                )
                if number == 1:
                    values = (
                        "01",
                        "Air freight",
                        awb,
                        "KG",
                        "1,240",
                        "9.25",
                        "11470.00" if fixed else "11650.00",
                    )
                if number == 10:
                    qty = weight if fixed or discount else 1000
                    values = ("10", "Fuel surcharge", awb, unit, str(qty), "2.00", f"{qty * 2}.00")
                if number == 13 or (number == 40 and not fixed):
                    values = (
                        str(number),
                        "AWB documentation",
                        waybills[1],
                        "AWB",
                        "1",
                        "320.00",
                        "320.00",
                    )
                if number == 27:
                    values = (
                        "27",
                        "Security screening",
                        awb,
                        "KG",
                        "800",
                        "1.50" if fixed else "1.75",
                        "1200.00" if fixed else "1400.00",
                    )
                if number == 40 and fixed:
                    continue
                if number == 48:
                    values = (
                        "48",
                        "Service credit",
                        awb,
                        "CR",
                        "1",
                        "150.00",
                        "-150.00" if fixed else "150.00",
                    )
            order = [0, 2, 1, 3, 4, 5, 6] if alternate else list(range(7))
            for x, j in zip((25, 74, 208, 314, 370, 435, 505), order, strict=True):
                pdf.drawString(x, 615 - 20 * i, values[j])
        pdf.drawString(295, 425, f"Page {page} subtotal")
        pdf.drawString(505, 425, f"{subtotals[page - 1]}.00")
        if page == (3 if alternate else 1):
            pdf.drawString(25, 394, "Purchase order billing terms")
            clauses = (*TERMS, *extra, *([discount] if discount else []))
            for i, text in enumerate(clauses):
                if alternate:
                    text = (
                        text.replace("Use the greater", "Bill the higher").replace("per kg", "/kg")
                        if "All per" not in text
                        else "All kg charges use that chargeable weight."
                    )
                pdf.drawString(25, 377 - i * 16, text)
        if page == 6:
            if memo:
                pdf.drawString(25, 380, "Credit memo CM-SYN")
                pdf.drawString(25, 360, "Agreed rebate of AED 150.00 for delay.")
            pdf.drawString(25, 295, "Subtotal, pages 1-6 " + ("83139.00" if fixed else "84149.00"))
            pdf.drawString(25, 275, "Tax 0.00")
            pdf.drawString(25, 255, "Invoice total " + ("83139.00" if fixed else "84549.00"))
        pdf.showPage()
    pdf.save()
    return out.getvalue()


@pytest.mark.parametrize("alternate", [False, True])
def test_six_page_billing(alternate):
    scan = DocumentScanner().scan(cargo(alternate=alternate))
    assert len(scan.line_items) == 48
    assert scan.line_items[0]["quantity"].raw == "1,240"
    failed = {c.id: c.calculation for c in scan.checks if c.outcome == "fail"}
    assert {k: (c.expected, c.difference) for k, c in failed.items()} == {
        "item_1_amount": ("11470.00", "-180.00"),
        "item_10_chargeable_weight": ("1900.00", "-100.00"),
        "page_3_subtotal": ("19225.00", "90.00"),
        "item_27_po_rate": ("1200.00", "-200.00"),
        "item_40_duplicate_documentation": ("0.00", "-320.00"),
        "item_48_service_credit": ("-150.00", "-300.00"),
        "invoice_sum": ("84149.00", "-400.00"),
    }
    assert "page 2, line 13" in failed["item_40_duplicate_documentation"].basis
    assert "City 5" in failed["item_40_duplicate_documentation"].basis
    assert ("page 3" if alternate else "page 1") in failed["item_27_po_rate"].basis
    reviewed = review_document(scan, [Edit(row=9, field="quantity", value="950")])
    assert (
        next(c for c in reviewed.checks if c.id == "item_10_amount").calculation.expected
        == "1900.00"
    )
    assert all(
        c.outcome == "pass"
        for c in DocumentScanner().scan(cargo(fixed=True, alternate=alternate)).checks
    )


@pytest.mark.parametrize(
    "weight,kind,expected",
    [
        (999, "Non-refrigerated", None),
        (1000, "Non-refrigerated", None),
        (1200, "Refrigerated", None),
        (1200, "Non-refrigerated", "1920.00"),
    ],
)
def test_discount_boundary_and_exception(weight, kind, expected):
    result = DocumentScanner().scan(cargo(discount=DISCOUNT, weight=weight, kind=kind))
    check = next(c for c in result.checks if c.id == "item_10_fuel_discount")
    if expected:
        assert check.calculation.expected == expected
        assert "20%" in check.calculation.basis
        updated = review_document(result, [Edit(field="amount", row=9, value=expected)])
        assert next(c for c in updated.checks if c.id == check.id).outcome == "pass"
    else:
        assert check.outcome == "pass"


@pytest.mark.parametrize(
    "options",
    [
        dict(discount=DISCOUNT),
        dict(discount=DISCOUNT, kind="Unknown"),
        dict(discount=DISCOUNT.split(", excluding")[0], kind="Refrigerated"),
        dict(discount=DISCOUNT, kind="Non-refrigerated", unit="LB"),
        dict(discount=DISCOUNT, kind="Non-refrigerated", extra=("Fuel surcharge AED 3.00/kg",)),
        dict(discount=DISCOUNT, kind="Non-refrigerated", extra=("Fuel surcharge AED 3.00/lb",)),
        dict(
            discount=DISCOUNT,
            kind="Non-refrigerated",
            extra=("Fuel surcharge AED 3/kg on weekends",),
        ),
        dict(discount=DISCOUNT, kind="Non-refrigerated", extra=(DISCOUNT.replace("20%", "30%"),)),
    ],
)
def test_unverified_discount_no_suggestion(options):
    result = DocumentScanner().scan(cargo(weight=1200, **options))
    relevant = [c for c in result.checks if c.id.startswith("item_10_")]
    assert relevant and all(c.outcome == "unknown" and c.calculation is None for c in relevant)


def test_credit_requires_unambiguous_evidence():
    result = DocumentScanner().scan(cargo(memo=False))
    assert next(c for c in result.checks if c.id.startswith("item_48_")).outcome == "unknown"


def test_six_page_scan_recovers_same_billing_evidence(monkeypatch):
    """Run the real OCR engine offline on synthetic 200 dpi scans."""
    import socket

    pytest.importorskip("rapidocr")
    pytest.importorskip("onnxruntime")
    from reportlab.lib.utils import ImageReader

    from documind_extract.ingest.render import render

    def offline(*args, **kwargs):
        pytest.fail("Unexpected network access during scan")

    monkeypatch.setattr(socket.socket, "connect", offline)
    monkeypatch.setattr(socket, "getaddrinfo", offline)
    native = cargo()
    images = BytesIO()
    pdf = Canvas(images, pagesize=(600, 800), invariant=True)
    for page in range(1, 7):
        pdf.drawImage(ImageReader(render(native, page)), 0, 0, width=600, height=800)
        pdf.showPage()
    pdf.save()
    scan = DocumentScanner(ocr="rapidocr").scan(images.getvalue())
    assert len(scan.line_items) == 48 and all(p.method == "ocr" for p in scan.pages)
    expected = DocumentScanner().scan(native)

    def findings(result):
        return {c.id: c.calculation.expected for c in result.checks if c.calculation}

    assert findings(scan) == findings(expected)
    assert scan.line_items[39]["air_waybill"].page == 5
    assert scan.fields["po_fuel_surcharge"].source == "ocr"


def test_same_documentation_on_another_waybill_is_not_duplicate():
    scan = DocumentScanner().scan(cargo())
    review = review_document(scan, [Edit(field="air_waybill", row=39, value="999-00000005")])
    assert not any("duplicate_documentation" in c.id for c in review.checks)
    assert next(c for c in review.checks if c.id == "item_40_amount").outcome == "pass"
