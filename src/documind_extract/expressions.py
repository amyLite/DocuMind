"""Bounded, source-preserving arithmetic evidence. Never evaluate document code."""

import re
from dataclasses import dataclass
from decimal import Decimal

from .schemas import Table

_LITERAL = r"[0-9]{1,12}(?:\.[0-9]{1,6})?"
_PRODUCT = re.compile(
    rf"(?:(?P<fx>[A-Z]{{3}}) +)?(?P<count>{_LITERAL})"
    rf"(?: +(?P<unit>[a-zA-Z]{{1,20}}(?:\(s\))?))?"
    rf" *(?P<operator>×|(?<![a-zA-Z])[xX]|\*|@| at ) *(?P<rate>{_LITERAL})"
)


@dataclass(frozen=True)
class Product:
    quantity: Decimal
    unit: str
    price: Decimal
    currency: str


def product(raw: str) -> Product | None:
    """Accept a complete product, with no trailing qualifications or partial numbers."""
    if len(raw) > 96:
        return None
    match = _PRODUCT.fullmatch(raw.strip())
    if not match:
        return None
    return Product(
        Decimal(match["count"]),
        (match["unit"] or "").casefold(),
        Decimal(match["rate"]),
        match["fx"] or "",
    )


def has_product_column(table: Table, columns: list[str]) -> bool:
    """Preserve the whole grid when a separate cell contains a calculation."""
    if "amount" not in columns or {"quantity", "unit_price"} & set(columns):
        return False
    return any(
        c and product(c.raw)
        for row in table.rows[:32]
        for k, c in zip(columns, row, strict=True)
        if k not in {"amount", "description", "id", "sku", "line_number"}
    )
