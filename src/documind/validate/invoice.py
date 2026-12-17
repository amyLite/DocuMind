"""Exact reconciliation for simple tax-exclusive invoice summaries."""

from decimal import Decimal, localcontext

from ..schemas import Check, Field

REQUIRED = ("invoice_id", "supplier", "issue_date", "currency", "total")


def _sum_check(name: str, a: Field | None, b: Field | None, result: Field | None) -> Check:
    if (
        a is None
        or b is None
        or result is None
        or not isinstance(a.value, Decimal)
        or not isinstance(b.value, Decimal)
        or not isinstance(result.value, Decimal)
        or not a.currency
        or not a.currency == b.currency == result.currency
    ):
        return Check(id=name, outcome="unknown")
    # Allow a carry and cents even when the caller uses a low precision context.
    with localcontext() as context:
        context.prec = 28
        matches = a.value + b.value == result.value
    return Check(id=name, outcome="pass" if matches else "fail")


def validate_invoice(fields: dict[str, Field | None]) -> tuple[tuple[Check, ...], tuple[str, ...]]:
    reasons = ["uncalibrated_policy"]
    for key, field in fields.items():
        if field is None and key in REQUIRED:
            reasons.append(f"missing_{key}")
        elif field is not None and field.value is None:
            reasons.append(f"conflicting_{key}" if field.candidates else f"ambiguous_{key}")

    checks = [_sum_check("invoice_sum", fields["subtotal"], fields["tax"], fields["total"])]
    if fields["amount_paid"] or fields["balance_due"]:
        checks.append(
            _sum_check(
                "payment_balance", fields["amount_paid"], fields["balance_due"], fields["total"]
            )
        )
    reasons.extend(f"{check.id}_mismatch" for check in checks if check.outcome == "fail")
    return tuple(checks), tuple(reasons)
