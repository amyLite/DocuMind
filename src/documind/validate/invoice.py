"""Reconcile observations with Decimal arithmetic, without filling missing values."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, localcontext

from ..extract.invoice.totals import decimal_places
from ..schemas import Check, Field


@dataclass(frozen=True)
class ManualValue:
    """Human input has no machine source region, especially for missing fields."""

    value: str | Decimal | date
    currency: str | None = None
    candidates: tuple[()] = ()


Item = Mapping[str, Field | ManualValue | None]
REQUIRED = ("invoice_id", "supplier", "issue_date", "currency", "total")


def _money(field: Field | ManualValue | None, currency: str | None) -> Decimal | None:
    if field and currency and field.currency == currency and isinstance(field.value, Decimal):
        return field.value
    return None


def _compare(name: str, actual: Decimal | None, expected: Decimal | None) -> Check:
    if actual is None or expected is None:
        return Check(id=name, outcome="unknown")
    return Check(id=name, outcome="pass" if actual == expected else "fail")


def _adjustments(
    row: Item, base: Decimal, currency: str | None, *, line: bool = False
) -> Decimal | None:
    """Apply signed fees and deduct discounts once, regardless of printed sign."""
    for key in ("discount", "fees"):
        if key not in row or (row[key] is None and not line):
            continue
        if key == "discount" and row.get("discount_included") and not row.get("net_amount"):
            continue
        value = _money(row[key], currency)
        if value is None:
            return None
        base += -abs(value) if key == "discount" else value
    return base


def _invoice_checks(fields: Item, currency: str | None, reasons: list[str]) -> list[Check]:
    subtotal = _money(fields.get("subtotal"), currency)
    total = _money(fields.get("total"), currency)
    adjusted = _adjustments(fields, subtotal, currency) if subtotal is not None else None
    checks = []
    if fields.get("net_amount"):
        net = _money(fields["net_amount"], currency)
        checks.append(_compare("net_sum", net, adjusted))
    else:
        net = adjusted
    tax = _money(fields.get("tax"), currency)
    gross = net
    if not fields.get("tax_included"):
        gross = net + tax if net is not None and tax is not None else None
    checks.append(_compare("invoice_sum", total, gross))
    if fields.get("amount_paid") or fields.get("balance_due"):
        paid = _money(fields.get("amount_paid"), currency)
        balance = _money(fields.get("balance_due"), currency)
        expected = paid + balance if paid is not None and balance is not None else None
        checks.append(_compare("payment_balance", total, expected))
        # A balance alone cannot establish a gross total or a payment. Surface
        # an unexplained difference without treating an omitted payment as zero.
        if fields.get("total") is None and gross is not None and balance is not None:
            if paid is not None:
                checks.append(_compare("calculated_balance", balance, gross - paid))
            elif fields.get("amount_paid") is None and balance != gross:
                reasons.append("unexplained_balance_difference")
    return checks


def _item_checks(
    items: tuple[Item, ...], fields: Item, currency: str | None, reasons: list[str]
) -> list[Check]:
    checks = []
    quantum = Decimal(1).scaleb(-decimal_places(currency))
    amounts = []
    for index, row in enumerate(items, 1):
        amount = _money(row.get("amount"), currency)
        net = _money(row.get("net_amount"), currency)
        for key, cell in row.items():
            if cell is None:
                reasons.append(f"item_{index}_missing_{key}")
            elif cell.value is None:
                reasons.append(f"item_{index}_ambiguous_{key}")
            if cell and cell.currency and cell.currency != currency:
                reasons.append(f"item_{index}_currency_mismatch")
        if "net_amount" in row:
            tax = _money(row.get("tax"), currency)
            expected = net + tax if net is not None and tax is not None else None
            checks.append(_compare(f"item_{index}_gross", amount, expected))
        # A lone amount alongside a separate tax column may be net or gross.
        # Keep both observations, but do not assume a tax basis.
        unclear_tax = "tax" in row and "net_amount" not in row
        if unclear_tax:
            reasons.append(f"item_{index}_unclear_tax_basis")
        if "quantity" in row or "unit_price" in row:
            quantity = row.get("quantity")
            price = _money(row.get("unit_price"), currency)
            calculated = None
            if quantity and quantity.value is not None and price is not None and not unclear_tax:
                calculated = _adjustments(
                    row, Decimal(str(quantity.value)) * price, currency, line=True
                )
                if calculated is not None:
                    calculated = calculated.quantize(quantum, rounding=ROUND_HALF_UP)
            checks.append(
                _compare(f"item_{index}_amount", net if "net_amount" in row else amount, calculated)
            )
        value = net if "net_amount" in row and not fields.get("tax_included") else amount
        if value is not None and amount is not None and not unclear_tax:
            amounts.append(value)
    item_total = sum(amounts, Decimal(0)) if len(amounts) == len(items) else None
    checks.append(_compare("items_sum", _money(fields.get("subtotal"), currency), item_total))
    return checks


def validate_invoice(
    fields: Item, items: tuple[Item, ...] = ()
) -> tuple[tuple[Check, ...], tuple[str, ...]]:
    reasons = ["uncalibrated_policy"]
    for key, field in fields.items():
        if field is None and key in REQUIRED:
            reasons.append(f"missing_{key}")
        elif field is not None and field.value is None:
            reasons.append(f"conflicting_{key}" if field.candidates else f"ambiguous_{key}")

    code = fields.get("currency")
    currency = code.value if code and isinstance(code.value, str) else None
    with localcontext() as context:
        context.prec = 50
        checks = _invoice_checks(fields, currency, reasons)
        if items:
            checks.extend(_item_checks(items, fields, currency, reasons))
    reasons.extend(f"{check.id}_mismatch" for check in checks if check.outcome == "fail")
    return tuple(checks), tuple(dict.fromkeys(reasons))
