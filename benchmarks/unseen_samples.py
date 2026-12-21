"""Fictional invoice families. Keep the answer key and scanner out of this generator."""

from io import BytesIO

from reportlab.pdfgen.canvas import Canvas

AGREEMENT = (
    "The first advisory hour on this invoice is complimentary. "
    "All remaining hours cost USD 80 each."
)


def invoice(
    family: str,
    *,
    clean: bool = False,
    order: tuple[int, ...] = (0, 1, 2, 3),
    clause: str | None = None,
    split: bool = False,
    heading: tuple[str, ...] = (),
    subtotal: str = "",
    extra_tax: bool = False,
    mixed: bool = False,
    rows: tuple[tuple[str, ...], ...] = (),
) -> bytes:
    out = BytesIO()
    p = Canvas(out, pagesize=(650, 840), invariant=True)

    def line(y: int, *values: str) -> None:
        for j, v in enumerate(values):
            p.drawString(32 + j * 600 / len(values), y, v)

    company, title = {
        "design": ("Cedar Bay Studio", "Invoice"),
        "printing": ("Tideway Press", "Printing Invoice"),
        "consulting": ("Quill Advisory", "Consulting Invoice"),
        "rental": ("Example Rental", "Equipment Invoice"),
        "translation": ("Example Translation", "Service Invoice"),
    }[family]
    p.setFont("Helvetica-Bold", 16)
    line(800, title.upper())
    p.setFont("Helvetica", 11)
    line(758, "Supplier: " + company + " LLC")
    line(727, "Invoice number: TEST-44")
    line(695, "Issue date: 2026-12-10")
    line(667, "Currency: USD")
    line(638, "Bill to: Example Co")
    headers: tuple[str, ...]
    charge = "240.00" if clean else "260.00"
    total = "460.00" if clean else "480.00"
    if family == "design":
        headers = ("Description", "Quantity", "Unit price", "Amount")
        entries = [
            ("Illustration", "3", "80.00", charge),
            ("Typesetting", "2", "50.00", "100.00"),
            ("Proofing", "4", "30.00", "120.00"),
        ]
    elif family == "printing":
        headers = ("Run cost", "Print job", "Per copy", "Copies")
        entries = [
            (charge, "Catalogues", "3.00", "80"),
            ("100.00", "Booklets", "2.00", "50"),
            ("120.00", "Posters", "6.00", "20"),
        ]
    elif family == "consulting":
        headers = ("Rate", "Service", "Qty", "Amount")
        entries = [
            ("80.00", "Advisory hours", "3", "160.00" if clean else "240.00"),
            ("50.00", "Site visits", "2", "100.00"),
            ("30.00", "Report copies", "4", "120.00"),
        ]
        if split:
            entries[:1] = [
                ("80.00", "Advisory hours", "1", "80.00"),
                ("80.00", "Advisory hours", "2", "160.00"),
            ]
        total = "380.00" if clean else "460.00"
        if clause is None:
            clause = AGREEMENT
    elif family == "translation":
        headers = ("Volume", "Per page", "Assignment", "Line charge")
        entries = [
            ("15", "8.00", "Manual", "120.00"),
            ("9", "5.00", "Guide", "50.00"),
            ("6", "12.00", "Handbook", "72.00"),
        ]
        total = "242.00"
    else:
        headers = ("Description", "Quantity", "Unit price", "Amount")
        entries = [("Pump days", "4", "35.00", "140.00"), ("Delivery", "1", "20.00", "20.00")]
        total = "160.00"
        clause = "The first pump day on this invoice is free. Remaining days cost USD 35 each."
    headers = heading or headers
    for i, record in enumerate([headers, *(rows or entries)]):
        cells = [record[j] for j in order]
        if extra_tax:
            cells.append("Tax" if not i else "0.00")
        line(558 - 34 * i, *cells)
    for i, (label, value) in enumerate(
        [("Subtotal", subtotal or total), ("Tax", "0.00"), ("Invoice total", total)]
    ):
        line(354 - 34 * i, label, value)
    if clause:
        line(194, "Service agreement")
        if mixed:
            from PIL import Image, ImageDraw, ImageFont

            strip = Image.new("RGB", (1800, 260), "white")
            ImageDraw.Draw(strip).text(
                (20, 80), clause, fill="black", font=ImageFont.load_default(size=28)
            )
            p.drawInlineImage(strip, 20, 64, 600, 90)
        else:
            for i, part in enumerate(clause.split("\n")):
                line(166 - i * 16, part)
    p.save()
    return out.getvalue()


def raster(pdf: bytes) -> bytes:
    import pypdfium2 as pdfium  # type: ignore[import-untyped]

    out = BytesIO()
    with pdfium.PdfDocument(pdf) as doc:
        doc[0].render(scale=2.5).to_pil().save(out, format="PNG")
    return out.getvalue()
