"""Fictional test pages, never real documents. No scanner or answer imports."""

from io import BytesIO

from reportlab.pdfgen.canvas import Canvas


def passport(
    *,
    alternate: bool = False,
    number: str | None = None,
    upper: str | None = None,
    lower: str | None = None,
    repeat: bool = False,
    duplicate: bool = False,
    visual: bool = True,
    title: str = "PASSPORT",
    extra_pages: tuple[str, ...] = (),
) -> bytes:
    buf = BytesIO()
    c = Canvas(buf, pagesize=(600, 410), invariant=True)
    for _ in range(2 if repeat else 1):
        c.setFont("Helvetica-Bold", 16)
        c.drawString(26, 380, title)
        c.drawRightString(570, 380, "FICTIONAL SAMPLE")
        if visual:
            rows = [
                ("Passport No.", number or ("A76543210" if alternate else "0001234AB")),
                ("Surname", "LANE" if alternate else "RIVER"),
                ("Given names", "MILO" if alternate else "NORA MAE"),
                ("Date of birth", "21 MAR 1982" if alternate else "12 MAY 1990"),
                ("Sex", "M" if alternate else "F"),
                ("Nationality", "UTO"),
                ("Country code", "UTO"),
                ("Date of issue", "01 APR 2021" if alternate else "05 SEP 2022"),
                ("Date of expiry", "01 APR 2031" if alternate else "05 SEP 2032"),
                ("Place of birth", "COVE"),
                ("Authority", "TEST OFFICE"),
            ]
            if alternate:
                for i, (k, v) in enumerate(reversed(rows)):
                    x, y = 30 + 285 * (i % 2), 341 - 44 * (i // 2)
                    c.setFont("Helvetica", 11)
                    c.drawString(x, y, k)
                    c.setFont("Helvetica-Bold", 13)
                    c.drawString(x, y - 17, v)
            else:
                c.setFont("Helvetica", 13)
                for i, (k, v) in enumerate(rows):
                    c.drawString(30, 348 - i * 24, k + ": " + v)
        c.setFont("Courier", 19)
        first = (
            upper
            if upper is not None
            else ("P<UTOLANE<<MILO" if alternate else "P<UTORIVER<<NORA<MAE").ljust(44, "<")
        )
        last = (
            lower
            if lower is not None
            else (
                "A765432104UTO8203210M3104013<<<<<<<<<<<<<<06"
                if alternate
                else "0001234AB5UTO9005123F3209055<<<<<<<<<<<<<<02"
            )
        )
        c.drawString(30, 54, first)
        c.drawString(30, 26, last)
        if duplicate:
            c.drawString(30, 81, first)
        c.showPage()
    for body in extra_pages:
        c.setFont("Helvetica", 13)
        for i, line in enumerate(body.splitlines()):
            c.drawString(30, 350 - i * 24, line)
        c.showPage()
    c.save()
    return buf.getvalue()


def image_sample(*, alternate: bool = False, variant: str = "png") -> bytes:
    """Render simulated captures at fixed resolution without using DocuMind."""
    import pypdfium2 as pdfium  # type: ignore[import-untyped]
    from PIL import Image, ImageDraw, ImageFilter
    from reportlab.lib.utils import ImageReader

    with pdfium.PdfDocument(passport(alternate=alternate)) as pdf:
        image = pdf[0].render(scale=2).to_pil().convert("RGB")
    out = BytesIO()
    if variant == "scan":
        page = Canvas(out, pagesize=(600, 410), invariant=True)
        page.drawImage(ImageReader(image), 0, 0, width=600, height=410)
        page.save()
        return out.getvalue()
    if variant == "rotated":
        image = image.transpose(Image.Transpose.ROTATE_90)
    if variant == "skew":
        image = image.rotate(3, expand=True, fillcolor="white", resample=Image.Resampling.BICUBIC)
    if variant == "blur":
        image = image.filter(ImageFilter.GaussianBlur(2))
    if variant == "glare":
        ImageDraw.Draw(image).ellipse((300, 605, 720, 785), fill="white")
    if variant == "cropped":
        image = image.crop((0, 0, 1200, 716))
    image.save(out, "JPEG" if variant == "jpeg" else "PNG", quality=92)
    return out.getvalue()
