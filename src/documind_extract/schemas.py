"""Versioned, evidence-backed results shared by all DocuMind clients."""

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    PositiveInt,
    ValidationInfo,
    field_validator,
    model_validator,
)
from pydantic import Field as SchemaField

SCHEMA_VERSION: Literal["1.0"] = "1.0"
DocumentKind = Literal["invoice", "bank_statement", "passport"]
DocumentType = Literal[DocumentKind, "unknown"]
ScanMode = Literal[DocumentKind, "auto"]
DOCUMENT_TYPES: tuple[DocumentKind, ...] = ("invoice", "bank_statement", "passport")
EXTENDED_SCHEMA_VERSION: Literal["1.1"] = "1.1"
UnitInterval = Annotated[float, SchemaField(ge=0, le=1)]
Coordinates = tuple[UnitInterval, UnitInterval, UnitInterval, UnitInterval]
NonEmpty = Annotated[str, SchemaField(min_length=1, pattern=r"\S")]


def _ordered_box(box: Coordinates) -> Coordinates:
    left, top, right, bottom = box
    if left >= right or top >= bottom:
        raise ValueError("Evidence boxes must have positive width and height")
    return box


BoundingBox = Annotated[Coordinates, AfterValidator(_ordered_box)]


class _Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True, frozen=True)


class Page(_Contract):
    """One-based page number and processing method for the displayed upright page."""

    number: PositiveInt
    method: Literal["native", "ocr", "mixed"]


class Span(_Contract):
    """An original observation, with coordinates normalized to the upright page."""

    raw: NonEmpty
    page: PositiveInt
    bbox: BoundingBox
    source: Literal["native", "ocr"]


class Field(Span):
    """A primary observation and its normalization. Null means unresolved."""

    kind: Literal["text", "money", "date"] = "text"
    value: str | Decimal | date | None
    currency: Annotated[str, SchemaField(pattern="^[A-Z]{3}$")] | None = None
    confidence: UnitInterval | None = None
    additional_spans: tuple[Span, ...] = ()
    candidates: tuple[Span, ...] = ()

    @field_validator("value", mode="before")
    @classmethod
    def normalize_value(cls, value: object, info: ValidationInfo) -> object:
        # JSON encodes text, decimals and dates as strings. Restore the declared type.
        if value is None:
            return None
        kind = info.data.get("kind")
        if kind == "money":
            if isinstance(value, str):
                try:
                    value = Decimal(value)
                except InvalidOperation as exc:
                    raise ValueError("Invalid monetary amount") from exc
            if not isinstance(value, Decimal) or not value.is_finite():
                raise ValueError("Money requires a finite Decimal or decimal string")
        elif kind == "date":
            if isinstance(value, str):
                parsed = date.fromisoformat(value)
                if parsed.isoformat() != value:
                    raise ValueError("Expected YYYY-MM-DD")
                return parsed
            if type(value) is not date:
                raise ValueError("Expected a date")
        elif not isinstance(value, str) or not value.strip():
            raise ValueError("Expected nonempty text")
        return value


DecimalString = Annotated[str, SchemaField(pattern=r"^-?[0-9]+(?:\.[0-9]+)?$")]


class Calculation(_Contract):
    """Derived values for a failed check, kept separate from document evidence."""

    expected: DecimalString
    difference: DecimalString  # Expected minus the value under review.
    basis: NonEmpty


class Check(_Contract):
    """A reconciliation or validation outcome. Missing evidence yields unknown."""

    id: NonEmpty
    outcome: Literal["pass", "fail", "unknown"]
    calculation: Calculation | None = None


class Table(_Contract):
    """Ordered source cells. A missing cell stays null, even with duplicate headings."""

    page: PositiveInt
    headers: tuple[Span, ...] = SchemaField(min_length=2, max_length=64)
    rows: tuple[tuple[Span | None, ...], ...] = SchemaField(min_length=1, max_length=1000)
    role: Literal["reference", "summary", "charges", "unclassified"] = "unclassified"

    @model_validator(mode="after")
    def rectangular(self) -> Self:
        for row in (self.headers, *self.rows):
            if len(row) != len(self.headers) or any(c and c.page != self.page for c in row):
                raise ValueError("Table cells must match the header width and page")
        return self


class CellRef(_Contract):
    """Zero-based position within the ordered tables of a scan."""

    table: int = SchemaField(ge=0)
    row: int = SchemaField(ge=0)
    column: int = SchemaField(ge=0)


class TableLink(_Contract):
    source: CellRef
    target: CellRef


