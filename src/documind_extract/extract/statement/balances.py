"""Deposit account signs. A column or suffix may supply the direction, never a guess."""

import re
from decimal import Decimal

from ...schemas import Field, Span
from ..invoice.totals import parse_amount


def money(span: Span, currency: str | None, column: str = "amount") -> Field:
    raw = span.raw.strip().replace("−", "-")
    direction = re.fullmatch(r"(?:(DR|CR) *)?(.+?)(?: *(DR|CR))?", raw, re.I)
    assert direction
    before, number, after = direction.groups()
    value, code = parse_amount(number, currency)
    signs = set()
    for marker in (before, after):
        if marker:
            signs.add(-1 if marker.upper() == "DR" else 1)
    if column in ("debit", "credit"):
        signs.add(-1 if column == "debit" else 1)
    if re.search(r"[-(]", number):
        signs.add(-1)
    if "+" in number:
        signs.add(1)
    if len(signs) > 1:
        value = None
    elif value is not None and -1 in signs:
        value = -abs(value)
    return Field(**span.model_dump(), kind="money", value=value, currency=code or currency)


def movement(cells: dict[str, Span], currency: str | None) -> Field | None:
    observed = [
        money(cells[k], currency, k)
        for k in ("debit", "credit", "amount")
        if k in cells and cells[k].raw not in {"-", "—", "–"}
    ]
    nonzero = [f for f in observed if f.value != Decimal(0)]
    if len(nonzero) > 1:
        return nonzero[0].model_copy(
            update={
                "value": None,
                "candidates": tuple(
                    Span(**f.model_dump(include=set(Span.model_fields))) for f in nonzero[1:]
                ),
            }
        )
    return (nonzero or observed)[0] if observed else None
