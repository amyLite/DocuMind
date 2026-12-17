"""Local SDK entry point for digital PDF invoices."""

from collections.abc import Iterator
from importlib.metadata import version
from os import PathLike
from time import perf_counter
from typing import Literal

from .errors import InvalidDocumentError
from .extract.invoice import extract_invoice
from .ingest.native import NativePage, native_pages, read_pdf
from .schemas import ScanResult
from .validate.invoice import validate_invoice


class DocumentScanner:
    """Extract labeled English invoices locally without invoking OCR or a network service."""

    def __init__(
        self, *, offline: bool = True, max_pages: int = 10, max_bytes: int = 15_000_000
    ) -> None:
        if offline is not True:
            raise ValueError("Only offline processing is supported")
        if type(max_pages) is not int or not 1 <= max_pages <= 10:
            raise ValueError("max_pages must be between 1 and 10")
        if type(max_bytes) is not int or max_bytes <= 0:
            raise ValueError("max_bytes must be positive")
        self.max_pages = max_pages
        self.max_bytes = max_bytes

    def scan(
        self,
        source: str | PathLike[str] | bytes,
        *,
        document_type: Literal["auto", "invoice", "bank_statement"] = "auto",
        locale: str | None = None,
    ) -> ScanResult:
        """Read a path or PDF bytes. Completed scans always require review in M1."""
        if document_type not in ("auto", "invoice"):
            raise InvalidDocumentError("Only digital PDF invoices are supported")
        if locale not in (None, "en-US", "en-GB"):
            raise ValueError("Supported date locales are en-US and en-GB")
        started = perf_counter()
        data = read_pdf(source, self.max_bytes)
        loaded = perf_counter()
        native_seconds = 0.0

        def timed_pages() -> Iterator[NativePage]:
            # Time only advances of the lazy iterator. Parsing a page and reading
            # its text happen on next(), while label searches run during yield.
            nonlocal native_seconds
            before = perf_counter()
            for page in native_pages(data, self.max_pages):
                native_seconds += perf_counter() - before
                yield page
                before = perf_counter()
            native_seconds += perf_counter() - before

        pages, fields = extract_invoice(timed_pages(), locale)
        extracted = perf_counter()
        checks, reasons = validate_invoice(fields)
        validated = perf_counter()
        result = ScanResult(
            document_type="invoice",
            pages=pages,
            fields=fields,
            checks=checks,
            review_reasons=reasons,
            engine_versions={"pdfplumber": version("pdfplumber")},
            timings_ms={
                "read": (loaded - started) * 1000,
                "native": native_seconds * 1000,
                "extract": (extracted - loaded - native_seconds) * 1000,
                "validate": (validated - extracted) * 1000,
            },
        )
        result.timings_ms["total"] = (perf_counter() - started) * 1000
        return result
