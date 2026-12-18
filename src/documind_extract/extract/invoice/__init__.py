"""Combine native observations without silently resolving conflicting values."""

import re
from collections import defaultdict
from collections.abc import Iterable
from decimal import Decimal
from time import perf_counter

from ...errors import InvalidDocumentError
from ...ingest.geometry import rows
from ...ocr.page import SearchPage
from ...schemas import Field, Page, Span, Table
from ..classify import is_statement
from ..layout import segment
from ..tables import discover_tables
from . import cargo, details, header, sections, totals
from .items import InvoiceTable, Item, _columns


def _normalize(
    key: str, parts: tuple[Span, ...], currency: str | None, locale: str | None
) -> Field:
    span = parts[0]
    evidence = span.model_dump()
    if len(parts) > 1:
        return Field(**evidence, additional_spans=parts[1:], value=" ".join(s.raw for s in parts))
    if (
        key in totals.LABELS
        or totals.PAGE_SUBTOTAL.fullmatch(key)
        or sections.SCHEDULE_AMOUNT.fullmatch(key)
    ):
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
    pages: Iterable[SearchPage], locale: str | None, timings: dict[str, float]
) -> tuple[
    tuple[Page, ...], dict[str, Field | None], tuple[Item, ...], tuple[str, ...], tuple[Table, ...]
]:
    observations: details.Observations = {key: [] for key in (*header.LABELS, *totals.LABELS)}
    footers: list[Span] = []
    table = InvoiceTable()
    grids_seen: list[Table] = []
    methods = []
    weak: set[Span] = set()
    is_invoice = False
    for page in pages:
        before = perf_counter()
        regions = segment(list(rows(page.table_words())))
        layout = regions.body
        grids = sections.classify(discover_tables(layout))
        grids_seen.extend(g.table for g in grids)
        additions: details.Observations = defaultdict(list)
        sections.sidebar(regions.sidebar, additions)
        skip = sections.term_lines(regions, grids, additions)
        if grids or regions.sidebar:
            sections.financial(layout, additions, page.number)
        # Preserve the continuation parser for ordinary invoices. A new grid
        # with independent headings takes precedence over inherited columns.
        consumed = set(skip)
        cursor = 0
        for grid in grids:
            if grid.table.role == "charges" and (
                not sections.specialized(grid.table) and _columns(layout[grid.start])
            ):
                continue
            if grid.table.role == "unclassified":
                continue
            indices = [i for i in range(cursor, grid.start) if i not in skip]
            if indices:
                consumed.update(indices[i] for i in table.read(page, [layout[i] for i in indices]))
            table.columns = []
            if grid.table.role == "summary":
                sections.summary_fields(grid.table, additions)
            if grid.table.role == "charges":
                table.records.extend(sections.project(grid.table))
            consumed.update(range(grid.start, grid.end))
            cursor = grid.end
        if not skip and not cursor:
            consumed = table.read(page, layout)
        else:
            indices = [i for i in range(cursor, len(layout)) if i not in skip]
            consumed.update(indices[i] for i in table.read(page, [layout[i] for i in indices]))
        grouped = perf_counter()
        timings["layout"] = timings.get("layout", 0.0) + (grouped - before) * 1000
        extra, footer = details.discover(layout + regions.footer, consumed, weak)
        if re.search(
            r"\b(?:air waybill|AWB|(?:PO|purchase order) billing terms)\b", page.text, re.I
        ):
            # Generic label/value discovery has no page scope for shipment facts.
            for redundant in (
                "awb",
                "air_waybill",
                "cargo_type",
                "shipment_type",
                "fuel_surcharge",
                "security_screening_rate",
                "fuel_surcharge_rate",
                *cargo.TERMS,
            ):
                extra.pop(redundant, None)
            cargo.discover(layout, extra)
        for key, additional in additions.items():
            extra.setdefault(key, []).extend(additional)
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
                if key in header.LABELS and key in additions and regions.sidebar:
                    continue
                target = observations.setdefault(key, [])
                for span in spans:
                    if key in ("fees", "discount") and any(
                        word.span.source == span.source and word.span.bbox == span.bbox
                        for i in consumed
                        for word in layout[i]
                    ):
                        continue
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
        timings["match"] = timings.get("match", 0.0) + (perf_counter() - grouped) * 1000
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
    warnings = []
    if weak:
        for key, values in observations.items():
            if not any(parts[0] in weak for parts in values):
                continue
            # Exact labels have priority for display. A conflict remains unresolved
            # even if the better candidate happens to balance the invoice.
            values.sort(key=lambda parts: parts[0] in weak)
            if values[0][0] in weak:
                warnings.append(f"approximate_{key}_label")
    fields = {key: _resolve(key, values, currency, locale) for key, values in observations.items()}
    paid = fields.get("amount_paid")
    if paid and fields.get("advance_label") and isinstance(paid.value, Decimal):
        # A signed deduction on the summary is a positive payment received.
        fields["amount_paid"] = paid.model_copy(update={"value": abs(paid.value)})
    return tuple(methods), fields, table.items(currency), tuple(warnings), tuple(grids_seen)
