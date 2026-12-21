"""Fictional shipment PDFs. No imports from the extractor or expected results."""

from io import BytesIO

from reportlab.pdfgen.canvas import Canvas


def shipment_invoice(
    storage: str = "First one day free, then 14.00/day. Maximum 42.00 per shipment.",
    *,
    reverse: bool = False,
    alternate: bool = False,
    repeated: bool = False,
    clean: bool = False,
    wrong_page: bool = False,
    other_currency: bool = False,
) -> bytes:
    out = BytesIO()
    pdf = Canvas(out, pagesize=(800, 860), invariant=True)

    def line(y: int, *values: str, columns: tuple[int, ...] = (35, 175)) -> None:
        pdf.setFont("Helvetica", 10)
        for x, value in zip(columns, values, strict=False):
            pdf.drawString(x, y, value)

    first, second = "123-00123456", "456-00987654"
    line(820, "Invoice / QA-105")
    line(790, "Supplier: Fictional Air Ltd")
    line(760, "Issue date: 2025-04-23")
    line(730, "All charges in EUR" if other_currency else "All charges in USD")
    line(675, "Shipment register")
    cols: tuple[int, ...] = (35, 130, 270, 410, 510, 630)
    for y, data in (
        (640, ("Lot", "Air waybill", "Departure", "Bill kg", "Pieces", "Days held")),
        (610, ("R", first, "2025-04-09", "50", "3", "6")),
        (580, ("S", first if repeated else second, "2025-04-10", "20", "2", "1")),
    ):
        line(y, *(data[::-1] if reverse else data), columns=cols)
    line(510, "Contract rates")
    line(
        470,
        "Carriage",
        "Use registered bill kg for all weight charges. Departures through Apr 9 cost",
    )
    line(
        449,
        "2.00/kg. From Apr 10 onward the rate is 1.50/kg. Fuel is 0.60/kg throughout.",
        columns=(175,),
    )
    line(410, "Handling", "8.00 per accepted piece.")
    line(370, "Storage", storage)
    line(330, "Screening", "0.20/kg with a minimum of 9.00 per shipment.")
    line(
        290,
        "Documentation",
        "One 12.00 fee per AWB. Includes electronic filing and archive retrieval.",
    )
    line(250, "Settlement", "Deduct rebate DN-4 of 10.00 and service credit Z-5 of 5.00.")
    line(
        229,
        "Apply the full 30.00 advance received under receipt AD-3. Tax is zero.",
        columns=(175,),
    )
    pdf.showPage()
    line(815, "Service details")
    cols = (35, 235 if reverse else 120, 365, 475, 575, 695)

    def grid(y: int, lot: str, awb: str, rows: list[tuple[str, ...]], amount: str) -> None:
        line(y, ("Air waybill: " if alternate else "AWB ") + awb)
        for i, row in enumerate([("ID", "Charge", "Quantity", "Unit", "Rate", "Amount"), *rows]):
            if alternate:
                row = tuple(row[j] for j in (0, 1, 3, 4, 2, 5))
            elif reverse:
                row = tuple(row[j] for j in (1, 0, 3, 2, 4, 5))
            line(y - 34 - i * 29, *row, columns=cols)
        line(
            y - 34 - 29 * (len(rows) + 1),
            ("Lot " if alternate else "Shipment ") + lot + " / subtotal",
            amount,
            columns=(35, 695),
        )

    grid(
        760,
        "R",
        first,
        [
            ("R1", "Base carriage", "50", "kg", "2.00", "100.00"),
            ("R2", "Storage", "3" if clean else "5", "day", "14.00", "42.00" if clean else "70.00"),
            ("R3", "AWB documentation", "1", "file", "12.00", "12.00"),
            ("R4", "Fuel levy", "50", "kg", "0.60", "30.00"),
        ],
        "184.00" if clean else "212.00",
    )
    grid(
        450,
        "S",
        second,
        [
            ("S1", "Base carriage", "20", "kg", "1.50", "30.00"),
            ("S2", "Screening", "20", "kg", "0.20", "9.00"),
            ("S3", "Piece handling", "2", "pc", "8.00", "16.00"),
            ("S4", "Storage", "0", "day", "14.00", "0.00"),
        ],
        "55.00",
    )
    pdf.showPage()
    line(820, "Settlement summary")
    cols = (35, 160, 360, 590)
    line(730, "Lot", "AWB", "Source page", "Amount", columns=cols)
    line(695, "R", first, "1" if wrong_page else "2", "184.00" if clean else "212.00", columns=cols)
    line(660, "S", second, "2", "55.00", columns=cols)
    for i, (label, amount) in enumerate(
        [
            ("Consolidated shipments", "239.00" if clean else "267.00"),
            ("Volume rebate / DN-4", "-10.00"),
            ("Service credit / Z-5", "-5.00"),
            ("Tax", "0.00"),
            ("Invoice total", "224.00" if clean else "252.00"),
            ("Advance received / AD-3", "-30.00"),
            ("Balance due", "USD 194.00" if clean else "USD 222.00"),
        ]
    ):
        line(600 - i * 35, label, amount, columns=(35, 590))
    pdf.save()
    return out.getvalue()