class Coverage(_Contract):
    """Coverage counts are about extracted evidence, never a confidence score."""

    charge_rows: int = SchemaField(ge=0)
    checked_rows: int = SchemaField(ge=0)
    unresolved_checks: int = SchemaField(ge=0)
    unclassified_tables: int = SchemaField(ge=0)
    gaps: tuple[NonEmpty, ...] = ()


class StorageProposal(_Contract):
    """Untrusted local interpretation of terms_storage. Recheck the source on every review."""

    free_days: Annotated[str, SchemaField(pattern=r"^[0-9]{1,3}$")]
    daily_rate: DecimalString
    cap: DecimalString


class ScanResult(_Contract):
    """Completed extraction. Missing fields use null instead of fabricated evidence."""

    schema_version: Literal["1.0", "1.1"] = SCHEMA_VERSION
    document_type: DocumentType
    status: Literal["review", "accepted"] = "review"
    review_reasons: tuple[NonEmpty, ...] = ("uncalibrated_policy",)
    pages: tuple[Page, ...] = SchemaField(min_length=1)
    fields: dict[NonEmpty, Field | None]
    line_items: tuple[dict[NonEmpty, Field | None], ...] = ()
    transactions: tuple[dict[NonEmpty, Field | None], ...] = ()
    tables: tuple[Table, ...] = ()
    links: tuple[TableLink, ...] = ()
    storage_proposal: StorageProposal | None = None
    coverage: Coverage | None = None
    checks: tuple[Check, ...] = ()
    warnings: tuple[NonEmpty, ...] = ()
    engine_versions: dict[NonEmpty, NonEmpty] = SchemaField(default_factory=dict)
    timings_ms: dict[NonEmpty, Annotated[float, SchemaField(ge=0)]] = SchemaField(
        default_factory=dict
    )

    @model_validator(mode="after")
    def validate_result(self) -> Self:
        if self.status == "review" and not self.review_reasons:
            raise ValueError("Review requires a reason")
        if self.status == "accepted" and (
            self.review_reasons
            or not self.fields
            or self.document_type == "unknown"
            or any(check.outcome != "pass" for check in self.checks)
        ):
            raise ValueError("Cannot accept unresolved results")

        if self.document_type == "passport" and (
            self.schema_version != EXTENDED_SCHEMA_VERSION
            or tuple(page.number for page in self.pages) not in ((1,), (1, 2))
            or self.status != "review"
            or self.transactions
            or self.line_items
            or self.tables
            or self.coverage
            or self.storage_proposal
        ):
            raise ValueError(
                "A passport requires an identity page, optional back, review and schema 1.1"
            )
        if self.document_type == "passport":
            from .extract.passport.supplement import BACK_FIELDS

            if len(self.pages) == 2 and not self.fields.get("back_passport_number"):
                raise ValueError("A passport back requires matching number evidence")
            for key, observation in self.fields.items():
                if observation and any(
                    span.page != (2 if key in BACK_FIELDS else 1)
                    for span in (
                        observation,
                        *observation.additional_spans,
                        *observation.candidates,
                    )
                ):
                    raise ValueError("Passport evidence is on the wrong page")
        methods = {page.number: page.method for page in self.pages}
        if len(methods) != len(self.pages):
            raise ValueError("Page numbers must be unique")
        for table in self.tables:
            for cells in (table.headers, *table.rows):
                if any(c and methods.get(c.page) not in ("mixed", c.source) for c in cells):
                    raise ValueError("Table evidence must match a recorded page and method")
        for link in self.links:
            for ref in (link.source, link.target):
                try:
                    if not self.tables[ref.table].rows[ref.row][ref.column]:
                        raise ValueError("Link refers to an empty cell")
                except IndexError:
                    raise ValueError("Invalid table reference") from None
        if self.coverage and self.coverage.checked_rows > self.coverage.charge_rows:
            raise ValueError("Checked rows exceed charge rows")
        if self.status == "accepted" and self.coverage and self.coverage.gaps:
            raise ValueError("Cannot accept incomplete coverage")
        for row in (self.fields, *self.line_items, *self.transactions):
            for field in row.values():
                if self.status == "accepted" and (
                    field is None or field.value is None or field.confidence is None
                ):
                    raise ValueError("Partial or uncalibrated results require review")
                if field is None:
                    continue
                for span in (field, *field.additional_spans, *field.candidates):
                    if methods.get(span.page) not in ("mixed", span.source):
                        raise ValueError("Evidence must match a recorded page and method")
        return self
