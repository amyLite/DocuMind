"""Stateless review. Edits are applied to a copy and never create source evidence."""

import re
from dataclasses import replace
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict
from pydantic import Field as Limit

from .extract.invoice.sections import SCHEDULE_AMOUNT, SECTION_MONEY
from .extract.invoice.totals import LABELS, PAGE_SUBTOTAL, parse_amount
from .extract.statement.account import REQUIRED as STATEMENT_FIELDS
from .schemas import Check, Coverage, Field, ScanResult
from .validate.billing import Billing
from .validate.common import ManualValue
from .validate.coverage import coverage
from .validate.invoice import REQUIRED, validate_invoice
from .validate.statement import validate_statement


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
    transactions: list[dict[str, str | None]]
    checks: tuple[Check, ...]
    review_reasons: tuple[str, ...]
    corrections: list[Correction]
    coverage: Coverage | None = None


_MONEY = {
    *LABELS,
    "base",
    "screen",
    "screening",
    "handling",
    "storage",
    "transfer",
    "freight",
    "fuel",
    "unit_price",
    "amount",
    "opening_balance",
    "closing_balance",
    "balance",
}
_QUANTITY = re.compile(r"-?[0-9]{1,12}(?:\.[0-9]{1,6})?")
Row = dict[str, Field | ManualValue | None]


def _manual(key: str, value: str, currency: str | None) -> ManualValue:
    if (
        key in _MONEY
        or PAGE_SUBTOTAL.fullmatch(key)
        or SCHEDULE_AMOUNT.fullmatch(key)
        or SECTION_MONEY.fullmatch(key)
    ):
        amount, code = parse_amount(value, currency)
        if amount is None or (code and code != currency):
            raise ValueError("Enter a decimal amount in the document currency.")
        return ManualValue(amount, currency)
    if key in {
        "issue_date",
        "po_date",
        "delivery_date",
        "due_date",
        "posting_date",
        "value_date",
        "period_start",
        "valid_from",
        "valid_through",
        "period_end",
    }:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value:
            raise ValueError("Use YYYY-MM-DD.")
        return ManualValue(parsed)
    if key == "transaction_count" and not re.fullmatch("[0-9]{1,6}", value):
        raise ValueError("Invalid transaction count.")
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
    if result.document_type != "invoice":
        raise ValueError("Expected an invoice.")
    return review_document(result, edits)


def review_document(result: ScanResult, edits: list[Edit]) -> Review:
    """Recompute from supplied observations. Never trust client status or checks."""
    return _review(result, edits, None)


class ReviewSession:
    """One in-memory draft. Pass the current edit list on each call, or [] to reset.

    Discard when finished. No client-provided check is ever reused. The HTTP
    API stays stateless and always calls review_document instead.
    """

    def __init__(self, result: ScanResult):
        self._document = result.model_copy(deep=True)
        self._history: list[Billing] = []

    def review(self, edits: list[Edit]) -> Review:
        return _review(self._document, edits, self._history)


def _review(result: ScanResult, edits: list[Edit], history: list[Billing] | None) -> Review:
    if result.document_type == "passport":
        return _passport_review(result, edits)
    statement = result.document_type == "bank_statement"
    if (
        result.document_type == "unknown"
        or len(result.pages) > 10
        or (result.line_items if statement else result.transactions)
    ):
        raise ValueError("Expected a single invoice or bank statement.")
    rows = result.transactions if statement else result.line_items
    if len(rows) > 1000 or len(result.fields) > 256 or len(edits) > 256:
        raise ValueError("Review is too large.")
    fields: Row = dict(result.fields)
    items: list[Row] = [dict(row) for row in rows]
    for key in STATEMENT_FIELDS if statement else REQUIRED:
        fields.setdefault(key, None)
    for row in items:
        if statement:
            row.setdefault("posting_date", None)
            row.setdefault("balance", None)
        if statement or not row.keys() & {"freight", "handling", "line_number"}:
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
            or key in {"tax_included", "discount_included", "account_reference"}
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
        if index is not None:
            origin = target[key] or next(
                (cell for cell in target.values() if cell and cell.page), None
            )
            if origin:
                updated = replace(updated, page=origin.page)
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
            if (
                key in _MONEY
                or PAGE_SUBTOTAL.fullmatch(key)
                or SCHEDULE_AMOUNT.fullmatch(key)
                or SECTION_MONEY.fullmatch(key)
            ) and (
                not isinstance(cell.value, Decimal)
                or not re.fullmatch(r"-?[0-9]{1,24}(?:\.[0-9]{1,3})?", str(cell.value))
            ):
                raise ValueError("Invalid monetary observation.")
    if statement:
        checks, reasons = validate_statement(fields, tuple(items), result.warnings)
    else:
        checks, reasons = validate_invoice(
            fields,
            tuple(items),
            result.tables,
            result.storage_proposal,
            result.warnings,
            billing_history=history,
        )
    return Review(
        fields=_values(fields),
        line_items=[] if statement else [_values(row) for row in items],
        transactions=[_values(row) for row in items] if statement else [],
        checks=checks,
        coverage=None
        if statement
        else coverage(items, result.tables, checks, result.warnings, fields),
        review_reasons=reasons,
        corrections=corrections,
    )


def _passport_review(result: ScanResult, edits: list[Edit]) -> Review:
    from .extract.passport.supplement import BACK_FIELDS
    from .extract.passport.visual import DATES, LABELS
    from .validate.passport import validate_passport

    fields: Row = {k: result.fields.get(k) for k in LABELS}
    if len(result.pages) == 2:
        fields.update({k: result.fields.get(k) for k in BACK_FIELDS})
    if len(result.fields) > len(fields) + 14 or len(edits) > len(fields):
        raise ValueError("Invalid passport review")
    changes = []
    seen = set()
    for edit in edits:
        key = edit.field
        if (
            edit.row is not None
            or key not in fields
            or key in seen
            or len(edit.value) > (512 if key == "address" else 160)
        ):
            raise ValueError("Invalid or repeated passport field")
        seen.add(key)
        value: str | date = edit.value
        if key in DATES:
            value = date.fromisoformat(edit.value)
            if value.isoformat() != edit.value:
                raise ValueError("Use YYYY-MM-DD")
        if key in {
            "passport_number",
            "back_passport_number",
            "previous_passport_number",
        } and not re.fullmatch("[A-Za-z0-9 -]{3,30}", edit.value):
            raise ValueError("Invalid passport number")
        if key == "sex" and edit.value.upper() not in ("F", "M", "X", "MALE", "FEMALE", "<"):
            raise ValueError("Invalid sex marker")
        changes.append(Correction(field=key, before=_value(fields[key]), value=edit.value))
        fields[key] = ManualValue(value)
    return Review(
        fields=_values(fields),
        line_items=[],
        transactions=[],
        checks=validate_passport(result.fields, fields),
        review_reasons=("passport_review_required",),
        corrections=changes,
    )
