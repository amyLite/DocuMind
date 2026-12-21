"""Reconstruct printed invoice rows using heading and cell positions."""

import re
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from ...ingest.geometry import Token, span_for
from ...ocr.page import SearchPage
from ...schemas import Field, Span
from .cargo import GROUPED
from .details import Part
from .labels import ALIASES
from .totals import LABELS, NUMBER, parse_amount

Item = dict[str, Field | None]
Cells = dict[str, list[Span]]

_HEADINGS = {
    "description": (
        "description",
        "item description",
        "fee description",
        "charge description",
        "service description",
        "charge details",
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
        "charges",
        "extended amount",
        "charge amount",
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
_SUMMARY_PHRASES = "|".join(re.escape(label) for phrases in ALIASES.values() for label in phrases)
_STOP = re.compile(
    rf"^(?:{_SUMMARY_PHRASES})(?: *:| +(?:[A-Z]{{3}} *)?[-+−($€£0-9])|"
    rf"^(?:{'|'.join(LABELS.values())})(?:$| *:| +(?:[A-Z]{{3}} *)?[-+−($€£0-9])"
    r"|^(?:schedule|section) +[\w.-]+ +(?:/|[-–:]|subtotal) +"
    r"|^(?:terms|notes?|thank you|(?:payment|bank|remittance|order) details)\b"
    r"|^(?:page +[0-9]+ +(?:sub ?)?total|cumulative +sub ?total|sub ?total, +pages?)\b",
    re.I,
)
_PAGE_MARKER = re.compile(
    r"^(?:page [0-9]+|continued (?:on|from) page|(?:balance )?(?:carried|brought) forward)\b", re.I
)
_MONEY = {
    "base",
    "screen",
    "screening",
    "handling",
    "transfer",
    "storage",
    "freight",
    "fuel",
    "unit_price",
    "amount",
    "discount",
    "tax",
    "fees",
    "net_amount",
}


@dataclass(frozen=True)
class Column:
    key: str
    left: float
    right: float

    @property
    def center(self) -> float:
        return (self.left + self.right) / 2


_DESCRIPTION = re.compile(r"\b(?:description|product|item|service|particulars|details)\b", re.I)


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


def _field(key: str, spans: list[Span], currency: str | None, *, kilograms: bool = False) -> Field:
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
        if kilograms and re.fullmatch(GROUPED, raw):
            raw = raw.replace(",", "")
        text = str(Decimal(raw)) if re.fullmatch(r"-?[0-9]{1,12}(?:\.[0-9]{1,6})?", raw) else None
    return Field(**evidence, value=None if alternatives else text)


_UNIT_LINE = re.compile(
    rf"((?:[A-Z]{{3}} +)?{NUMBER}) +per unit +[x×] +([0-9]{{1,12}}(?:\.[0-9]{{1,6}})?)", re.I
)


def _stacked(block: list[list[Token]]) -> Cells | None:
    """Require a short, aligned description / unit formula / amount block."""
    if len(block) != 3 or any(
        row[0].y - prev[0].y > 3 * prev[0].height
        for prev, row in zip(block, block[1:], strict=False)
    ):
        return None
    title, formula, total = block
    if (
        abs(title[0].box[0] - formula[0].box[0]) > 0.035
        or len({t.span.source for row in block for t in row}) > 1
    ):
        return None
    name = span_for(title)
    price = Part(formula)
    match = _UNIT_LINE.fullmatch(price.text)
    amount = span_for(total)
    if (
        not match
        or _STOP.match(name.raw)
        or not re.search("[a-z]", name.raw, re.I)
        or parse_amount(amount.raw)[0] is None
    ):
        return None
    return {
        "description": [name],
        "quantity": [price.span(*match.span(2))],
        "unit_price": [price.span(*match.span(1))],
        "amount": [amount],
    }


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
        prior = self.records[-1] if self.columns and self.records else None
        headings = {}
        texts = [" ".join(t.span.raw for t in row) for row in layout]
        for index, (row, text) in enumerate(zip(layout, texts, strict=True)):
            if not _DESCRIPTION.search(text) or re.search(
                r"\b(?:deduct|including|reduce|covers)\b", text, re.I
            ):
                continue
            cols = _columns(row)
            if page.method == "mixed" and not cols:
                cols = _columns([t for t in row if t.span.source == "native"]) or _columns(
                    [t for t in row if t.span.source == "ocr"]
                )
            if cols:
                headings[index] = cols
        if self.columns and headings:
            self.columns = []
        continuing = bool(self.columns)
        for index, row in enumerate(layout):
            if index in consumed:
                continue
            text = texts[index]
            columns = headings.get(index)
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
                if index + 2 < len(layout) and "per unit" in texts[index + 1].lower():
                    if record := _stacked(layout[index : index + 3]):
                        self.records.append(record)
                        consumed.update(range(index, index + 3))
                continue
            near = previous_y is not None and row[0].y - previous_y < 1.55 * row[0].height
            # A wrapped fee description can otherwise look like a blank summary adjustment.
            if (
                near
                and text.casefold() == "fee"
                and self.records[-1].get("description")
                and abs(row[0].box[0] - self.records[-1]["description"][0].bbox[0]) < 0.035
            ):
                self.records[-1]["description"].append(span_for(row))
                consumed.add(index)
                previous_y = row[0].y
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
            if (
                prior
                and prior.get("description")
                and not prior.get("amount")
                and "amount" in cells
                and "description" not in cells
                and set(cells) <= prior.keys()
                and all(not prior[k] for k in cells)
                and parse_amount(cells["amount"][0].raw)[0] is not None
            ):
                prior.update(cells)
                prior = None
                consumed.add(index)
                continue
            prior = None
            if previous_y is not None and row[0].y - previous_y > 0.14:
                self.columns = []
                continue
            if "description" not in cells and "amount" not in cells:
                continue
            consumed.add(index)
            previous_y = row[0].y
            if near and ("description" in cells or "amount" in cells):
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
            units = cells.get("unit", [])
            kg = len(units) == 1 and units[0].raw.upper() == "KG" and "air_waybill" in cells
            for key, spans in cells.items():
                item[key] = _field(key, spans, currency, kilograms=kg) if spans else None
            result.append(item)
        return tuple(result)
