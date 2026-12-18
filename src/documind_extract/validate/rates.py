"""Small, closed set of operations for explicitly stated rates and allowances."""

import re
from dataclasses import dataclass
from decimal import Decimal

from ..extract.invoice.totals import parse_amount
from .common import Item

NUM = r"\d{1,10}(?:\.\d{1,3})?"
_SMALL = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7}


def text(row: Item, key: str) -> str:
    field = row.get(key)
    if field and isinstance(field.value, str) and len(field.value) <= 1200:
        return " ".join(field.value.split())
    return ""


@dataclass(frozen=True)
class Rate:
    price: Decimal
    free: int = 0
    max_units: int | None = None
    ceiling: Decimal | None = None

    def charge(self, units: Decimal) -> Decimal:
        count = max(Decimal(0), units - self.free)
        if self.max_units is not None:
            count = min(count, Decimal(self.max_units))
        cost = count * self.price
        return cost if self.ceiling is None else min(cost, self.ceiling)


def parse_storage(clause: str) -> Rate | None:
    match = re.fullmatch(
        rf"storage first (\d{{1,3}}|{'|'.join(_SMALL)}) days? free[.,] "
        rf"(?:additional|extra) days cost ({NUM}) each,? capped at ({NUM}) "
        r"per (?:awb|air waybill)\.?",
        clause.casefold(),
    )
    if not match:
        return None
    free = int(match[1]) if match[1].isdigit() else _SMALL[match[1]]
    return Rate(Decimal(match[2]), free, ceiling=Decimal(match[3]))


def parse_services(clause: str) -> dict[tuple[str, str], Rate]:
    """A trailing restriction invalidates the clause unless it is understood in full."""
    result: dict[tuple[str, str], Rate] = {}
    clause = re.sub(r"^special services +", "", clause.casefold()).rstrip(".")
    for entry in re.split(r"\. +", clause):
        match = re.fullmatch(
            rf"([a-z][a-z -]{{0,48}}) ({NUM}) */ *([a-z]+)"
            r"(?:, maximum (\d{1,4}) billable hours per (?:awb|air waybill))?",
            entry,
        )
        if not match or (match[4] and match[3] not in {"hr", "hour"}):
            return {}
        key = (match[1], match[3])
        if key in result:
            return {}
        result[key] = Rate(Decimal(match[2]), max_units=int(match[4]) if match[4] else None)
    return result


def freight_rates(clause: str) -> dict[str, Decimal]:
    found: dict[str, Decimal] = {}
    match = re.fullmatch(r"base freight (.+)\. apply register weights only\.?", clause.casefold())
    if not match:
        return {}
    for entry in re.split(r"\. +", match[1]):
        price = re.fullmatch(rf"([a-z ,'-]+) ({NUM}) */ *kg", entry)
        if not price:
            return {}
        for place in re.split(r", +| +and +", price[1]):
            if not place or place in found:
                return {}
            found[place] = Decimal(price[2])
    return found


def credits(clause: str, currency: str | None) -> dict[str, Decimal]:
    match = re.fullmatch(r"credits deduct (?:both )?(.+) from service charges\.?", clause, re.I)
    amounts: dict[str, Decimal] = {}
    if match:
        for part in re.split(r", +| +and +", match[1]):
            credit = re.fullmatch(r"([\w-]+) \(([\d,.]+)\)", part)
            if not credit or credit[1] in amounts:
                return {}
            amount, _ = parse_amount(credit[2], currency)
            if amount is None:
                return {}
            amounts[credit[1]] = -amount
    return amounts
