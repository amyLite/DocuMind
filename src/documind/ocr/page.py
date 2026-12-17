"""Expose OCR lines through the same pattern searches as native PDF pages."""

import re
from collections.abc import Iterator
from typing import Literal, Protocol

from ..schemas import BoundingBox, Span
from .base import Word
from .preprocess import Transform


class SearchPage(Protocol):
    number: int
    text: str
    method: Literal["native", "ocr", "mixed"]

    def find(self, pattern: str, group: int = 1) -> Iterator[Span]: ...


def lines(words: list[Word]) -> list[list[Word]]:
    """Cluster by vertical overlap so labels and right-aligned values stay together."""
    rows: list[list[Word]] = []
    for word in sorted(words, key=lambda w: (w.box[1] + w.box[3]) / 2):
        top, bottom = word.box[1], word.box[3]
        if rows:
            _, a, _, b = rows[-1][0].box
            if min(bottom, b) - max(top, a) >= min(bottom - top, b - a) * 0.5:
                rows[-1].append(word)
                continue
        rows.append([word])
    return [sorted(row, key=lambda w: w.box[0]) for row in rows]


class OcrPage:
    def __init__(
        self, number: int, words: list[Word], transform: Transform, native: SearchPage | None = None
    ):
        self.number = number
        self.transform = transform
        self.native = native
        self.method: Literal["native", "ocr", "mixed"] = "mixed" if native else "ocr"
        self.rows = lines(words)
        self.labels = [" ".join(w.text for w in row) for row in self.rows]
        self.text = (native.text + "\n" if native else "") + "\n".join(self.labels)
        self.scores: dict[BoundingBox, float] = {}

    def find(self, pattern: str, group: int = 1) -> Iterator[Span]:
        if self.native:
            yield from self.native.find(pattern, group)
        regex = re.compile(pattern, re.I | re.M | re.ASCII)
        for line, row in zip(self.labels, self.rows, strict=True):
            match = regex.search(line)
            if not match:
                continue
            start, end = match.span(group)
            selected = []
            offset = 0
            for word in row:
                if offset < end and offset + len(word.text) > start:
                    selected.append(word)
                offset += len(word.text) + 1
            if not selected:
                continue
            box = self.transform.inverse(
                (
                    min(w.box[0] for w in selected),
                    min(w.box[1] for w in selected),
                    max(w.box[2] for w in selected),
                    max(w.box[3] for w in selected),
                )
            )
            if box[0] >= box[2] or box[1] >= box[3]:
                continue
            self.scores[box] = min(w.score for w in selected)
            yield Span(raw=match[group], page=self.number, bbox=box, source="ocr")
