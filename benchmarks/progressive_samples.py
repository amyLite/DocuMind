"""Synthetic product rows across industries. No scanner or answer key imports."""

from decimal import Decimal
from io import BytesIO

from reportlab.pdfgen.canvas import Canvas


def invoice(
    *,
    clean: bool = False,
    basis: str = "Charge detail",
    reverse: bool = False,
    clauses: tuple[str, ...] = (),
    entries: tuple[tuple[str, str, str, str], ...] = (),
) -> bytes:
    out = BytesIO()
    page = Canvas(out, pagesize=(640, 840), invariant=True)
    page.setFont("Helvetica", 11)
    for i, header in enumerate(
        (
            "INVOICE",
            "Supplier: Synthetic Services LLC",
            "Invoice number: MOCK-33",
            "Issue date: 2026-11-12",
            "Currency: USD",
        )
    ):
        page.drawString(35, 800 - i * 23, header)
    data = entries or (
        ("L1", "Illustration", "3 hours × 80.00", "240.00" if clean else "260.00"),
        ("L2", "Lab tests", "4 tests @ 35.00", "140.00"),
        ("L3", "Machine hire", "2.5 days x 50.00", "125.00" if clean else "120.00"),
        ("L4", "Copying", "60 units at 0.50", "30.00"),
    )
    for i, row in enumerate((("ID", "Service", basis, "Amount"), *data)):
        for x, v in zip((35, 188, 341, 515), row[::-1] if reverse else row, strict=True):
            page.drawString(x, 642 - i * 28, v)

    total = sum(Decimal(r[-1]) for r in data)
    for i, (label, value) in enumerate(
        (("Subtotal", total), ("Tax", Decimal(0)), ("Invoice total", total))
    ):
        page.drawString(35, 465 - i * 23, label)
        page.drawString(515, 465 - i * 23, f"{value:.2f}")
    if clauses:
        page.drawString(35, 365, "Commercial agreement")
        for i, clause in enumerate(clauses):
            page.drawString(35, 340 - i * 24, clause)
    page.save()
    return out.getvalue()


TERMS = (
    "A1 Delivery Below 35 km charge 4.00/km. From 35 km charge 3.00/km for the whole distance.",
    "A2 Rental Until Jan 4 use 7.00/day. From Jan 5 use 9.00/day.",
    "A3 Parking First 2 hours free. Each started hour costs 3.00.",
    "A4 Processing Charge 4.00 per item. Minimum 20.00 and maximum 100.00 per order.",
    "A5 Packaging One box fee per order includes all wrapping.",
    "A6 Support Assistance 50.00/hour, up to 4 hours per order. Materials 1.00 each.",
    "A7 Payment Deduct the full deposit. No other fees.",
)


def rollup(
    *,
    clean: bool = False,
    duplicate: bool = False,
    currency: str = "USD",
    wrong_title: bool = False,
) -> bytes:
    out = BytesIO()
    page = Canvas(out, pagesize=(640, 840), invariant=True)

    def line(y: int, *parts: str) -> None:
        for i, v in enumerate(parts):
            page.drawString(34 + i * 570 / len(parts), y, v)

    for n, (title, total) in enumerate((("Materials", "120.00"), ("Repairs", "210.00")), 1):
        page.setFont("Helvetica", 11)
        line(786, "Invoice")
        if n == 1:
            line(754, "Invoice number: EX-222")
            line(728, "Supplier: Synthetic Ltd")
            line(702, "Currency: USD")
            line(676, "Issue date: 2026-10-16")
        line(604, "Description", "Quantity", "Rate", "Amount")
        line(576, "Setup", "1", "60.00", "60.00")
        line(548, title, "1", "60.00" if n == 1 else "150.00", "60.00" if n == 1 else "150.00")
        line(494, f"Section {n}", "/", title, "USD", total)
        page.showPage()
    page.setFont("Helvetica", 11)
    line(778, "Statement of charges")
    line(686, "ID", currency, "Category", "Reference")
    line(
        662,
        "K1",
        "120.00" if clean else "135.00",
        "Other" if wrong_title else "Materials",
        "Page 1",
    )
    line(638, "K2", "210.00", "Repairs", "Page 2")
    if duplicate:
        line(614, "K3", "135.00", "Materials", "Page 1")
    page.save()
    return out.getvalue()
