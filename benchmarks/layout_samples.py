"""Fictional ledgers. This module deliberately has no scanner dependency."""

from io import BytesIO

from reportlab.pdfgen.canvas import Canvas


def consolidated(
    *,
    clean: bool = False,
    right: bool = False,
    ambiguous: bool = False,
    missing_cap: bool = False,
    other_currency: bool = False,
) -> bytes:
    out = BytesIO()
    pdf = Canvas(out, pagesize=(800, 820), invariant=True)
    start = 26 if right else 165
    aside = 674 if right else 15

    def page(title: str) -> None:
        pdf.setFont("Helvetica", 10)
        for j, (key, value) in enumerate(
            [
                ("Invoice No.", "AB-00031"),
                ("Issued", "2026-05-02"),
                ("Order", "PO-77"),
                ("Due date", "2026-06-02"),
                ("Currency", "AED"),
            ]
        ):
            pdf.drawString(aside, 635 - j * 94, key)
            pdf.drawString(aside, 612 - j * 94, value)
        pdf.drawString(start, 750, title)
        pdf.drawString(start, 22, "TEST COPY / EXAMPLE ONLY")

    def line(y: int, *cells: str, columns: tuple[int, ...] = ()) -> None:
        pdf.setFont("Helvetica", 9)
        for offset, value in zip(columns or (0, 185, 480), cells, strict=False):
            pdf.drawString(start + offset, y, value)

    first, second = "321-55501001", "321-55501002"
    page("Consolidated air cargo invoice")
    line(700, "Supplier", "Bill to")
    line(680, "Orbit Transport LLC", "Cedar Clinic LLC")
    line(635, "Schedule", "Charge category", "Amount (AED)")
    for i, (ref, category, value) in enumerate(
        [
            ("20", "Line haul", "5600.00" if clean else "6000.00"),
            ("30", "Terminal", "430.00" if clean else "465.00"),
            ("40", "Extras", "80.00" if clean else "155.00"),
            ("50", "Account adjustments", "-110.00" if clean else "10.00"),
        ]
    ):
        line(600 - i * 34, ref, category, value)
    line(
        400,
        "Invoice total including tax of AED 0.00",
        "6000.00" if clean else "6630.00",
        columns=(0, 480),
    )
    line(350, "Advance received / R-909", "-1000.00", columns=(0, 480))
    line(
        300, "Balance due / 06/02/2026", "AED 5000.00" if clean else "AED 5650.00", columns=(0, 480)
    )
    pdf.showPage()
    page("Dispatch register")
    cols: tuple[int, ...] = (0, 85, 220, 320, 410, 520)
    line(635, "Ref", "Master AWB", "To", "Pieces", "Bill kg", "Days", columns=cols)
    line(600, "R01", first, "Olive", "10", "400", "2", columns=cols)
    line(565, "R02", first if ambiguous else second, "Elm", "20", "600", "6", columns=cols)
    pdf.showPage()
    page("Line haul")
    cols = (0, 65, 164, 275, 347, 420, 493, 555)
    line(
        635, "Line", "To", "Master AWB", "Bill kg", "Rate", "Freight", "Fuel", "Total", columns=cols
    )
    line(
        600,
        "L1",
        "Olive",
        first,
        "400" if clean else "420",
        "4.00",
        "1600.00" if clean else "1680.00",
        "400.00" if clean else "420.00",
        "2000.00" if clean else "2100.00",
        columns=cols,
    )
    line(
        565,
        "L2",
        "Elm",
        second,
        "600",
        "5.00" if clean else "5.50",
        "3000.00" if clean else "3300.00",
        "600.00",
        "3600.00" if clean else "3900.00",
        columns=cols,
    )
    line(495, "Schedule 20 / Line haul", "5600.00" if clean else "6000.00", columns=(0, 555))
    pdf.showPage()
    page("Terminal")
    cols = (0, 60, 174, 258, 352, 418, 490, 561)
    line(
        635,
        "Line",
        "Master AWB",
        "Pieces",
        "Handling",
        "Days",
        "Storage",
        "Transfer",
        "Total",
        columns=cols,
    )
    line(
        600,
        "H1",
        first,
        "10",
        "100.00" if clean else "115.00",
        "2",
        "10.00",
        "45.00",
        "155.00" if clean else "170.00",
        columns=cols,
    )
    line(
        565,
        "H2",
        second,
        "20",
        "200.00",
        "6",
        "30.00" if clean else "50.00",
        "45.00",
        "275.00" if clean else "295.00",
        columns=cols,
    )
    line(495, "Schedule 30 / Terminal", "430.00" if clean else "465.00", columns=(0, 561))
    pdf.showPage()
    page("Extras")
    cols = (0, 75, 202, 336, 411, 480, 560)
    line(635, "Line", "Master AWB", "Work order", "Unit", "Qty", "Rate", "Amount", columns=cols)
    line(
        600,
        "S1",
        second,
        "Cool bay",
        "hr",
        "4" if clean else "6",
        "20.00",
        "80.00" if clean else "120.00",
        columns=cols,
    )
    if not clean:
        line(
            565,
            "S2",
            first.replace("-", ""),
            "Cart trip",
            "trip",
            "1",
            "45.00",
            "45.00",
            columns=cols,
        )
    line(495, "Schedule 40 / Extras", "80.00" if clean else "155.00", columns=(0, 560))
    pdf.showPage()
    page("Contract rates")
    line(
        700,
        "Schedule to PO-77 / Applies to all shipments / Amounts in "
        + ("USD" if other_currency else "AED"),
    )
    cols = (0, 100, 216, 490)
    line(635, "Line", "Memo", "Description", "Amount", columns=cols)
    line(600, "C1", "CM-8", "Rebate", "-50.00", columns=cols)
    line(565, "C2", "CM-9", "Service adjustment", "-60.00" if clean else "60.00", columns=cols)
    line(530, "Net", "Account adjustments", "-110.00" if clean else "10.00", columns=(0, 216, 490))
    for i, (key, clause) in enumerate(
        [
            ("Base freight", "Olive 4.00/kg. Elm 5.00/kg. Apply register weights only."),
            ("Fuel", "Add 1.00/kg for all lanes, using the same register weights."),
            ("Handling", "Charge 10.00 per accepted piece."),
            (
                "Storage",
                "First 1 day free. Additional days cost 10.00 each"
                + ("." if missing_cap else ", capped at 30.00 per AWB."),
            ),
            ("Transfer", "One fee of 45.00 per AWB covers all transfers, including cart trips."),
            ("Special services", "Cool bay 20.00/hr, maximum 4 billable hours per AWB."),
            ("Credits", "Deduct both CM-8 (50.00) and CM-9 (60.00) from service charges."),
            (
                "Advance",
                "Receipt R-909 confirms 1000.00 paid on 05/01/2026. Deduct once from total.",
            ),
        ]
    ):
        line(460 - i * 38, key, clause)
    pdf.save()
    return out.getvalue()


def grid(
    headers: tuple[str, ...], rows: tuple[tuple[str, ...], ...], *, total: str = "120.00"
) -> bytes:
    out = BytesIO()
    pdf = Canvas(out, pagesize=(650, 810), invariant=True)
    pdf.drawString(25, 770, "Invoice ID: Z-900")
    pdf.drawString(25, 740, "Supplier: Example Works")
    pdf.drawString(25, 710, "Currency: AED")
    pdf.drawString(25, 680, "Issue date: 2026-01-07")
    for i, row in enumerate((headers, *rows)):
        for j, value in enumerate(row):
            pdf.drawString(25 + j * 600 / len(headers), 610 - i * 34, value)
    pdf.drawString(25, 190, "Subtotal 120.00")
    pdf.drawString(25, 165, "Tax 0.00")
    pdf.drawString(25, 140, "Invoice total " + total)
    pdf.save()
    return out.getvalue()
