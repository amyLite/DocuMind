"""Read selectable text without rasterizing PDF pages."""

import re
from collections.abc import Iterator
from io import BytesIO
from os import PathLike
from pathlib import Path
from typing import Literal

import pdfplumber
from pdfplumber.page import Page as PDFPage
from pdfplumber.utils.exceptions import MalformedPDFException, PdfminerException
from pdfplumber.utils.text import WordExtractor

from ..errors import DocumentLimitError, InvalidDocumentError
from ..schemas import Coordinates, Span
from .geometry import Token


def read_document(source: str | PathLike[str] | bytes, max_bytes: int) -> bytes:
    if isinstance(source, bytes):
        data = source
    else:
        try:
            with Path(source).open("rb") as stream:
                data = stream.read(max_bytes + 1)
        except (OSError, ValueError, TypeError):
            raise InvalidDocumentError("Could not read the input file") from None
    if len(data) > max_bytes:
        raise DocumentLimitError("File exceeds the byte limit")
    if not data.startswith((b"%PDF-", b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")):
        raise InvalidDocumentError("Expected a PDF, PNG or JPEG document")
    return data


class NativePage:
    """Search the text layer and map only the matched value back to its glyphs."""

    def __init__(self, page: PDFPage) -> None:
        # Overprinted or duplicated glyphs can turn "Invoice" into "IInnvvooiiccee".
        chars = page.chars
        if chars and len({(c["text"], c["x0"], c["top"]) for c in chars}) < len(chars):
            page = page.dedupe_chars(tolerance=0.25, extra_attrs=())
        self._page = page
        self.number = page.page_number
        if page.width <= 0 or page.height <= 0:
            raise InvalidDocumentError("Invalid PDF page dimensions")
        self.method: Literal["native", "ocr", "mixed"] = "native"
        # WordMap owns both the word boundaries and the glyphs required by search.
        # Build it once instead of regrouping every character for table extraction.
        self._words = WordExtractor().extract_wordmap(page.chars)
        self._textmap = self._words.to_textmap(presorted=True, layout_bbox=page.bbox)
        self.text = self._textmap.as_string
        self.suspect = bool(self.text.strip()) and (
            self.text.count("(cid:") * 8 > len(self.text)
            or self.text.count("\ufffd") * 5 > len(self.text)
            or not any(
                c["x0"] < c["x1"]
                and c["top"] < c["bottom"]
                and page.bbox[0] <= c["x0"] < page.bbox[2]
                and page.bbox[1] <= c["top"] < page.bbox[3]
                for c in chars
            )
        )
        # A large raster region can contain the entire body below a digital header.
        images = [
            img
            for img in page.images
            if img["width"] * img["height"] >= 0.15 * page.width * page.height
            or (img["width"] >= 0.55 * page.width and img["height"] >= 0.07 * page.height)
        ]
        self.body_region: Coordinates | None = None
        if images:
            left, top, _, _ = page.bbox
            x0 = max(0.0, (min(img["x0"] for img in images) - left) / page.width)
            y0 = max(0.0, (min(img["top"] for img in images) - top) / page.height)
            x1 = min(1.0, (max(img["x1"] for img in images) - left) / page.width)
            y1 = min(1.0, (max(img["bottom"] for img in images) - top) / page.height)
            if x0 < x1 and y0 < y1:
                self.body_region = (x0, y0, x1, y1)

    def table_words(self) -> Iterator[Token]:
        page = self._page
        left, top, _, _ = page.bbox
        for word, _ in self._words.tuples:
            box = (
                max(0.0, (word["x0"] - left) / page.width),
                max(0.0, (word["top"] - top) / page.height),
                min(1.0, (word["x1"] - left) / page.width),
                min(1.0, (word["bottom"] - top) / page.height),
            )
            if box[0] < box[2] and box[1] < box[3] and word["text"].strip():
                yield Token(
                    Span(raw=word["text"], page=self.number, bbox=box, source="native"), box
                )

    def find(self, pattern: str, group: int = 1) -> Iterator[Span]:
        page = self._page
        left, top, _, _ = page.bbox
        for hit in self._textmap.search(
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
