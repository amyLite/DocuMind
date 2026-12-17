"""Print synthetic source documents independently of the benchmark annotations."""

from pathlib import Path

from reportlab.pdfgen.canvas import Canvas

ROOT = Path(__file__).parent


def invoice(
    name: str,
    layout: str,
    supplier: str,
    code: str,
    date: str,
    currency: str,
    items: list[tuple[str, str]],
    subtotal: str,
    tax: str,
    total: str,
    *,
    paid: str = "",
    due: str = "",
    quality: str = "clean",
) -> None:
    width, height = {"receipt": (345, 700), "landscape": (810, 570)}.get(layout, (600, 800))
    pdf = Canvas(str(ROOT / f"{name}.pdf"), pagesize=(width, height), invariant=True)
    pdf.setTitle(f"Synthetic invoice | {name}")
    left = 125 if layout == "sidebar" else 32
    right = width - 32
    if quality == "skewed":
        pdf.rotate(0.6)
    if layout == "sidebar":
        pdf.setFillColorRGB(0.08, 0.22, 0.29)
        pdf.rect(0, 0, 95, height, fill=1, stroke=0)
    if layout == "boxed":
        pdf.setStrokeColorRGB(0.3, 0.45, 0.6)
        for y, h in [(540, 155), (330, 110), (85, 165)]:
            pdf.rect(20, y, width - 40, h)
    pdf.setFillGray(0.68 if quality == "faint" else 0.12)
    pdf.setFont("Helvetica-Bold", 20)
    pdf.drawString(left, height - 63, "INVOICE")
    pdf.setFont("Helvetica", 9)
    pdf.drawRightString(right, 18, "SYNTHETIC SAMPLE")

    def pair(y: int, label: str, value: str, x: int = left) -> None:
        pdf.setFont("Helvetica", 11)
        if layout == "compact":
            pdf.drawString(x, y, f"{label}: {value}")
        else:
            pdf.drawString(x, y, f"{label}:")
            pdf.drawRightString(right, y, value)

    top = height - 130
    if layout == "letterhead":
        pdf.setFont("Helvetica-Bold", 13)
        pdf.drawString(left, height - 28, supplier)
    else:
        pair(top, "Vendor" if layout == "receipt" else "Supplier", supplier)
    for index, (label, text) in enumerate(
        [("Invoice No", code), ("Invoice Date", date), ("Currency", currency)]
    ):
        y = top - (index + 1) * (20 if layout == "compact" else 32)
        if layout == "split_header":
            pdf.drawString(left, y, ["Client: Example", "Order: P-18", "Region: West"][index])
            pair(y, label, text, 310)
        else:
            pair(y, label, text)

    table_y = {"summary_first": 235, "landscape": 285, "receipt": 390}.get(layout, 415)
    pdf.setFont("Helvetica-Bold", 11)
    pdf.drawString(left, table_y, "Description")
    pdf.drawRightString(right, table_y, "Amount")
    pdf.line(left, table_y - 7, right, table_y - 7)
    pdf.setFont("Helvetica", 11)
    for index, (description, amount) in enumerate(items, 1):
        pdf.drawString(left, table_y - index * 27, description)
        pdf.drawRightString(right, table_y - index * 27, amount)

    if layout == "separate_summary":
        pdf.showPage()
        pdf.setFont("Helvetica-Bold", 20)
        pdf.drawString(left, 725, "Payment summary")
    start = {"summary_first": 460, "separate_summary": 620, "landscape": 162}.get(layout, 225)
    labels = ["Subtotal", "VAT", "Grand Total", "Paid", "Balance Due"]
    if layout == "receipt":
        labels[:3] = ["Net", "Tax", "Total"]
    for index, value in enumerate((subtotal, tax, total, paid, due)):
        if value:
            pair(start - index * 30, labels[index], value, left if width < 400 else width - 275)
    pdf.save()


