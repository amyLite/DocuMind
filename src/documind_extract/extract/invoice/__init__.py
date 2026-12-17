"""Combine native observations without silently resolving conflicting values."""

import re
from collections.abc import Iterable

from ...errors import InvalidDocumentError
from ...ingest.geometry import rows
from ...ocr.page import SearchPage
from ...schemas import Field, Page, Span
from ..classify import is_statement
from . import cargo, details, header, totals
from .items import InvoiceTable, Item


def _normalize(
    key: str, parts: tuple[Span, ...], currency: str | None, locale: str | None
) -> Field:
    span = parts[0]
    evidence = span.model_dump()
    if len(parts) > 1:
        return Field(**evidence, additional_spans=parts[1:], value=" ".join(s.raw for s in parts))
    if key in totals.LABELS or totals.PAGE_SUBTOTAL.fullmatch(key):
        amount, code = totals.parse_amount(span.raw, currency)
        return Field(**evidence, kind="money", value=amount, currency=code or currency)
    if key in ("issue_date", "due_date", "po_date", "delivery_date"):
        return Field(**evidence, kind="date", value=header.parse_date(span.raw, locale))
    if key == "currency":
        code = span.raw.upper()
        return Field(**evidence, value=code if re.fullmatch("[A-Z]{3}", code) else None)
    return Field(**evidence, value=span.raw)


def _resolve(
    key: str, values: list[tuple[Span, ...]], currency: str | None, locale: str | None
) -> Field | None:
    if not values:
        return None
    primary = _normalize(key, values[0], currency, locale)
    alternatives: list[Span] = []
    for parts in values[1:]:
        other = _normalize(key, parts, currency, locale)
        if key == "supplier" and other.raw.casefold() == primary.raw.casefold():
            continue
        if (other.value, other.currency) != (primary.value, primary.currency) or (
            other.value is None and other.raw != primary.raw
        ):
            alternatives.extend(parts)
    if alternatives:
        return primary.model_copy(update={"value": None, "candidates": tuple(alternatives)})
    return primary


def extract_invoice(
    pages: Iterable[SearchPage], locale: str | None
) -> tuple[tuple[Page, ...], dict[str, Field | None], tuple[Item, ...]]:
    observations: details.Observations = {key: [] for key in (*header.LABELS, *totals.LABELS)}
    footers: list[Span] = []
    table = InvoiceTable()
    methods = []
    is_invoice = False
    for page in pages:
        layout = list(rows(page.table_words()))
        consumed = table.read(page, layout)
        extra, footer = details.discover(layout, consumed)
        if re.search(r"\b(?:air waybill|AWB)\b", page.text, re.I):
            cargo.discover(layout, extra)
        footers.extend(footer)
        for key, values in extra.items():
            observations.setdefault(key, []).extend(values)
        methods.append(Page(number=page.number, method=page.method))
        if is_statement(page.text):
            raise InvalidDocumentError("Statement evidence conflicts with invoice mode")
        if re.search(
            rf"^{header.INVOICE_TITLE}\b", page.text, re.I | re.M
        ) or details.has_invoice_title(layout):
            is_invoice = True
        for group in (header.header_spans(page), totals.amount_spans(page)):
            for key, spans in group.items():
                target = observations.setdefault(key, [])
                for span in spans:
                    # The layout pass can isolate a value when another label shares
                    # its baseline. Keep the regex fallback for unpunctuated labels.
                    if key in header.LABELS and any(
                        s[0].source == span.source
                        and s[0].raw in span.raw
                        and s[0].bbox[1] < span.bbox[3]
                        and span.bbox[1] < s[0].bbox[3]
                        for s in extra.get(key, [])
                    ):
                        continue
                    target.append((span,))
    if not is_invoice and not observations["invoice_id"]:
        raise InvalidDocumentError("Expected a labeled English invoice")

    # Retain the existing subtotal key for invoices that call their only base "Net".
    if not observations["subtotal"]:
        observations["subtotal"] = observations["net_amount"]
        observations["net_amount"] = []
    if observations["supplier"]:
        observations["supplier"].extend((span,) for span in footers)
    observations["currency"].extend((span,) for span in table.currencies)
    code = _resolve("currency", observations["currency"], None, locale)
    currency = code.value if code and isinstance(code.value, str) else None
    fields = {key: _resolve(key, values, currency, locale) for key, values in observations.items()}
    return tuple(methods), fields, table.items(currency)
