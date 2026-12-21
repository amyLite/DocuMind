"""Synthetic documents only. No dependency on scoring, annotations or SDK code."""

from io import BytesIO

from reportlab.pdfgen.canvas import Canvas


def invoice(
    *,
    clean: bool = False,
    alternate: bool = False,
    missing: bool = False,
    collision: bool = False,
    omit: str = "",
    replace: tuple[str, str] = ("", ""),
    wording: tuple[tuple[str, str], ...] = (),
) -> bytes:
    out = BytesIO()
    pdf = Canvas(out, pagesize=(960, 820), invariant=True)

    def rewrite(value: str) -> str:
        for before, after in wording:
            value = value.replace(before, after)
        return value.replace(*replace)

    def line(y: int, *cells: str) -> None:
        pdf.setFont("Helvetica", 10)
        for i, value in enumerate(cells):
            x = 28 + (i * 900 // len(cells))
            pdf.drawString(x, y, rewrite(value))

    def grid(title: str, header: str, rows: list[str]) -> None:
        line(780, title)
        for n, row in enumerate([header, *rows]):
            parts = row.split("|")
            if alternate:
                parts = parts[1:] + parts[:1]
            line(725 - n * 30, *parts)

    def summary() -> None:
        line(770, "Commercial Invoice / QA-830")
        line(730, "Supplier: Example Transit Ltd")
        line(695, "Issued on: 2026-02-17")
        line(660, "Pay by: 2026-03-17")
        line(625, "All charges in USD")
        figures = (
            ("390", "325", "15", "730", "0", "730", "30", "700")
            if clean
            else ("429", "345", "48", "822", "0", "822", "20", "804")
        )
        for i, (label, amount) in enumerate(
            zip(
                (
                    "Freight carried",
                    "Services carried",
                    "Adjustments carried",
                    "Subtotal",
                    "Tax",
                    "Gross payable",
                    "Deposit applied",
                    "Outstanding balance",
                ),
                figures,
                strict=True,
            )
        ):
            line(550 - 38 * i, label, amount + ".00")

    def register() -> None:
        grid(
            "Accepted work register",
            "Lot|Zone|Bill kg|Accepted pcs|Elapsed h|Approved h|Period",
            ["AB-10|N|120|4|6|2|Jan", "BC-20|S|20|6|30|2|Jan"]
            + (["AB10|N|100|2|9|4|Jan"] if collision else []),
        )

    def matrix() -> None:
        grid(
            "Transport charges",
            "Lot|Period|Freight|Fuel|Handling|Screening|Line total",
            ["AB10|Jan|220.00|60.00|12.00|20.00|312.00", "BC20|Jan|40.00|15.00|18.00|5.00|78.00"]
            if clean
            else [
                "AB10|Jan|240.00|70.00|15.00|24.00|349.00",
                "BC20|Jan|35.00|20.00|21.00|4.00|80.00",
            ],
        )

    def services() -> None:
        entries = [
            ("AB10", "Storage", "block", 1 if clean else 2, 45),
            ("BC20", "Storage", "block", 3 if clean else 1, 45),
            ("AB10", "Labour", "h", 2 if clean else 3, 20),
            ("BC20", "Labour", "h", 2 if clean else 1, 20),
            ("AB10", "Filing", "each", 1, 10),
            ("AB-10", "Filing", "each", 0 if clean else 1, 10),
            ("AB10", "Retrieval", "each", 0 if clean else 1, 5),
            ("AB10", "Hire", "block", 1 if clean else 2, 45),
            ("BC20", "Filing", "each", 1, 10),
        ]
        grid(
            "Work orders",
            "Line ID|Lot|Period|Service|Qty|Unit|Rate|Amount",
            [
                f"W{i}|{lot}|Jan|{service}|{qty}|{unit}|{price}.00|{price * qty}.00"
                for i, (lot, service, unit, qty, price) in enumerate(entries, 1)
            ],
        )

    def journal() -> None:
        amounts = [25, -10, 0, -6, 6] if clean else [30, 10, 8, -4, 4]
        grid(
            "Adjustments",
            "Line ID|Adjustment|Original|Currency|Amount",
            [
                f"J{i}|{kind}|{amount}.00|{currency}|{amounts[i - 1]}.00"
                for i, (kind, amount, currency) in enumerate(
                    [
                        ("Conversion", 20, "EUR"),
                        ("Credit", 10, "USD"),
                        ("Reversal", 8, "USD"),
                        ("Discount", 60, "USD"),
                        ("Debit", 6, "USD"),
                    ],
                    1,
                )
            ],
        )

    def terms() -> None:
        line(780, "Contract rates")
        if missing:
            line(735, "See separate agreement.")
            return
        for i, (label, clause) in enumerate(
            (
                ("Freight", "First 100 kg at 2.00/kg, then 1.00/kg progressive."),
                ("Fuel", "Zone N 0.50/kg, zone S 0.75/kg."),
                ("Handling", "3.00 per accepted piece."),
                ("Screening", "0.20/kg, minimum 5.00, maximum 20.00."),
                ("Storage", "4 h free, 45.00 per started 4 h, maximum 3 blocks."),
                ("Hire", "4 h free, 45.00 per started 4 h, maximum 3 blocks."),
                ("Labour", "20.00 per approved hour, maximum 5 h."),
                ("Filing", "10.00 once per lot and period, includes retrieval."),
                ("Exchange", "1 EUR = 1.25 USD."),
                (
                    "Journal",
                    "Credits subtract, debits add, reversals void, discount 10% of original.",
                ),
                ("Deposit", "Apply 30.00 USD once."),
            )
        ):
            pdf.setFont("Helvetica", 10)
            pdf.drawString(28, 730 - i * 40, label)
            pdf.drawString(200, 730 - i * 40, rewrite(clause))

    order = (
        (journal, services, terms, summary, matrix, register)
        if alternate
        else (summary, register, matrix, services, journal, terms)
    )
    if alternate and replace == ("", ""):
        replace = ("Lot", "Batch ref")
    for draw in order:
        if draw.__name__ != omit:
            draw()
            pdf.showPage()
    pdf.save()
    return out.getvalue()


def purchases(*, hire: bool, whole: bool = False, replace: tuple[str, str] = ("", "")) -> bytes:
    """A single equipment or goods service, without a transport matrix."""
    out = BytesIO()
    pdf = Canvas(out, pagesize=(900, 800), invariant=True)

    def row(y: int, *values: str) -> None:
        pdf.setFont("Helvetica", 9)
        for j, v in enumerate(values):
            pdf.drawString(25 + j * 105, y, v.replace(*replace))

    row(765, "Invoice / ORD-495")
    row(730, "Supplier: Example Equipment")
    row(700, "Issue date: 2026-03-09")
    row(670, "All charges in USD")
    row(620, "Lot", "Period", "Elapsed h", "Accepted pcs")
    row(590, "AX-51", "Mar", "5", "12")
    row(565, "AX-52", "Mar", "4", "10")
    row(510, "Line ID", "Lot", "Period", "Service", "Qty", "Unit", "Rate", "Amount")
    if hire:
        row(480, "K1", "AX51", "Mar", "Hire", "2", "block", "45.00", "90.00")
        row(450, "K2", "AX52", "Mar", "Hire", "0", "block", "45.00", "0.00")
    else:
        row(480, "K1", "AX51", "Mar", "Purchase", "12", "pc", "3.00", "36.00")
        row(450, "K2", "AX52", "Mar", "Purchase", "10", "pc", "3.00", "30.00")
    row(390, "Subtotal", "90.00" if hire else "66.00")
    row(360, "Tax", "0.00")
    row(330, "Invoice total", "90.00" if hire else "66.00")
    row(270, "Contract rates")
    if hire:
        row(225, "Hire", "4 h free, 45.00 per started 4 h, maximum 3 blocks.")
    else:
        row(
            225,
            "Purchase",
            "First 10 pc at 3.00/pc, then 2.00/pc "
            + ("whole quantity." if whole else "progressive."),
        )
    pdf.save()
    return out.getvalue()
