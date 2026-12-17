"""Public DocuMind SDK contracts."""

from .errors import (
    DocumentLimitError,
    DocuMindError,
    EngineUnavailableError,
    InvalidDocumentError,
)
from .scanner import DocumentScanner
from .schemas import SCHEMA_VERSION, BoundingBox, Check, Field, Page, ScanResult, Span

__all__ = [
    "SCHEMA_VERSION",
    "BoundingBox",
    "Check",
    "DocuMindError",
    "DocumentLimitError",
    "DocumentScanner",
    "EngineUnavailableError",
    "Field",
    "InvalidDocumentError",
    "Page",
    "ScanResult",
    "Span",
]
