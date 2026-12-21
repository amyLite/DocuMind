"""Validate the printed multiplication independently of contractual entitlements."""

import re
from collections import defaultdict
from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal

from ..expressions import Product, product
from ..schemas import Check
from .common import Item, compare, money
from .rates import text

_IGNORE = re.compile(
    r"(?:^|_)(?:id|sku|part|number|reference|code|size|dimensions?|measurements?|"
    r"estimate|previous|example|proposed|discount|tax|vat|rebate|credit|adjustment)(?:_|$)"
)
_BASIS = re.compile(r"(?:^|_)(?:basis|calculation|extension|pricing|computation|formula)(?:_|$)")
_MODIFIER = re.compile(
    r"\b(?:minimum|maximum|cap|capped|limit|floor|ceiling|free|complimentary|"
    r"included|waived|allowance|discount|rebate|up to|at most|no (?:fee|charge))\b",
    re.I,
)


def candidate(row: Item) -> tuple[str, Product] | None:
    if (
        "amount" not in row
        or {"quantity", "unit_price", "net_amount", "tax", "fees", "discount"} & row.keys()
    ):
        return None
    found = []
    for key, field in row.items():
        if (
            key in ("description", "amount")
            or not field
            or not isinstance(field.value, str)
            or _IGNORE.search(key)
        ):
            continue
        value = product(field.value)
        if value and not field.candidates:
            found.append((key, value))
    return found[0] if len(found) == 1 else None


_REFERENCE = re.compile(r"\b[A-Z]{2,10}-[0-9]{2,12}\b")


def _qualified(
    index: int,
    description: str,
    unit: str,
    printed: Decimal,
    clauses: list[str],
    owners: dict[str, set[int]],
) -> bool:
    """A printed limit or a potentially applicable adjustment blocks a gross suggestion."""
    tokens = set(re.findall("[a-z]{3,}", description.lower() + " " + unit))
    for body in clauses:
        if not _MODIFIER.search(body):
            continue
        # A term for another service can still disclose the exact ceiling
        # or floor. Never suggest undoing that limit on a label guess.
        if any(
            Decimal(x) == printed for x in re.findall(r"\b[0-9]{1,12}(?:\.[0-9]{1,6})?\b", body)
        ):
            return True
        # Only exclude a referenced adjustment if each reference belongs
        # to exactly one other charge. Unresolved scope requires review.
        refs = set(_REFERENCE.findall(body))
        if refs:
            if all(len(owners.get(ref, set())) == 1 and index not in owners[ref] for ref in refs):
                continue
            return True
        if re.search(
            r"\b(?:all (?:charges|services|items)|every (?:charge|service|item))\b", body, re.I
        ):
            return True
        if tokens.intersection(re.findall("[a-z]{3,}", body.lower())):
            return True
        if not re.match(r"^[A-Z]?\d{1,3}[.)]? +[a-zA-Z]", body):
            return True
    return False


def extensions(
    fields: Item, items: Sequence[Item], currency: str | None, quantum: Decimal
) -> dict[int, Check]:
    """Require an explicit basis or independent, repeated column evidence."""
    if not currency:
        return {}
    evidence = {}
    support: dict[tuple[int | None, str], set[tuple[Decimal, Decimal]]] = defaultdict(set)
    for i, row in enumerate(items, 1):
        pair = candidate(row)
        amount = row.get("amount")
        if not pair or not amount:
            continue
        key, expr = pair
        printed = money(amount, currency)
        if printed is None or amount.candidates or printed < 0 or expr.currency:
            continue
        expected = (expr.quantity * expr.price).quantize(quantum, rounding=ROUND_HALF_UP)
        group = (amount.page, key)
        if expected == printed and expected:
            support[group].add((expr.quantity, expr.price))
        evidence[i] = (group, expr, printed, expected)
    if not evidence:
        return {}
    clauses = [
        text(fields, k)
        for k in fields
        if k.startswith(("condition_", "terms_", "contract_", "tariff_"))
    ]
    owners: dict[str, set[int]] = defaultdict(set)
    if any(_REFERENCE.search(body) for body in clauses):
        for i, row in enumerate(items, 1):
            for k in row:
                for ref in _REFERENCE.findall(text(row, k)):
                    owners[ref].add(i)
    results = {}
    for i, (group, expr, printed, expected) in evidence.items():
        _, key = group
        if not _BASIS.search(key) and len(support[group]) < 2:
            continue
        row = items[i - 1]
        service = text(row, "description")
        if not service or _MODIFIER.search(service):
            continue
        name = f"item_{i}_amount__product"
        if expected != printed and (
            _qualified(i, service, expr.unit, printed, clauses, owners)
            or any(
                _IGNORE.search(k) and re.search("tax|discount|rebate|credit|adjustment", k)
                for k in row
            )
        ):
            results[i] = Check(id=name, outcome="unknown")
            continue
        basis = f"Printed calculation · {text(row, key)}"
        results[i] = compare(name, printed, expected, basis)
    return results
