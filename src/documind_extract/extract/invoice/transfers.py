"""Identify repeated, explicit references to earlier pages in a summary grid."""

import re
from dataclasses import dataclass

from ...schemas import Span, Table
from .totals import parse_amount

_PAGE = re.compile(r"(?:page|p\.) *(\d{1,2})", re.I)


@dataclass(frozen=True)
class Transfer:
    page: int
    labels: tuple[str, ...]
    amount: Span
    currency: str | None


def transfers(table: Table, columns: list[str]) -> list[Transfer]:
    """Only one source column and one monetary column may participate."""
    if table.page < 3 or len(table.rows) < 2 or len(columns) > 12:
        return []
    if {"quantity", "unit_price", "net_amount", "qty", "rate"} & set(columns):
        return []
    sources: dict[int, list[tuple[int, int]]] = {}
    for i, cells in enumerate(table.rows):
        for j, cell in enumerate(cells):
            if cell and (match := _PAGE.fullmatch(cell.raw)) and 0 < int(match[1]) < table.page:
                sources.setdefault(j, []).append((i, int(match[1])))
    if len(sources) != 1:
        return []
    source, rows = next(iter(sources.items()))
    if len({p for _, p in rows}) < 2:
        return []
    amounts = [
        j
        for j, key in enumerate(columns)
        if key == "amount"
        or (
            re.fullmatch("[A-Z]{3}", table.headers[j].raw)
            and all(
                (cell := table.rows[i][j]) and parse_amount(cell.raw)[0] is not None
                for i, _ in rows
            )
        )
    ]
    if len(amounts) != 1:
        return []
    index = amounts[0]
    code = table.headers[index].raw if columns[index] != "amount" else None
    result = []
    for i, page in rows:
        row = table.rows[i]
        value = row[index]
        if value:
            labels = tuple(
                c.raw.casefold() for j, c in enumerate(row) if c and j not in (source, index)
            )
            result.append(Transfer(page, labels, value, code))
    return result
