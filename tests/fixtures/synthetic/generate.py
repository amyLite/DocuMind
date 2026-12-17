"""Rebuild only the synthetic PDFs. The JSON annotations are maintained by hand."""

from pathlib import Path

from reportlab.lib.colors import HexColor
from reportlab.pdfgen.canvas import Canvas

ROOT = Path(__file__).parent
INK = HexColor("#172E45")
TEAL = HexColor("#006D64")


def start(name: str, title: str) -> Canvas:
    pdf = Canvas(str(ROOT / f"{name}.pdf"), pagesize=(600, 800), invariant=True)
    pdf.setTitle(f"Synthetic invoice | {name}")
    heading(pdf, title)
    return pdf


def heading(pdf: Canvas, title: str) -> None:
    pdf.setFillColor(INK)
    pdf.rect(0, 690, 600, 110, fill=1, stroke=0)
    pdf.setFillColorRGB(1, 1, 1)
    pdf.setFont("Helvetica-Bold", 27)
    pdf.drawString(50, 735, title)
    pdf.setFont("Helvetica", 10)
    pdf.drawRightString(550, 738, "SYNTHETIC SAMPLE")
    pdf.setFillColor(TEAL)
    pdf.drawString(50, 40, "For software testing only")
    pdf.drawRightString(550, 40, f"Page {pdf.getPageNumber()}")


def row(pdf: Canvas, y: int, label: str, value: str, *, highlight: bool = False) -> None:
    if highlight:
        pdf.setFillColor(HexColor("#DDF4ED"))
        pdf.rect(40, y - 12, 520, 38, fill=1, stroke=0)
    pdf.setFillColor(TEAL if highlight else INK)
    pdf.setFont("Helvetica-Bold" if highlight else "Helvetica", 12)
    pdf.drawString(50, y, label)
    pdf.drawRightString(550, y, value)


def generate() -> None:
    pdf = start("clean", "INVOICE")
    row(pdf, 630, "Supplier:", "Cedar Paper Studio")
    row(pdf, 590, "Invoice number:", "CP-0017")
    row(pdf, 550, "Invoice date:", "2026-03-12")
    row(pdf, 510, "Currency:", "USD")
    row(pdf, 470, "Bill to:", "Sample Customer")
    row(pdf, 350, "Subtotal", "240.00")
    row(pdf, 310, "Tax", "12.00")
    row(pdf, 250, "Grand total", "USD 252.00", highlight=True)
    pdf.save()

    pdf = start("paid", "Tax Invoice")
    row(pdf, 610, "Invoice #", "LW-802")
    row(pdf, 570, "Vendor", "Lighthouse Works")
    row(pdf, 530, "Issue date", "15 Apr 2026")
    row(pdf, 490, "PO number", "PO-619")
    row(pdf, 450, "Due date", "15 May 2026")
    row(pdf, 310, "Description", "Design services")
    pdf.showPage()
    heading(pdf, "Payment summary")
    row(pdf, 610, "Net", "AED 1,000.00")
    row(pdf, 570, "VAT (5%)", "AED 50.00")
    row(pdf, 510, "Total incl. VAT", "AED 1,050.00", highlight=True)
    row(pdf, 450, "Amount paid", "AED 200.00")
    row(pdf, 390, "Balance due", "AED 850.00")
    pdf.save()

    pdf = start("conflict", "Invoice")
    row(pdf, 630, "From:", "Juniper Office Supply")
    row(pdf, 590, "Invoice No.", "JOS-93")
    row(pdf, 550, "Date issued:", "May 1, 2026")
    row(pdf, 510, "Invoice currency:", "AED")
    row(pdf, 380, "Net amount:", "1,000.00")
    row(pdf, 340, "VAT:", "50.00")
    row(pdf, 280, "Gross total:", "1,850.00 AED", highlight=True)
    pdf.save()


if __name__ == "__main__":
    generate()
