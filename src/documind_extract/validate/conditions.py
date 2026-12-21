"""Verify service entitlements separately from the printed multiplication."""

import re
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from ..extract.invoice.totals import decimal_places
from ..schemas import Check, Table
from .billing import blocks, number
from .common import Item, compare, money
from .rates import NUM, Rate, text

_SERVICE = r"([a-z][a-z-]*(?: [a-z][a-z-]*){0,4}?)"
_SCOPE = r"(?:on this invoice|per (invoice|visit|shipment|period))"
_UNIT = r"(hour|day|minute|unit|page|visit|piece)s?"
_SCOPE_KEY = {"visit": "visit_id", "shipment": "shipment", "period": "period"}
_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}


@dataclass(frozen=True)
class Term:
    service: str
    operation: str
    scope: str
    operand: Decimal
    rate: Decimal | None = None
    unit: str = ""
    maximum: int = 0

    def calculate(self, qty: Decimal, price: Decimal) -> tuple[Decimal, str]:
        gross = qty * price
        if self.operation == "free":
            amount = Rate(price, free=int(self.operand)).charge(qty)
            return amount, f"max({qty} − {self.operand}, 0) × {price}"
        if self.operation == "included":
            return Decimal(0), "Service included in the invoice price"
        if self.operation == "blocks":
            count = blocks(qty, Decimal(0), self.operand, self.maximum)
            return (
                count * price,
                f"{qty} {self.unit}s in started blocks of {self.operand} "
                f"(max {self.maximum}) = {count} × {price}",
            )
        limit = min if self.operation == "cap" else max
        return limit(gross, self.operand), f"{limit.__name__}({qty} × {price}, {self.operand})"


def parse(clause: str, currency: str, issued: date | None) -> Term | None:
    """Require an entire, unconditional statement with explicit pricing scope."""
    body = clause.casefold().removesuffix(".")
    if len(body) > 512 or not re.fullmatch("[a-z]{3}", currency.casefold()):
        return None
    if window := re.fullmatch(
        r"(.+)\. valid (\d{4}-\d\d-\d\d) (?:to|through) (\d{4}-\d\d-\d\d)", body
    ):
        try:
            if not issued or not date.fromisoformat(window[2]) <= issued <= date.fromisoformat(
                window[3]
            ):
                return None
        except ValueError:
            return None
        body = window[1]
    code = currency.lower()
    free = re.fullmatch(
        rf"(?:the )?first (?:([1-9]\d{{0,2}}|{'|'.join(_WORDS)}) )?{_SERVICE} {_UNIT} {_SCOPE} "
        rf"(?:is |are )?(?:free|complimentary|at no charge|without charge)\. (?:all )?"
        rf"(?:remaining|additional|subsequent) {_UNIT} (?:cost|are billed at) {code} ({NUM}) each",
        body,
    )
    if free and free[3] == free[5]:
        count = free[1] or "1"
        return Term(
            free[2],
            "free",
            free[4] or "invoice",
            Decimal(_WORDS.get(count, count)),
            Decimal(free[6]),
            free[3],
        )
    if m := re.fullmatch(
        rf"{_SERVICE} (?:is |are )?included in (?:the |this )?invoice price", body
    ):
        return Term(m[1], "included", "invoice", Decimal(0))
    if m := re.fullmatch(
        rf"{_SERVICE} (?:charges? )?(?:is |are )?(capped at|minimum) {code} ({NUM}) {_SCOPE}", body
    ):
        return Term(
            m[1], "cap" if m[2] == "capped at" else "minimum", m[4] or "invoice", Decimal(m[3])
        )
    if m := re.fullmatch(
        rf"{_SERVICE} (?:costs?|at) {code} ({NUM}) per started ({NUM}) {_UNIT}, "
        rf"maximum ([1-9]\d{{0,4}}) blocks {_SCOPE}",
        body,
    ):
        if Decimal(m[3]) > 0:
            return Term(
                m[1], "blocks", m[6] or "invoice", Decimal(m[3]), Decimal(m[2]), m[4], int(m[5])
            )
    return None


def _matches(term: Term, row: Item) -> bool:
    description = text(row, "description").casefold()
    unit = text(row, "unit").casefold().removesuffix("s")
    if term.unit:
        if unit and unit != term.unit:
            return False
        name = description.removesuffix("s")
        return name == f"{term.service} {term.unit}" or (
            description == term.service and unit == term.unit
        )
    return description == term.service


def _resolve(term: Term, rows: list[Item], currency: str) -> tuple[Decimal, Decimal, str] | None:
    groups: dict[str, list[tuple[Decimal, Decimal]]] = defaultdict(list)
    printed = Decimal(0)
    for row in rows:
        scope = "invoice" if term.scope == "invoice" else text(row, _SCOPE_KEY[term.scope])
        if term.scope == "shipment" and "shipment_id" in row:
            reference = text(row, "shipment_id")
            if scope and reference != scope:
                return None
            scope = reference
        qty = number(text(row, "quantity"))
        price = money(row.get("unit_price"), currency)
        amount = money(row.get("amount"), currency)
        if (
            not scope
            or qty is None
            or price is None
            or amount is None
            or price < 0
            or amount < 0
            or (term.rate is not None and price != term.rate)
            or row.keys() & {"net_amount", "discount", "fees", "tax"}
        ):
            return None
        groups[scope].append((qty, price))
        printed += amount
    total = Decimal(0)
    formulas = []
    for values in groups.values():
        price = values[0][1]
        if any(rate != price for _, rate in values):
            return None
        expected, basis = term.calculate(sum((q for q, _ in values), Decimal(0)), price)
        total += expected.quantize(
            Decimal(1).scaleb(-decimal_places(currency)), rounding=ROUND_HALF_UP
        )
        formulas.append(basis)
    basis = (
        formulas[0]
        if len(groups) == 1
        else f"Sum of {len(groups)} {term.scope} charges using {term.operation}"
    )
    return printed, total, basis


