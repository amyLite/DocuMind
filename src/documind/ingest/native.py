"""Read selectable text without rasterizing PDF pages."""

import re
from collections.abc import Iterator
from io import BytesIO
from os import PathLike
from pathlib import Path

import pdfplumber
from pdfplumber.page import Page as PDFPage
from pdfplumber.utils.exceptions import MalformedPDFException, PdfminerException

from ..errors import DocumentLimitError, EngineUnavailableError, InvalidDocumentError
from ..schemas import Span


def read_pdf(source: str | PathLike[str] | bytes, max_bytes: int) -> bytes:
    if isinstance(source, bytes):
        data = source
    else:
        try:
            with Path(source).open("rb") as stream:
                data = stream.read(max_bytes + 1)
        except (OSError, ValueError, TypeError):
            raise InvalidDocumentError("Could not read the input file") from None
    if len(data) > max_bytes:
        raise DocumentLimitError("PDF exceeds the byte limit")
    if not data.startswith(b"%PDF-"):
        raise InvalidDocumentError("Expected a PDF document")
    return data


class NativePage:
    """Search the text layer and map only the matched value back to its glyphs."""

    def __init__(self, page: PDFPage) -> None:
        self._page = page
        self.number = page.page_number
        if page.width <= 0 or page.height <= 0:
            raise InvalidDocumentError("Invalid PDF page dimensions")
        self.text = page.extract_text()
        if not self.text.strip():
            raise EngineUnavailableError(
                f"Page {self.number} has no selectable text. OCR is unavailable."
            )

    def find(self, pattern: str, group: int = 1) -> Iterator[Span]:
        page = self._page
        left, top, _, _ = page.bbox
        for hit in page.search(
            re.compile(pattern, re.I | re.M | re.ASCII),
            main_group=group,
            return_groups=False,
            return_chars=False,
        ):
            box = (
                (hit["x0"] - left) / page.width,
                (hit["top"] - top) / page.height,
                (hit["x1"] - left) / page.width,
                (hit["bottom"] - top) / page.height,
            )
            try:
                yield Span(raw=hit["text"], page=self.number, bbox=box, source="native")
            except ValueError:
                raise InvalidDocumentError("Invalid PDF source geometry") from None


def native_pages(data: bytes, max_pages: int) -> Iterator[NativePage]:
    try:
        with pdfplumber.open(BytesIO(data), pages=list(range(1, max_pages + 2))) as pdf:
            if pdf.doc.encryption is not None:
                raise InvalidDocumentError("Encrypted PDFs are unsupported")
            if not pdf.pages:
                raise InvalidDocumentError("PDF has no pages")
            if len(pdf.pages) > max_pages:
                raise DocumentLimitError("PDF exceeds the page limit")
            for page in pdf.pages:
                try:
                    yield NativePage(page)
                finally:
                    page.close()
    except (PdfminerException, MalformedPDFException, ValueError, OverflowError, OSError):
        raise InvalidDocumentError("Cannot parse damaged or encrypted PDF") from None
