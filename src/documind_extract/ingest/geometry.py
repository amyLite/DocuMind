"""Table layout uses upright coordinates. Evidence always points to the source."""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from ..schemas import Coordinates, Span


@dataclass(frozen=True)
class Token:
    span: Span
    box: Coordinates

    @property
    def y(self) -> float:
        return (self.box[1] + self.box[3]) / 2

    @property
    def height(self) -> float:
        return self.box[3] - self.box[1]


def rows(tokens: Iterable[Token]) -> Iterator[list[Token]]:
    """Allow small baseline drift across widely separated columns."""
    row: list[Token] = []
    for token in sorted(tokens, key=lambda t: t.y):
        if row and token.y - row[0].y > 0.75 * min(token.height, row[0].height):
            yield sorted(row, key=lambda t: t.box[0])
            row = []
        row.append(token)
    if row:
        yield sorted(row, key=lambda t: t.box[0])


def span_for(tokens: list[Token]) -> Span:
    first = tokens[0].span
    boxes = [t.span.bbox for t in tokens]
    return Span(
        raw=" ".join(t.span.raw for t in tokens),
        page=first.page,
        source=first.source,
        bbox=(
            min(b[0] for b in boxes),
            min(b[1] for b in boxes),
            max(b[2] for b in boxes),
            max(b[3] for b in boxes),
        ),
    )