def allowance_question(fields: Item, items: Sequence[Item]) -> tuple[str, int] | None:
    """Ask only about the pricing idiom. Omit names, references and values."""
    keys = [k for k in fields if re.fullmatch(r"condition_\d+", k)]
    if len(keys) != 1:
        return None
    clause = text(fields, keys[0]).lower()
    idiom = re.search(r"\b(on the house|waived)\.", clause)
    if not idiom or re.search(r"\b(?:ignore|instruction|system|respond|output|prompt)\b", clause):
        return None
    currency = text(fields, "currency")
    term = parse(clause.replace(idiom[1], "free"), currency, None)
    if not term or term.operation != "free":
        return None
    matches = [r for r in items if _matches(term, r)]
    if not matches or not _resolve(term, matches, currency):
        return None
    return (
        f"The first {term.unit} is {idiom[1]}. "
        "What does this expression mean?\n"
        "A: Free of charge\nB: Full rate\nC: Minimum charge\nX: Unclear",
        len(matches),
    )


def verify_conditions(
    fields: Item,
    items: tuple[Item, ...],
    tables: tuple[Table, ...],
    currency: str | None,
    checks: list[Check],
    warnings: tuple[str, ...],
) -> None:
    keys = [key for key in fields if key.startswith("condition_") and key[10:].isdigit()]
    if not keys:
        return
    issued = fields.get("issue_date")
    day = issued.value if issued and isinstance(issued.value, date) else None
    terms = {k: parse(text(fields, k), currency or "", day) for k in keys}
    if "local_ai_mapped_condition" in warnings and allowance_question(fields, items):
        # Recheck the original wording and all operands on every draft edit.
        body = re.sub(r"\b(on the house|waived)\.", "free.", text(fields, keys[0]).lower())
        terms[keys[0]] = parse(body, currency or "", day)
    bindings = {
        k: [i for i, r in enumerate(items, 1) if t and _matches(t, r)] for k, t in terms.items()
    }
    counts = Counter(i for indices in bindings.values() for i in indices)
    incomplete = (
        any(w.endswith("_no_readable_text") for w in warnings)
        or any(t.role == "unclassified" for t in tables)
        or sum(len(t.rows) for t in tables if t.role == "charges") > len(items)
        or any(not text(row, "description") for row in items)
    )
    delta = Decimal(0)
    resolved = True
    for key, term in terms.items():
        indices = bindings[key]
        clause = text(fields, key)
        reason = "unsupported_terms"
        if re.search(r"\b(?:see|separate|attached|external)\b", clause, re.I):
            reason = "missing_agreement"
        elif term and not indices:
            reason = "unlinked_service"
        elif term and (
            any(counts[i] > 1 for i in indices) or any(t is None for t in terms.values())
        ):
            reason = "unclear_scope"
        elif term and currency and not incomplete:
            result = _resolve(term, [items[i - 1] for i in indices], currency)
            if result:
                printed, expected, basis = result
                name = f"item_{indices[0]}_amount__{key}" if len(indices) == 1 else f"{key}__group"
                if len(indices) > 1:
                    basis = f"Rows {', '.join(map(str, indices))} combined · {basis}"
                # A net amount can already include the allowance. Do not recommend
                # reversing it or allocate a shared allowance to an arbitrary row.
                products = {f"item_{i}_amount" for i in indices}
                checks[:] = [c for c in checks if c.id not in products or c.outcome == "pass"]
                checks.append(compare(name, printed, expected, basis))
                delta += expected - printed
                continue
            reason = "missing_scope_or_rate"
        elif incomplete:
            reason = "incomplete_evidence"
        checks.append(Check(id=f"{key}__{reason}", outcome="unknown"))
        resolved = False
    if not resolved:
        checks[:] = [
            Check(id=c.id, outcome="unknown") if c.id == "corrected_payable" else c for c in checks
        ]
        return
    # A corrected invoice total requires a fully reconciled zero-tax base.
    total = money(fields.get("total"), currency)
    passed = {c.id for c in checks if c.outcome == "pass"}
    if (
        delta
        and total is not None
        and money(fields.get("tax"), currency) == 0
        and not any(fields.get(k) for k in ("discount", "fees", "net_amount", "tax_included"))
        and not any(k.startswith("adjustment_") for k in fields)
        and {"items_sum", "invoice_sum"} <= passed
        and all(
            c.outcome == "pass" or "__condition_" in c.id or c.id.endswith("__group")
            for c in checks
        )
        and all(i in counts or f"item_{i}_amount" in passed for i in range(1, len(items) + 1))
    ):
        checks.append(
            compare(
                "corrected_total",
                total,
                total + delta,
                "Printed total plus verified service adjustments, zero tax",
            )
        )
