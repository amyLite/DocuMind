"""Scanner interface for SDK callers. Concrete extraction starts in M1."""

from os import PathLike
from typing import Literal, Protocol

from .schemas import ScanResult


class DocumentScanner(Protocol):
    """Contract for a local document scanner."""

    def scan(
        self,
        source: str | PathLike[str] | bytes,
        *,
        document_type: Literal["auto", "invoice", "bank_statement"] = "auto",
        locale: str | None = None,
    ) -> ScanResult:
        """Return a completed result or raise a DocuMindError."""
        ...
