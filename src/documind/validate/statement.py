"""Independent checks for transaction continuity and the closing balance."""

from datetime import date
from decimal import Decimal, localcontext
from itertools import groupby

from ..extract.statement.account import REQUIRED
from ..schemas import Check
from .common import Item, compare, money


def _date(row: Item, key: str = "posting_date") -> date | None:
    cell = row.get(key)
    return cell.value if cell and isinstance(cell.value, date) else None


def _running(
    order: list[int],
    opening: Decimal | None,
    amounts: list[Decimal | None],
    balances: list[Decimal | None],
) -> list[Check]:
    checks: list[Check] = []
    previous = opening
    for i in order:
        amount = amounts[i]
        expected = previous + amount if previous is not None and amount is not None else None
        checks.append(
            compare(
                f"transaction_{i + 1}_balance",
                balances[i],
                expected,
                "Previous balance + signed amount" if checks else "Opening balance + signed amount",
            )
        )
        # Restart at the printed balance so a single gap doesn't taint later rows.
        previous = balances[i]
    return checks


def _order(
    rows: tuple[Item, ...],
    opening: Decimal | None,
    amounts: list[Decimal | None],
    balances: list[Decimal | None],
    reasons: list[str],
) -> list[Check]:
    printed = list(range(len(rows)))
    dates = [_date(row) for row in rows]
    known = [d for d in dates if d is not None]
    ascending = known == sorted(known)
    descending = known == sorted(known, reverse=True)
    candidates = [printed]
    if not ascending and not descending:
        reasons.append("inconsistent_transaction_order")
    elif descending:
        # Some banks reverse all entries, others reverse only the date groups.
        # Keep original indices for evidence, corrections and check identifiers.
        groups = [list(g) for _, g in groupby(printed, key=lambda i: dates[i])]
        candidates = [printed[::-1], [i for group in reversed(groups) for i in group]]
    attempts = [
        _running(list(order), opening, amounts, balances)
        for order in dict.fromkeys(tuple(c) for c in candidates)
    ]

    def score(checks: list[Check]) -> tuple[int, int]:
        return (sum(c.outcome == "pass" for c in checks), -sum(c.outcome == "fail" for c in checks))

    best = max(attempts, key=score)
    if sum(score(c) == score(best) for c in attempts) > 1:
        reasons.append("ambiguous_transaction_order")
        return [Check(id=f"transaction_{i + 1}_balance", outcome="unknown") for i in printed]
    return best


def validate_statement(
    fields: Item, transactions: tuple[Item, ...], warnings: tuple[str, ...] = ()
) -> tuple[tuple[Check, ...], tuple[str, ...]]:
    reasons = ["uncalibrated_policy", *warnings]
    for key in REQUIRED:
        cell = fields.get(key)
        if not cell:
            reasons.append(f"missing_{key}")
        elif cell.value is None:
            reasons.append(("conflicting_" if cell.candidates else "ambiguous_") + key)
    code = fields.get("currency")
    currency = code.value if code and isinstance(code.value, str) else None
    start, end = _date(fields, "period_start"), _date(fields, "period_end")
    if start and end and start > end:
        reasons.append("invalid_statement_period")
    if not transactions:
        reasons.append("missing_transactions")
    for i, row in enumerate(transactions, 1):
        for key in ("posting_date", "description", "amount", "balance", "value_date"):
            if key == "value_date" and key not in row:
                continue
            cell = row.get(key)
            if not cell or cell.value is None:
                reasons.append(f"transaction_{i}_{'ambiguous' if cell else 'missing'}_{key}")
        posted = _date(row)
        if posted and ((start and posted < start) or (end and posted > end)):
            reasons.append(f"transaction_{i}_outside_period")
    if any(
        cell and cell.currency and cell.currency != currency
        for row in (fields, *transactions)
        for cell in row.values()
    ):
        reasons.append("mixed_or_unresolved_currency")
    opening = money(fields.get("opening_balance"), currency)
    closing = money(fields.get("closing_balance"), currency)
    amounts = [money(row.get("amount"), currency) for row in transactions]
    balances = [money(row.get("balance"), currency) for row in transactions]
    with localcontext() as context:
        context.prec = 50
        checks = _order(transactions, opening, amounts, balances, reasons)
        expected = opening if amounts else None
        for amount in amounts:
            expected = expected + amount if expected is not None and amount is not None else None
        checks.append(
            compare("closing_balance", closing, expected, "Opening balance + all signed amounts")
        )
        count = fields.get("transaction_count")
        if count:
            # Missing offsetting debits and credits can leave both balances correct.
            value = count.value
            observed = (
                Decimal(value)
                if isinstance(value, str)
                and value.isascii()
                and value.isdigit()
                and len(value) <= 6
                else None
            )
            checks.append(
                compare(
                    "transaction_count",
                    observed,
                    Decimal(len(transactions)),
                    "Number of extracted transactions",
                )
            )
    reasons.extend(c.id + "_mismatch" for c in checks if c.outcome == "fail")
    return tuple(checks), tuple(dict.fromkeys(reasons))
