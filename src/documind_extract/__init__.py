"""Public DocuMind SDK contracts."""

from .errors import (
    DocumentLimitError,
    DocuMindError,
    EngineUnavailableError,
    InvalidDocumentError,
)
from .ocr import rapidocr_ready
from .review import Edit, Review, review_document, review_invoice
from .scanner import DocumentScanner
from .schemas import SCHEMA_VERSION, BoundingBox, Calculation, Check, Field, Page, ScanResult, Span

__all__ = [
    "SCHEMA_VERSION",
    "BoundingBox",
    "Calculation",
    "Check",
    "DocuMindError",
    "DocumentLimitError",
    "DocumentScanner",
    "Edit",
    "EngineUnavailableError",
    "Review",
    "rapidocr_ready",
    "review_document",
    "review_invoice",
    "Field",
    "InvalidDocumentError",
    "Page",
    "ScanResult",
    "Span",
]
