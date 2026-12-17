"""Reconstruct printed invoice rows using heading and cell positions."""

import re
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from ...ingest.geometry import Token, span_for
from ...ocr.page import SearchPage
from ...schemas import Field, Span
from .totals import LABELS, parse_amount

Item = dict[str, Field | None]
Cells = dict[str, list[Span]]

_HEADINGS = {
    "description": (
        "description",
        "item description",
        "fee description",
        "product",
        "item",
        "service",
        "particulars",
        "details",
        "product description",
    ),
    "quantity": ("qty", "quantity", "units"),
    "unit_price": ("unit price", "price", "rate", "unit cost", "unit rate"),
    "discount": ("discount", "disc"),
    "tax": ("tax", "vat", "tax amount", "vat amount"),
    "fees": ("fees", "fee"),
    "net_amount": ("net", "net amount"),
    "amount": (
        "amount",
        "total",
        "line total",
        "line amount",
        "gross",
        "gross amount",
        "total amount",
        "extended price",
    ),
    "line_number": ("#", "no", "s/no", "sr no", "line", "line no"),
    "air_waybill": ("air waybill", "awb", "awb no", "awb number"),
    "part_number": ("part no", "part number", "part #", "p/n"),
    "term": ("term", "period"),
    "sku": ("sku", "item code", "code"),
    "unit": ("unit", "uom"),
}
_NAMES = {alias: key for key, aliases in _HEADINGS.items() for alias in aliases}
_STOP = re.compile(
    rf"^(?:{'|'.join(LABELS.values())})(?:$| *:| +(?:[A-Z]{{3}} *)?[-+−($€£0-9])"
    r"|^(?:terms|notes?|thank you|(?:payment|bank|remittance|order) details)\b"
    r"|^(?:page +[0-9]+ +(?:sub ?)?total|cumulative +sub ?total|sub ?total, +pages?)\b",
    re.I,
)
_PAGE_MARKER = re.compile(r"^(?:page [0-9]+|carried forward|brought forward)\b", re.I)
_MONEY = {"unit_price", "amount", "discount", "tax", "fees", "net_amount"}


@dataclass(frozen=True)
class Column:
    key: str
    left: float
    right: float

    @property
    def center(self) -> float:
        return (self.left + self.right) / 2


def _columns(row: list[Token]) -> list[Column]:
    columns = []
    index = 0
    while index < len(row):
        for count in range(min(3, len(row) - index), 0, -1):
            group = row[index : index + count]
            # Distinguish "VAT Amount" from separate VAT and Amount columns.
            if any(b.box[0] - a.box[2] > 0.035 for a, b in zip(group, group[1:], strict=False)):
                continue
            label = " ".join(t.span.raw for t in group).lower().strip(" .:")
            label = re.sub(r" *\([a-z]{3}\)$", "", label)
            key = _NAMES.get(label)
            if key:
                columns.append(Column(key, group[0].box[0], group[-1].box[2]))
                index += count
                break
        else:
            index += 1
    keys = [c.key for c in columns]
    if "amount" not in keys and "net_amount" in keys:
        i = keys.index("net_amount")
        columns[i] = Column("amount", columns[i].left, columns[i].right)
        keys[i] = "amount"
    if "description" not in keys or "amount" not in keys or len(keys) != len(set(keys)):
        return []
    # A sentence such as "Service credits reduce the amount due" contains
    # two valid labels but has no column break between them.
    if (
        keys == ["description", "amount"]
        and len(row) > 2
        and not any(b.box[0] - a.box[2] > 0.035 for a, b in zip(row, row[1:], strict=False))
    ):
        return []
    return columns


def _cells(row: list[Token], columns: list[Column]) -> Cells:
    """Match numeric cells by column center, leaving room for long descriptions."""
    desc = next(i for i, c in enumerate(columns) if c.key == "description")
    start = (columns[desc - 1].center + columns[desc].left) / 2 if desc else 0.0
    end = columns[desc + 1].left - 0.035 if desc + 1 < len(columns) else 1.0
    groups: dict[str, list[Token]] = defaultdict(list)
    for token in row:
        x = (token.box[0] + token.box[2]) / 2
        if start <= x < end:
            key = "description"
        else:
            key = min(columns, key=lambda col: abs(x - col.center)).key
        groups[key].append(token)
    # A hidden text layer may overlap a scanned cell. Keep each source separate.
    cells: Cells = {}
    for key, tokens in groups.items():
        cells[key] = [
            span_for(part)
            for method in ("native", "ocr")
            if (part := [t for t in tokens if t.span.source == method])
        ]
    return cells


