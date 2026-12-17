from decimal import Decimal

import pytest

from documind.extract.invoice.totals import parse_amount


@pytest.mark.parametrize(
    ("raw", "expected", "code"),
    [
        ("-23.50 AED", "-23.50", "AED"),
        ("0.00", "0.00", None),
        ("USD 1,234,567.83", "1234567.83", "USD"),
        ("-0.01", "-0.01", None),
    ],
)
def test_money(raw: str, expected: str, code: str | None) -> None:
    assert parse_amount(raw) == (Decimal(expected), code)


@pytest.mark.parametrize("raw", ["1.000,00", "9,95", "12.3.4", "1 2", "USD 3 EUR", "NaN"])
def test_ambiguous_amounts(raw: str) -> None:
    assert parse_amount(raw)[0] is None
