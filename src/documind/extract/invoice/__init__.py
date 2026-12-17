"""Combine native observations without silently resolving conflicting values."""

import re
from collections.abc import Iterable

from ...errors import InvalidDocumentError
from ...ingest.native import NativePage
from ...schemas import Field, Page, Span
from . import header, totals


def _normalize(key: str, span: Span, currency: str | None, locale: str | None) -> Field:
    evidence = span.model_dump()
    if key in totals.LABELS:
        amount, code = totals.parse_amount(span.raw)
        return Field(**evidence, kind="money", value=amount, currency=code or currency)
    if key == "issue_date":
        return Field(**evidence, kind="date", value=header.issue_date(span.raw, locale))
    value = span.raw.upper() if key == "currency" else span.raw
    return Field(**evidence, value=value)


def extract_invoice(
    pages: Iterable[NativePage], locale: str | None
) -> tuple[tuple[Page, ...], dict[str, Field | None]]:
    observations: dict[str, list[Span]] = {key: [] for key in (*header.LABELS, *totals.LABELS)}
    methods = []
    is_invoice = False
    for page in pages:
        methods.append(Page(number=page.number, method="native"))
        if re.search(r"^(?:bank|account) +statement\b", page.text, re.I | re.M):
            raise InvalidDocumentError("Bank statements are unsupported")
        if re.search(r"^(?:tax +)?invoice\b", page.text, re.I | re.M):
            is_invoice = True
        for group in (header.header_spans(page), totals.amount_spans(page)):
            for key, spans in group.items():
                observations[key].extend(spans)
    if not is_invoice and not observations["invoice_id"]:
        raise InvalidDocumentError("Expected a labeled English invoice")

    codes = {span.raw.upper() for span in observations["currency"]}
    currency = next(iter(codes)) if len(codes) == 1 else None
    fields: dict[str, Field | None] = {}
    for key, spans in observations.items():
        if not spans:
            fields[key] = None
            continue
        primary = _normalize(key, spans[0], currency, locale)
        alternatives = []
        for span in spans[1:]:
            other = _normalize(key, span, currency, locale)
            if (other.value, other.currency) != (primary.value, primary.currency):
                alternatives.append(span)
        if alternatives:
            primary = primary.model_copy(update={"value": None, "candidates": tuple(alternatives)})
        fields[key] = primary
    return tuple(methods), fields
