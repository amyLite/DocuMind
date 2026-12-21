"""Independent pencil calculations for the fictional six-page development set.

Rows use positive amounts for deposits and signed amounts for journal lines.
The printed matrix totals 349 + 80. Contract totals are 312 + 78.
Services sum to 340 printed, 325 allowed. Journal nets 48 printed, 15 allowed.
"""

from decimal import Decimal
from typing import NamedTuple


class Finding(NamedTuple):
    ref: str
    field: str
    rule: str
    printed: Decimal
    expected: Decimal
    currency: str = "USD"


def mark(ref: str, field: str, rule: str, actual: int, expected: int) -> Finding:
    return Finding(ref, field, rule, Decimal(actual), Decimal(expected))


ISSUES = (
    mark("AB10", "freight", "tier", 240, 220),
    mark("AB10", "fuel", "zone", 70, 60),
    mark("AB10", "handling", "pieces", 15, 12),
    mark("AB10", "screening", "bounds", 24, 20),
    mark("BC20", "freight", "tier", 35, 40),
    mark("BC20", "fuel", "zone", 20, 15),
    mark("BC20", "handling", "pieces", 21, 18),
    mark("BC20", "screening", "bounds", 4, 5),
    mark("W1", "amount", "blocks", 90, 45),
    mark("W2", "amount", "blocks", 45, 135),
    mark("W3", "amount", "hours", 60, 40),
    mark("W4", "amount", "hours", 20, 40),
    mark("W6", "amount", "duplicate", 10, 0),
    mark("W7", "amount", "included", 5, 0),
    mark("W8", "amount", "blocks", 90, 45),
    mark("J1", "amount", "fx", 30, 25),
    mark("J2", "amount", "credit", 10, -10),
    mark("J3", "amount", "reversal", 8, 0),
    mark("J4", "amount", "discount", -4, -6),
    mark("J5", "amount", "debit", 4, 6),
    mark("invoice", "services_carried", "carry", 345, 340),
    mark("invoice", "amount_paid", "deposit", 20, 30),
    mark("invoice", "balance_due", "balance", 804, 802),
)
PAYABLE = Decimal("700.00")  # 390 + 325 + 15 - 30
