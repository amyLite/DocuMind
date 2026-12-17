"""Generate fictional deposit statements. Expectations live in a separate JSON file."""

from pathlib import Path

from reportlab.pdfgen.canvas import Canvas


def generate(name, pages, *, signed=False):
    pdf = Canvas(str(Path(__file__).with_name(name + ".pdf")), pagesize=(660, 800), invariant=1)
    pdf.setTitle("Synthetic bank statement")
    for index, entries in enumerate(pages, 1):
        pdf.setFillColorRGB(0.06, 0.28, 0.32)
        pdf.setFont("Helvetica-Bold", 19)
        pdf.drawString(30, 755, "Bank Statement")
        pdf.setFont("Helvetica", 11)
        pdf.drawString(30, 715, "Bank: Demo Coast Bank")
        pdf.drawString(30, 695, "Account number: 123456789012")
        pdf.drawString(30, 675, "Statement period: 2026-01-01 to 2026-01-31")
        pdf.drawString(445, 715, "Currency: AED")
        if index == 1:
            pdf.drawString(445, 695, "Opening balance: 2,000.00")
        pdf.setFillColorRGB(0.90, 0.96, 0.96)
        pdf.rect(25, 615, 610, 25, fill=1, stroke=0)
        pdf.setFillColorRGB(0.06, 0.28, 0.32)
        pdf.setFont("Helvetica-Bold", 10)
        text_cols = [
            (30, "Posting Date"),
            (112, "Value Date"),
            (190, "Description"),
            (320, "Reference"),
        ]
        numbers = [(520, "Amount")] if signed else [(440, "Debit"), (520, "Credit")]
        numbers.append((625, "Balance"))
        for x, label in text_cols:
            pdf.drawString(x, 624, label)
        for x, label in numbers:
            pdf.drawRightString(x, 624, label)
        pdf.setFont("Helvetica", 10)
        y = 588
        for row in entries:
            for (x, _), value in zip(text_cols, row[:4], strict=True):
                pdf.drawString(x, y, value)
            for (x, _), value in zip(numbers, row[4:], strict=True):
                pdf.drawRightString(x, y, value)
            y -= 26
        if index == len(pages):
            pdf.drawString(445, y - 20, "Closing balance: 1,899.50")
        pdf.drawString(30, 35, "Synthetic example")
        pdf.drawRightString(625, 35, f"Page {index} of {len(pages)}")
        pdf.showPage()
    pdf.save()


if __name__ == "__main__":
    purchase = ("2026-01-07", "2026-01-08", "Card purchase", "R10", "62.75", "")
    refund = ("2026-01-09", "2026-01-10", "Refund", "R11", "", "25.00", "1,899.50")
    generate(
        "statement",
        [
            [(*purchase, "1,937.25"), ("", "", "Balance carried forward", "", "", "", "1,937.25")],
            [
                ("", "", "Balance brought forward", "", "", "", "1,937.25"),
                (*purchase, "1,874.50"),
                refund,
                ("", "", "Online store", "", "", "", ""),
            ],
        ],
    )
    generate(
        "statement_reverse",
        [
            [
                ("2026-01-09", "2026-01-10", "Refund", "R11", "25.00 CR", "1,899.50"),
                ("2026-01-07", "2026-01-08", "Stationery", "R12", "(25.50)", "1,874.50"),
                ("2026-01-07", "2026-01-07", "Card purchase", "R10", "100.00 DR", "1,900.00"),
            ]
        ],
        signed=True,
    )
    generate("statement_gap", [[(*purchase, "1,937.25"), refund]])
