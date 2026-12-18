"""Discover tables from aligned columns, independently of the invoice vocabulary."""

import re
from dataclasses import dataclass

from ..schemas import Span, Table
from .layout import Line, cell, groups, text

_END = re.compile(
    r"^(?:(?:grand |sub ?|invoice |page \d+ )?total(?:s)?|net|tax|vat|"
    r"balance due|amount paid|payment received|notes?|terms|schedule [\w.-]+ /)\b",
    re.I,
)
_METADATA = re.compile(
    r"^(?:supplier|vendor|seller|from|buyer|client|bill to|ship to|order|region|"
    r"(?:invoice )?currency|(?:invoice|issue|due|delivery) date|date issued|"
    r"(?:invoice|po|purchase order) (?:no[.]?|id|number|#))(?=[: ]|$)",
    re.I,
)
_AMOUNT = re.compile(r"\d[.,]\d{1,3}\b")


@dataclass
class Grid:
    start: int
    end: int  # exclusive
    table: Table


def _row(parts: list[Line], anchors: list[Line]) -> tuple[Span | None, ...] | None:
    """Accept left or right alignment. Keep an empty position for a missing cell."""
    if len(parts) < 2 or len(parts) > len(anchors):
        return None
    cells: list[Span | None] = [None] * len(anchors)
    prev = -1
    for part in parts:
        x, right = part[0].box[0], part[-1].box[2]
        distance, index = min(
            (
                min(
                    abs(x - a[0].box[0]),
                    abs(right - a[-1].box[2]),
                    abs((x + right - a[0].box[0] - a[-1].box[2]) / 2),
                ),
                i,
            )
            for i, a in enumerate(anchors)
        )
        if index <= prev or distance > 0.046:
            return None
        cells[index] = cell(part)
        prev = index
    return tuple(cells)


def discover_tables(layout: list[Line]) -> list[Grid]:
    grids: list[Grid] = []
    i = 0
    while i + 1 < len(layout):
        start = i
        line = layout[i]
        i += 1
        # Exclude data lines before grouping. Keep identifiers in real headers.
        if len(line) < 2 or len(line) > 128 or any(_AMOUNT.search(w.span.raw) for w in line):
            continue
        anchors = groups(line)
        if not 2 <= len(anchors) <= 64 or not all(
            re.search("[a-zA-Z]", text(a)) and len(text(a)) <= 54 for a in anchors
        ):
            continue
        # Aligned label/value pairs can look like a grid, especially in a
        # header block. Do not let one swallow the real table underneath.
        if (
            _METADATA.match(text(line))
            and not any(
                text(a).lower().strip(":") in {"bill to", "buyer", "customer"} for a in anchors[1:]
            )
        ) or any(":" in text(a) for a in anchors):
            continue
        headers = tuple(s for a in anchors if (s := cell(a)))
        if len(headers) != len(anchors):
            continue
        records: list[tuple[Span | None, ...]] = []
        j = i
        while j < len(layout) and len(records) < 1000:
            candidate = layout[j]
            if candidate[0].y - layout[j - 1][0].y > 0.105 or _END.match(text(candidate)):
                break
            parts = groups(candidate)
            if len(parts) < max(2, len(headers) - 1):
                break
            record = _row(parts, anchors)
            if record is None or not any(record):
                break
            records.append(record)
            j += 1
        if not records:
            continue
        numeric = sum(any(c and re.search(r"\d", c.raw) for c in row) for row in records)
        if len(records) == 1 and (
            not numeric
            or not re.search(
                r"\b(?:amount|total|price|cost|qty|quantity|rate|charges|sum)\b", text(line), re.I
            )
        ):
            continue
        if not numeric and (len(headers) < 3 or len(records) < 2):
            continue
        table = Table(page=headers[0].page, headers=headers, rows=tuple(records))
        grids.append(Grid(start, j, table))
        i = j
    return grids
