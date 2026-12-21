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
    mapped: tuple[str, ...] = ()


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


_MEASUREMENTS = re.compile(r"\b(?:gross|volume|billed|volumetric) kg\b", re.I)
_FINANCIAL_HEADER = re.compile(
    r"\b(?:qty|quantity|rate|price|amount|net|unit cost|line total|units)\b", re.I
)


def _columns(line: Line) -> list[Line]:
    """OCR boxes can already be whole cells, even when gutters are narrow."""
    if (
        3 <= len(line) <= 24
        and all(t.span.source == "ocr" for t in line)
        and len(_FINANCIAL_HEADER.findall(text(line))) >= 2
        and all(re.search("[A-Za-z]", t.span.raw) for t in line)
        and all(b.box[0] >= a.box[2] - 0.004 for a, b in zip(line, line[1:], strict=False))
    ):
        return [[t] for t in line]
    return groups(line)


def _join_fragments(line: Line, anchors: list[Line]) -> list[Line] | None:
    """Rejoin split OCR labels only inside the same printed column."""
    if len(line) <= len(anchors) or not all(t.span.source == "ocr" for t in line):
        return None
    bands: list[Line] = [[] for _ in anchors]
    for token in line:
        x = token.box[0]
        candidates = [j for j, a in enumerate(anchors) if x >= a[0].box[0] - 0.012]
        index = candidates[-1] if candidates else 0
        band = bands[index]
        if band:
            if (
                token.box[0] - band[-1].box[2] > 0.055
                or not re.search(r"[a-zA-Z]", text(band))
                or not re.search(r"[a-zA-Z]", token.span.raw)
            ):
                return None
        band.append(token)
    return bands if all(bands) else None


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
        anchors = _columns(line)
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
            # A second header can follow a one-row measurements grid directly.
            if len(_FINANCIAL_HEADER.findall(text(candidate))) >= 2 and not re.search(
                r"\d", text(candidate)
            ):
                break
            parts = groups(candidate)
            if (
                len(candidate) in (len(headers) - 1, len(headers))
                and all(t.span.source == "ocr" for t in candidate)
                and len(parts) < len(candidate)
            ):
                boxes = [[t] for t in candidate]
                if _row(boxes, anchors):
                    parts = boxes
            if len(candidate) > len(headers) and (joined := _join_fragments(candidate, anchors)):
                parts = joined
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
            or not _MEASUREMENTS.search(text(line))
            and not re.search(
                r"\b(?:amount|total|price|cost|qty|quantity|rate|charges|sum|net [A-Z]{3})\b",
                text(line),
                re.I,
            )
        ):
            continue
        if not numeric and (len(headers) < 3 or len(records) < 2):
            continue
        table = Table(page=headers[0].page, headers=headers, rows=tuple(records))
        grids.append(Grid(start, j, table))
        i = j
    return grids
