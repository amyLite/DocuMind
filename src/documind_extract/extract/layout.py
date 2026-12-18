"""Segment upright tokens without changing the source coordinates or reading order."""

import re
from dataclasses import dataclass

from ..ingest.geometry import Token, rows, span_for
from ..schemas import Span

Line = list[Token]
_SIDEBAR = re.compile(
    r"invoice (?:no\.?|number|id)|issued|issue date|currency|order|due(?: date| .*)?", re.I
)
_FOLIO = re.compile(r"(?:page +)?\d{1,3} *(?:/|of) *\d{1,3}", re.I)


def text(line: Line) -> str:
    return " ".join(t.span.raw for t in line)


def groups(line: Line, gap: float = 0.022) -> list[Line]:
    parts: list[Line] = []
    for word in line:
        if not parts or word.box[0] - parts[-1][-1].box[2] > gap:
            parts.append([])
        parts[-1].append(word)
    return parts


@dataclass
class Sections:
    body: list[Line]
    sidebar: list[Line]
    footer: list[Line]


def segment(lines: list[Line]) -> Sections:
    """Find a persistent vertical gutter beside stacked labels, on either margin."""
    if len(lines) < 7:
        return Sections(lines, [], [])
    sidebar: list[Line] = []
    # Join overlapping horizontal intervals. Exclude running titles and folios
    # when locating gutters, since they may span the entire page.
    bands: list[list[float]] = []
    for left, right in sorted(
        (t.box[0], t.box[2]) for line in lines if 0.16 < line[0].y < 0.89 for t in line
    ):
        if not bands or left - bands[-1][1] > 0.035:
            bands.append([left, right])
        else:
            bands[-1][1] = max(right, bands[-1][1])
    # Test the outermost gutters first, so right-aligned totals stay in the body.
    for first, second in sorted(
        zip(bands, bands[1:], strict=False), key=lambda pair: min(pair[0][1], 1 - pair[1][0])
    ):
        cut = (first[1] + second[0]) / 2
        if 0.32 < cut < 0.68:
            continue
        left_side = cut < 0.5
        side = []
        body = []
        for line in lines:
            block = [w for w in line if ((w.box[0] + w.box[2]) / 2 < cut) == left_side]
            if block:
                side.append(block)
            if len(block) < len(line):
                body.append(line[len(block) :] if left_side else line[: len(line) - len(block)])
        labels = {text(row).casefold() for row in side if _SIDEBAR.fullmatch(text(row))}
        if len(labels) >= 3 and len(body) >= 4 and len(side) > len(labels):
            # Cluster again after removing the sidebar. A nearby sidebar label can
            # split an OCR row even when all its body cells share a baseline.
            sidebar = list(rows(t for group in side for t in group))
            lines = list(rows(t for group in body for t in group))
            break
    footer = [
        row
        for row in lines
        if row[0].y > 0.91
        and (
            _FOLIO.fullmatch(text(row))
            or (row[0].y > 0.94 and not re.search(r"\d[.,]\d{2}\b", text(row)))
        )
    ]
    if footer:
        lines = [row for row in lines if row[0].y <= 0.91 or row not in footer]
    return Sections(lines, sidebar, footer)


def cell(words: Line) -> Span | None:
    if not words or len({t.span.source for t in words}) > 1:
        return None
    return words[0].span if len(words) == 1 else span_for(words)
