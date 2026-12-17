"""Stateless review. Edits are applied to a copy and never create source evidence."""

import re
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict
from pydantic import Field as Limit

from .extract.invoice.totals import LABELS, parse_amount
from .schemas import Check, Field, ScanResult
from .validate.invoice import REQUIRED, ManualValue, validate_invoice


class Edit(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)
    field: str = Limit(min_length=1, max_length=80)
    row: int | None = Limit(default=None, ge=0, lt=1000)
    value: str = Limit(min_length=1, max_length=512)


class Correction(Edit):
    before: str | None
    source: Literal["human"] = "human"


class Review(BaseModel):
    status: Literal["review"] = "review"
    fields: dict[str, str | None]
    line_items: list[dict[str, str | None]]
    checks: tuple[Check, ...]
    review_reasons: tuple[str, ...]
    corrections: list[Correction]


_MONEY = {*LABELS, "unit_price", "amount"}
_QUANTITY = re.compile(r"-?[0-9]{1,12}(?:\.[0-9]{1,6})?")
Row = dict[str, Field | ManualValue | None]


def _manual(key: str, value: str, currency: str | None) -> ManualValue:
    if key in _MONEY:
        amount, code = parse_amount(value, currency)
        if amount is None or (code and code != currency):
            raise ValueError("Enter a decimal amount in the invoice currency.")
        return ManualValue(amount, currency)
    if key in {"issue_date", "due_date"}:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value:
            raise ValueError("Use YYYY-MM-DD.")
        return ManualValue(parsed)
    if key == "quantity" and not _QUANTITY.fullmatch(value):
        raise ValueError("Invalid quantity.")
    if key == "currency":
        if not re.fullmatch("[A-Za-z]{3}", value):
            raise ValueError("Enter a three-letter currency code.")
        return ManualValue(value.upper())
    if key == "tax_rate" and not re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]+)?%", value):
        raise ValueError("Enter a percentage.")
    return ManualValue(value)


def _value(cell: Field | ManualValue | None) -> str | None:
    return str(cell.value) if cell and cell.value is not None else None


def _values(row: Row) -> dict[str, str | None]:
    return {key: _value(cell) for key, cell in row.items()}


def review_invoice(result: ScanResult, edits: list[Edit]) -> Review:
    """Recompute from supplied observations. Never trust client status or checks."""
    if result.document_type != "invoice" or result.transactions or len(result.pages) > 10:
        raise ValueError("Expected a single invoice.")
    if len(result.line_items) > 1000 or len(result.fields) > 256 or len(edits) > 256:
        raise ValueError("Review is too large.")
    fields: Row = dict(result.fields)
    items: list[Row] = [dict(row) for row in result.line_items]
    for key in REQUIRED:
        fields.setdefault(key, None)
    for row in items:
        row.setdefault("description", None)
        row.setdefault("amount", None)
    currency = _value(fields.get("currency"))
    seen = set()
    corrections = []
    for edit in sorted(edits, key=lambda edit: edit.field != "currency"):
        key, index = edit.field, edit.row
        if index is not None and index >= len(items):
            raise ValueError("Unknown row.")
        target = fields if index is None else items[index]
        if (
            key not in target
            or (index, key) in seen
            or key in {"tax_included", "discount_included"}
        ):
            raise ValueError("Unknown, repeated or protected field.")
        seen.add((index, key))
        updated = _manual(key, edit.value, currency)
        if key == "currency" and index is None:
            currency = str(updated.value)
            for group in [fields, *items]:
                for name, cell in group.items():
                    if isinstance(cell, Field) and cell.kind == "money":
                        _, explicit = parse_amount(cell.raw, currency)
                        if not explicit:
                            group[name] = cell.model_copy(update={"currency": currency})
        corrections.append(
            Correction(field=key, row=index, before=_value(target[key]), value=str(updated.value))
        )
        target[key] = updated

    # Neither a client-supplied type nor an extreme Decimal exponent should
    # influence arithmetic. Restrict the review to the scanner's numeric domain.
    for row in [fields, *items]:
        if len(row) > 256:
            raise ValueError("Too many fields.")
        for key, cell in row.items():
            if not cell or cell.value is None:
                continue
            if key == "quantity" and not _QUANTITY.fullmatch(str(cell.value)):
                raise ValueError("Invalid quantity.")
            if key in _MONEY and (
                not isinstance(cell.value, Decimal)
                or not re.fullmatch(r"-?[0-9]{1,24}(?:\.[0-9]{1,3})?", str(cell.value))
            ):
                raise ValueError("Invalid monetary observation.")
    checks, reasons = validate_invoice(fields, tuple(items))
    return Review(
        fields=_values(fields),
        line_items=[_values(row) for row in items],
        checks=checks,
        review_reasons=reasons,
        corrections=corrections,
    )
