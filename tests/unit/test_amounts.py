from decimal import Decimal

import pytest

from documind_extract.extract.invoice.totals import parse_amount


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


@pytest.mark.parametrize(
    ("raw", "currency", "expected"),
    [
        ("12.345", "KWD", Decimal("12.345")),
        ("12.345", "USD", None),
        ("1.00", "JPY", None),
        ("−450", "JPY", Decimal("-450")),
        ("(AED 8.00)", "AED", Decimal("-8.00")),
        ("(-8.00)", "AED", None),
        ("1,234", "AED", None),
        ("1.2.3", "USD", None),
    ],
)
def test_currency_precision_and_signs(raw, currency, expected):
    assert parse_amount(raw, currency)[0] == expected
