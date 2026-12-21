"""Public DocuMind SDK contracts."""

from .errors import (
    DocumentLimitError,
    DocuMindError,
    EngineUnavailableError,
    InvalidDocumentError,
)
from .ocr import rapidocr_ready
from .review import Edit, Review, ReviewSession, review_document, review_invoice
from .scanner import DocumentScanner
from .schemas import (
    SCHEMA_VERSION,
    BoundingBox,
    Calculation,
    CellRef,
    Check,
    Coverage,
    Field,
    Page,
    ScanResult,
    Span,
    Table,
    TableLink,
)

__all__ = [
    "SCHEMA_VERSION",
    "BoundingBox",
    "Calculation",
    "CellRef",
    "Coverage",
    "Table",
    "TableLink",
    "Check",
    "DocuMindError",
    "DocumentLimitError",
    "DocumentScanner",
    "Edit",
    "EngineUnavailableError",
    "Review",
    "ReviewSession",
    "rapidocr_ready",
    "review_document",
    "review_invoice",
    "Field",
    "InvalidDocumentError",
    "Page",
    "ScanResult",
    "Span",
]
