"""Combine native observations without silently resolving conflicting values."""

import re
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import replace
from decimal import Decimal
from time import perf_counter

from ...errors import InvalidDocumentError
from ...ingest.geometry import rows
from ...ocr.page import SearchPage
from ...schemas import Field, Page, Span, Table
from ..classify import is_statement
from ..layout import Sections, segment
from ..tables import Grid, discover_tables
from . import cargo, conditions, details, evidence, header, sections, totals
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
        or sections.SECTION_MONEY.fullmatch(key)
    ):
        amount, code = totals.parse_amount(span.raw, currency)
        return Field(**evidence, kind="money", value=amount, currency=code or currency)
    if key in ("issue_date", "due_date", "po_date", "delivery_date", "valid_from", "valid_through"):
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


PageLayouts = dict[int, tuple[Sections, list[Grid]]]


def extract_invoice(
    pages: Iterable[SearchPage],
    locale: str | None,
    timings: dict[str, float],
    recover: Callable[[Grid], None] | None = None,
    layouts: PageLayouts | None = None,
) -> tuple[
    tuple[Page, ...], dict[str, Field | None], tuple[Item, ...], tuple[str, ...], tuple[Table, ...]
]:
    observations: details.Observations = {key: [] for key in (*header.LABELS, *totals.LABELS)}
    clauses: list[tuple[Span, ...]] = []
    footers: list[Span] = []
    table = InvoiceTable()
    grids_seen: list[Table] = []
    methods = []
    weak: set[Span] = set()
    is_invoice = False
    for page in pages:
        before = perf_counter()
        if layouts is not None and page.number in layouts:
            regions, cached = layouts[page.number]
            grids = [replace(g) for g in cached]
        else:
            regions = segment(list(rows(page.table_words())))
            grids = sections.classify(
                discover_tables(evidence.table_region(regions.body)), regions.body
            )
            if layouts is not None:
                layouts[page.number] = (regions, grids)
        layout = regions.body
        if recover:
            for grid in grids:
                recover(grid)
        grids_seen.extend(g.table for g in grids)
        additions: details.Observations = defaultdict(list)
        sections.metadata(layout, additions)
        evidence.ledger_metadata(layout, grids, additions)
        if evidence.invoice_evidence(layout, grids, additions):
            is_invoice = True
        sections.sidebar(regions.sidebar, additions)
        skip = sections.term_lines(regions, grids, additions)
        skip.update(evidence.numbered_terms(layout, additions))
        skip.update(evidence.collect(layout, grids, additions, page.number))
        if grids or regions.sidebar:
            sections.financial(layout, additions, page.number)
        # Preserve the continuation parser for ordinary invoices. A new grid
        # with independent headings takes precedence over inherited columns.
        consumed = set(skip)
        cursor = 0
        previous = 0
        scoped = False
        for grid in grids:
            context = sections.shipment(layout, previous, grid, additions)
            previous = grid.end
            scoped |= context is not None
            if grid.table.role == "charges" and (
                not grid.mapped
                and context is None
                and not sections.specialized(grid.table)
                and _columns(layout[grid.start])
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
                for record in sections.project(grid.table, grid.mapped):
                    if context:
                        for original, canonical in (
                            ("charge", "description"),
                            ("id", "line_number"),
                        ):
                            if original in record and canonical not in record:
                                record[canonical] = record.pop(original)
                        record.update(context)
                    table.records.append(record)
            consumed.update(range(grid.start, grid.end))
            cursor = grid.end
        if not skip and not cursor:
            consumed = table.read(page, layout)
        else:
            indices = [i for i in range(cursor, len(layout)) if i not in skip]
            consumed.update(indices[i] for i in table.read(page, [layout[i] for i in indices]))
        grouped = perf_counter()
        timings["layout"] = timings.get("layout", 0.0) + (grouped - before) * 1000
        conditions.discover(
            [line for i, line in enumerate(layout) if i not in consumed] + regions.footer, clauses
        )
        conditions.discover(regions.sidebar, clauses)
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
            if scoped:
                extra.pop(f"page_{page.number}_air_waybill", None)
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
                        layout[i][0].box[1] < span.bbox[3] and span.bbox[1] < layout[i][0].box[3]
                        for i in skip
                    ):
                        continue
                    if key in ("fees", "discount") and any(
                        g.table.role == "charges"
                        and g.start < i < g.end
                        and layout[i][0].box[1] < span.bbox[3]
                        and span.bbox[1] < layout[i][0].box[3]
                        for g in grids
                        for i in range(g.start + 1, g.end)
                    ):
                        continue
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
    # A dated register uses one numeric date convention. Infer it only when
    # exactly one locale parses every printed window and invoice date.
    if locale is None and observations.get("valid_from"):
        dates = [
            parts[0].raw
            for key in ("valid_from", "valid_through", "issue_date", "due_date")
            for parts in observations.get(key, [])
        ]
        choices = [
            mode
            for mode in ("en-GB", "en-US")
            if all(header.parse_date(raw, mode) for raw in dates)
        ]
        if len(choices) == 1:
            locale = choices[0]
    for number, clause_spans in enumerate(clauses, 1):
        observations[f"condition_{number}"] = [clause_spans]
    fields = {key: _resolve(key, values, currency, locale) for key, values in observations.items()}
    paid = fields.get("amount_paid")
    if paid and fields.get("advance_label") and isinstance(paid.value, Decimal):
        # A signed deduction on the summary is a positive payment received.
        fields["amount_paid"] = paid.model_copy(update={"value": abs(paid.value)})
    return tuple(methods), fields, table.items(currency), tuple(warnings), tuple(grids_seen)