def generate() -> None:
    invoice(
        "deposit",
        "separate_summary",
        "Lighthouse Works",
        "LW-906",
        "13 Jun 2026",
        "AED",
        [("Concept", "500.00"), ("Revisions", "300.00")],
        "800.00",
        "40.00",
        "840.00",
        paid="140.00",
        due="700.00",
    )
    invoice(
        "binding",
        "compact",
        "Reed Press",
        "0014",
        "2026-02-20",
        "GBP",
        [("Hard cover", "25.00"), ("Spine", "5.00")],
        "30.00",
        "6.00",
        "36.00",
    )
    invoice(
        "proofs",
        "compact",
        "Reed Press",
        "0015",
        "2026-02-22",
        "GBP",
        [("Proof", "10.00"), ("Proof", "10.00")],
        "20.00",
        "4.00",
        "24.00",
        quality="faint",
    )
    invoice(
        "maps",
        "landscape",
        "Atlas Cartography",
        "AT-8",
        "03/04/2026",
        "USD",
        [("Map set", "1,000.00"), ("Postage", "50.00")],
        "1,050.00",
        "52.50",
        "1,102.50",
    )
    invoice(
        "charts",
        "landscape",
        "Atlas Cartography",
        "AT-9",
        "04/05/2026",
        "USD",
        [("Nautical chart", "65.00")],
        "65.00",
        "3.25",
        "68.25",
        quality="skewed",
    )
    invoice(
        "rental",
        "sidebar",
        "Quartz Rentals",
        "Q-51",
        "18 April 2026",
        "AED",
        [("Lighting", "120.00"), ("Stands", "30.00")],
        "150.00",
        "7.50",
        "157.50",
        paid="50.00",
        due="107.50",
    )
    invoice(
        "delivery",
        "sidebar",
        "Quartz Rentals",
        "Q-52",
        "19 April 2026",
        "AED",
        [("Truck", "300.00")],
        "300.00",
        "15.00",
        "315.00",
        paid="315.00",
        due="0.00",
        quality="faint",
    )
    invoice(
        "seedlings",
        "receipt",
        "Grove Nursery",
        "GR-21",
        "2026-05-06",
        "EUR",
        [("Fern", "12.99"), ("Moss", "7.00")],
        "19.99",
        "0.00",
        "19.99",
    )
    invoice(
        "pots",
        "receipt",
        "Grove Nursery",
        "GR-22",
        "2026-05-07",
        "EUR",
        [("Clay pot", "14.50")],
        "14.50",
        "0.00",
        "14.50",
        quality="skewed",
    )
    invoice(
        "fabric",
        "split_header",
        "Weft Studio",
        "WS-33",
        "02/07/2026",
        "GBP",
        [("Linen", "180.00"), ("Thread", "20.00")],
        "200.00",
        "40.00",
        "240.00",
    )
    invoice(
        "sample",
        "split_header",
        "Weft Studio",
        "WS-34",
        "03/07/2026",
        "GBP",
        [("Sample card", "12.00")],
        "12.00",
        "2.40",
        "14.40",
        quality="faint",
    )
    invoice(
        "chairs",
        "summary_first",
        "Linen Workshop",
        "LN-11",
        "Aug 15, 2026",
        "USD",
        [("Chair", "240.00"), ("Chair", "240.00")],
        "480.00",
        "24.00",
        "504.00",
    )
    invoice(
        "stools",
        "summary_first",
        "Linen Workshop",
        "LN-12",
        "Aug 16, 2026",
        "USD",
        [("Oak stool", "100.00")],
        "100.00",
        "5.00",
        "105.00",
        quality="skewed",
    )
    invoice(
        "cable",
        "boxed",
        "Beacon Labs",
        "BL-201",
        "2026-09-09",
        "EUR",
        [("Extension", "95.00"), ("Return", "-5.00")],
        "90.00",
        "18.00",
        "108.00",
    )
    invoice(
        "sensors",
        "boxed",
        "Beacon Labs",
        "BL-202",
        "2026-09-10",
        "EUR",
        [("Humidity", "1,200.00"), ("Light", "800.00")],
        "2,000.00",
        "400.00",
        "2,400.00",
        quality="faint",
    )
    invoice(
        "frames",
        "letterhead",
        "Finch Mill",
        "FM-71",
        "2026-10-20",
        "CAD",
        [("Framing", "500.00")],
        "500.00",
        "25.00",
        "525.00",
    )
    invoice(
        "panel",
        "letterhead",
        "Finch Mill",
        "FM-72",
        "2026-10-21",
        "CAD",
        [("Panel", "90.00"), ("Finish", "20.00")],
        "110.00",
        "5.50",
        "115.50",
        quality="skewed",
    )


if __name__ == "__main__":
    generate()
