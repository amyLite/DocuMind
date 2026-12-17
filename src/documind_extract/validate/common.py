"""Shared evidence and arithmetic for financial checks."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from ..schemas import Calculation, Check, Field


@dataclass(frozen=True)
class ManualValue:
    """Human input has no machine source region, especially for missing fields."""

    value: str | Decimal | date
    currency: str | None = None
    candidates: tuple[()] = ()
    # Retain row membership for page subtotals after a human correction.
    page: int | None = None


Item = Mapping[str, Field | ManualValue | None]


def money(field: Field | ManualValue | None, currency: str | None) -> Decimal | None:
    if field and currency and field.currency == currency and isinstance(field.value, Decimal):
        return field.value
    return None


def compare(name: str, actual: Decimal | None, expected: Decimal | None, basis: str) -> Check:
    if actual is None or expected is None:
        return Check(id=name, outcome="unknown")
    if actual == expected:
        return Check(id=name, outcome="pass")
    return Check(
        id=name,
        outcome="fail",
        calculation=Calculation(
            expected=format(expected, "f"), difference=format(expected - actual, "f"), basis=basis
        ),
    )