def _field(key: str, spans: list[Span], currency: str | None) -> Field:
    first = spans[0]
    extra = tuple(s for s in spans[1:] if s.source == first.source or s.page != first.page)
    alternatives = tuple(
        s
        for s in spans[1:]
        if s.source != first.source and s.page == first.page and s.raw != first.raw
    )
    raw = " ".join(s.raw for s in (first, *extra))
    evidence = first.model_dump()
    evidence.update(additional_spans=extra, candidates=alternatives)
    if key in _MONEY:
        value, code = parse_amount(raw, currency)
        return Field(
            **evidence,
            kind="money",
            value=None if alternatives else value,
            currency=code or currency,
        )
    text: str | None = raw
    if key == "quantity":
        text = str(Decimal(raw)) if re.fullmatch(r"-?[0-9]{1,12}(?:\.[0-9]{1,6})?", raw) else None
    return Field(**evidence, value=None if alternatives else text)


class InvoiceTable:
    """Keep column positions between pages and refresh them at repeated headers."""

    def __init__(self) -> None:
        self.columns: list[Column] = []
        self.records: list[Cells] = []
        self.currencies: list[Span] = []

    def read(self, page: SearchPage, layout: list[list[Token]]) -> set[int]:
        """Return row indices consumed by the table, excluding summary fields."""
        consumed: set[int] = set()
        previous_y: float | None = None
        # A new heading supersedes the previous page's geometry. Text above
        # it belongs to the repeated page header, even if it contains numbers.
        if self.columns and any(_columns(row) for row in layout):
            self.columns = []
        continuing = bool(self.columns)
        for index, row in enumerate(layout):
            text = " ".join(t.span.raw for t in row)
            columns = _columns(row)
            if page.method == "mixed" and not columns:
                # A searchable scan may repeat the whole heading in both layers.
                columns = _columns([t for t in row if t.span.source == "native"]) or _columns(
                    [t for t in row if t.span.source == "ocr"]
                )
            if columns:
                consumed.add(index)
                self.columns = columns
                continuing = False
                previous_y = None
                for t in row:
                    if match := re.search(r"\(([A-Z]{3})\)", t.span.raw):
                        self.currencies.append(t.span.model_copy(update={"raw": match[1]}))
                continue
            if not self.columns:
                continue
            if _STOP.match(text) or (
                page.method == "mixed"
                and any(
                    _STOP.match(" ".join(t.span.raw for t in row if t.span.source == source))
                    for source in ("native", "ocr")
                )
            ):
                self.columns = []
                continue
            if _PAGE_MARKER.match(text):
                continue
            cells = _cells(row, self.columns)
            if continuing and not any(re.search(r"\d", s.raw) for s in cells.get("amount", [])):
                continue
            continuing = False
            near = previous_y is not None and row[0].y - previous_y < 1.55 * row[0].height
            if previous_y is not None and row[0].y - previous_y > 0.14:
                self.columns = []
                continue
            if "description" not in cells and "amount" not in cells:
                continue
            consumed.add(index)
            previous_y = row[0].y
            if near and "description" in cells:
                previous = self.records[-1]
                populated = {key for key, spans in previous.items() if spans}
                if set(cells) == {"description"} or populated == {"description"}:
                    for key, spans in cells.items():
                        previous[key].extend(spans)
                    continue
            self.records.append({column.key: cells.get(column.key, []) for column in self.columns})

        return consumed

    def items(self, currency: str | None) -> tuple[Item, ...]:
        result = []
        for cells in self.records:
            item: Item = {}
            for key, spans in cells.items():
                item[key] = _field(key, spans, currency) if spans else None
            result.append(item)
        return tuple(result)
