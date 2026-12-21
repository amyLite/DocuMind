"""Evidence-based pricing for lot registers, charge components and signed journals.

Only complete clauses in the supported grammar authorize a correction. The
printed arithmetic and the entitlement are always evaluated independently.
"""

import re
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

from ..extract.invoice.sections import keys
from ..extract.invoice.totals import decimal_places, parse_amount
from ..extract.relations import identifier
from ..schemas import Check, Table
from . import numbered
from .common import Item, compare, money
from .rates import NUM, text

D = Decimal
ZERO = D(0)
COMPONENTS = ("freight", "base", "fuel", "handling", "screening", "screen")
Facts = dict[str, str]


@dataclass(frozen=True)
class Price:
    rule: str
    value: Decimal
    basis: str


def number(raw: str) -> Decimal | None:
    return D(raw) if re.fullmatch(NUM, raw) else None


def tier(
    quantity: Decimal, threshold: Decimal, first: Decimal, next_rate: Decimal, whole: bool
) -> Decimal:
    if whole and quantity > threshold:
        return quantity * next_rate
    return first * min(quantity, threshold) + next_rate * max(ZERO, quantity - threshold)


def blocks(hours: Decimal, free: Decimal, length: Decimal, maximum: int) -> Decimal:
    return min(
        D(maximum), (max(ZERO, hours - free) / length).to_integral_value(rounding=ROUND_CEILING)
    )


def register(tables: Sequence[Table]) -> dict[tuple[str, str], Facts]:
    index: dict[tuple[str, str], Facts] = {}
    for table in tables:
        columns = keys(table)
        if table.role != "reference" or "lot" not in columns:
            continue
        for cells in table.rows:
            facts = {key: cell.raw for key, cell in zip(columns, cells, strict=True) if cell}
            lot = identifier("lot", facts.get("lot", ""))
            period = facts.get("term", "").casefold()
            if not lot or ("term" in columns and not period):
                continue
            k = lot, period
            index[k] = {} if k in index or any(c.startswith("column_") for c in columns) else facts
    return index


def lot_key(row: Item) -> tuple[str, str]:
    return identifier("lot", text(row, "lot")), text(row, "term").casefold()


def pricing(clause: str, qty: Decimal, unit: str) -> Price | None:
    match = re.fullmatch(
        rf"first ({NUM}) {unit} at ({NUM})/{unit}, then ({NUM})/{unit} "
        rf"(progressive|whole quantity)(?: plus ({NUM})% premium)?",
        clause,
    )
    if not match:
        return None
    threshold, first, next_rate = map(D, match.groups()[:3])
    premium = D(match[5] or 0)
    cost = tier(qty, threshold, first, next_rate, match[4] == "whole quantity")
    return Price("tier", cost * (1 + premium / 100), f"{qty} {unit}, {clause}")


def matrix_price(field: str, clause: str, facts: Facts) -> Price | None:
    weight = number(facts.get("bill_kg", ""))
    if field == "handling":
        pcs = facts.get("accepted_pcs", "")
        match = re.fullmatch(rf"({NUM}) per accepted piece", clause)
        if match and re.fullmatch(r"\d{1,10}", pcs):
            return Price("pieces", D(pcs) * D(match[1]), f"{pcs} accepted pieces × {match[1]}")
    if weight is None:
        return None
    if field in ("freight", "base"):
        return pricing(clause, weight, "kg")
    if field == "fuel":
        zone = facts.get("zone", "").lower()
        rates = {}
        for part in clause.split(", "):
            match = re.fullmatch(rf"zone ([a-z0-9]+) ({NUM})/kg", part)
            if not match or match[1] in rates:
                return None
            rates[match[1]] = D(match[2])
        if zone in rates:
            return Price(
                "zone", weight * rates[zone], f"Zone {zone.upper()}, {weight} kg × {rates[zone]}"
            )
    if field in ("screen", "screening"):
        match = re.fullmatch(rf"({NUM})/kg, minimum ({NUM}), maximum ({NUM})", clause)
        if match:
            rate, low, high = map(D, match.groups())
            if low <= high:
                return Price(
                    "bounds",
                    min(high, max(low, weight * rate)),
                    f"{weight} kg × {rate}, minimum {low}, maximum {high}",
                )
    return None


# Normalize only interchangeable unit and operator tokens inside pricing
# clauses. Preserve the full clause for verification, including any exception.
_EQUIVALENTS = {
    "hour": "h",
    "hours": "h",
    "hr": "h",
    "hrs": "h",
    "kilogram": "kg",
    "kilograms": "kg",
    "kgs": "kg",
    "pieces": "pc",
    "pcs": "pc",
    "commenced": "started",
    "authorized": "approved",
    "authorised": "approved",
}
_WORD = re.compile(r"\b[a-z]+\b")


def canonical_clause(clause: str) -> str:
    return _WORD.sub(lambda m: _EQUIVALENTS.get(m[0], m[0]), clause)


def service_price(clause: str, unit: str, facts: Facts) -> Price | None:
    unit = _EQUIVALENTS.get(unit, unit)
    if unit == "pc" and re.fullmatch(r"\d{1,10}", facts.get("accepted_pcs", "")):
        return pricing(clause, D(facts["accepted_pcs"]), unit)
    if unit == "block":
        match = re.fullmatch(
            rf"({NUM}) h free, ({NUM}) per started ({NUM}) h, maximum (\d{{1,5}}) blocks", clause
        )
        elapsed = number(facts.get("elapsed_h", ""))
        if match and elapsed is not None and D(match[3]) > 0:
            free, rate, length, maximum = match.groups()
            count = blocks(elapsed, D(free), D(length), int(maximum))
            return Price(
                "blocks",
                count * D(rate),
                f"{elapsed} h less {free} h free, round up "
                f"to {length} h blocks (max {maximum}). {count} × {rate}",
            )
    if unit == "h":
        match = re.fullmatch(rf"({NUM}) per approved h, maximum ({NUM}) h", clause)
        approved = number(facts.get("approved_h", ""))
        if match and approved is not None:
            return Price(
                "hours",
                min(approved, D(match[2])) * D(match[1]),
                f"{approved} approved hours capped at {match[2]} × {match[1]}",
            )
    return None


def journal_price(row: Item, currency: str, exchange: str, journal: str) -> Price | None:
    original, code = parse_amount(text(row, "original"), text(row, "currency"))
    source = text(row, "currency")
    kind = text(row, "adjustment").casefold()
    if original is None or original < 0 or not source or (code and source != code):
        return None
    if kind == "conversion" and source != currency:
        fx = re.fullmatch(rf"1 ([a-z]{{3}}) = ({NUM}) ([a-z]{{3}})", exchange)
        if fx and D(fx[2]) and source == fx[1].upper() and currency == fx[3].upper():
            return Price(
                "fx", original * D(fx[2]), f"{original} {source} × {fx[2]} {currency}/{source}"
            )
        return None
    rule = re.fullmatch(
        rf"credits subtract, debits add, reversals void, discount ({NUM})% of original", journal
    )
    if source != currency or not rule or D(rule[1]) > 100:
        return None
    return {
        "discount": Price(kind, -original * D(rule[1]) / 100, f"Deduct {rule[1]}% of {original}"),
        "credit": Price(kind, -original, f"Subtract credit of {original}"),
        "debit": Price(kind, original, f"Add debit of {original}"),
        "reversal": Price(kind, ZERO, "Reversed entry contributes zero"),
    }.get(kind)


def applicable(fields: Item, items: Sequence[Item]) -> bool:
    return any(k.endswith("_carried") for k in fields) or any(
        "lot" in row and "term" in row and ("unit" in row or "screening" in row) for row in items
    )


@dataclass(frozen=True)
class RowResult:
    source: Item
    checks: tuple[Check, ...]
    group: str
    printed: Decimal | None
    supported: Decimal | None


class Billing:
    def __init__(
        self,
        fields: Item,
        items: Sequence[Item],
        tables: Sequence[Table],
        currency: str | None,
        previous: "Billing | None" = None,
    ):
        self.fields = fields
        self.currency = currency or ""
        self.quantum = D(1).scaleb(-decimal_places(currency))
        if previous is not None and (previous.fields != fields or previous.tables is not tables):
            previous = None
        self.tables: Sequence[Table] = tables
        self.facts: dict[tuple[str, str], Facts] = previous.facts if previous else register(tables)
        self.dated = numbered.active(fields, self.currency)
        if self.dated and not previous:
            for facts in self.facts.values():
                if "pieces" in facts and "accepted_pcs" not in facts:
                    facts["accepted_pcs"] = facts["pieces"]

        self.incomplete = any(t.role == "unclassified" for t in tables) or any(
            v is not None and (v.value is None or v.candidates) for v in fields.values()
        )
        self.checks: list[Check] = []
        self.printed: dict[str, list[Decimal | None]] = defaultdict(list)
        self.corrected: list[Decimal | None] = []
        self.terms: dict[str, str] = previous.terms if previous else {}
        self.bundles = numbered.bundles(fields) if self.dated else {}
        self.originals: dict[tuple[tuple[str, str], str], list[str]] = defaultdict(list)
        self.filing: dict[tuple[str, str], list[str]] = defaultdict(list)
        if (
            not previous
            and currency
            and currency == text(fields, "charge_currency")
            and "rate_scope" not in fields
        ):
            for k in fields:
                if k.startswith("terms_"):
                    label = k[6:].replace("_", " ")
                    clause = text(fields, k).casefold().removesuffix(".")
                    if clause.startswith(label + " "):
                        body = clause[len(label) + 1 :]
                        self.terms[k[6:]] = (
                            canonical_clause(body) if "per " in body or "/" in body else body
                        )
        if not previous and "valid_from" in fields:
            self.terms = numbered.rates(fields) if self.dated else {}
        for item in items:
            work = numbered.singular(text(item, "description"))
            if work in self.bundles.values() and money(item.get("amount"), self.currency):
                self.originals[lot_key(item), work].append(
                    text(item, "id") or text(item, "line_number")
                )
            if text(item, "description").lower() == "filing" and text(item, "unit") == "each":
                self.filing[lot_key(item)].append(text(item, "line_number"))
        self.facts = {
            key: facts
            for key, facts in self.facts.items()
            if (identifier("air_waybill", facts.get("air_waybill", "")) if self.dated else key[1])
        }
        self.rows: dict[int, RowResult] = {}
        # Only trusted in-process results from the same document are reusable.
        # Once-only services also depend on other lines in the same group.
        if previous and (self.filing != previous.filing or self.originals != previous.originals):
            previous = None
        for i, row in enumerate(items, 1):
            old = previous.rows.get(i) if previous else None
            if old and old.source == row:
                result = old
                self.checks.extend(old.checks)
            else:
                start = len(self.checks)
                group, printed, supported = self.add(i, row)
                result = RowResult(row, tuple(self.checks[start:]), group, printed, supported)
            self.rows[i] = result
            self.printed[result.group].append(result.printed)
            self.corrected.append(result.supported)

    def settlement(self, incomplete: bool) -> list[Check]:
        """A fixed acyclic graph. Never add a carried subtotal to its children."""
        fields = self.fields

        def amount(key: str) -> Decimal | None:
            return money(fields.get(key), self.currency)

        groups = {k.removesuffix("_carried") for k in fields if k.endswith("_carried")}
        checks = []
        for group in sorted(groups):
            key = group + "_carried"
            local = complete(self.printed.get(group, [])) if not incomplete else None
            checks.append(
                compare(key + "__carry", amount(key), local, f"Sum of printed {group} line amounts")
            )
        covers = not groups or groups == self.printed.keys()
        inputs = (
            [amount(group + "_carried") for group in groups]
            if groups
            else [v for values in self.printed.values() for v in values]
        )
        subtotal = complete(inputs) if covers and not incomplete else None
        checks.append(
            compare(
                "subtotal__rollup",
                amount("subtotal"),
                subtotal,
                "Sum of carried amounts" if groups else "Sum of printed rows",
            )
        )
        if not fields.get("balance_due") and not fields.get("amount_paid"):
            return checks
        paid = amount("amount_paid")
        deposit = re.fullmatch(rf"apply ({NUM}) ([a-z]{{3}}) once", self.terms.get("deposit", ""))
        expected = D(deposit[1]) if deposit and deposit[2].upper() == self.currency else None
        if self.dated:
            expected = numbered.advance(fields)
        checks.append(
            compare("amount_paid__deposit", paid, expected, "Apply the stated deposit once")
        )
        balance = amount("balance_due")
        total = amount("total")
        checks.append(
            compare(
                "balance_due__balance",
                balance,
                total - paid if total is not None and paid is not None else None,
                "Printed invoice total − printed deposit",
            )
        )
        supported = complete(self.corrected)
        final = None
        basis = "Insufficient evidence to recompute the balance"
        # A nonzero tax needs an explicit basis. Do not extrapolate from a printed total.
        if (
            not self.incomplete
            and supported is not None
            and expected is not None
            and subtotal is not None
            and amount("subtotal") is not None
            and paid is not None
            and total is not None
            and amount("tax") == 0
            and not any(
                fields.get(k)
                for k in ("discount", "fees", "net_amount", "tax_included", "tax_rate")
            )
            and not any(k.startswith("adjustment_") for k in fields)
        ):
            final = (supported - expected).quantize(self.quantum, rounding=ROUND_HALF_UP)
            basis = f"Corrected charges and adjustments {supported} − deposit {expected}, zero tax"
        checks.append(compare("corrected_payable", balance, final, basis))
        return checks

    def check(self, key: str, actual: Decimal | None, price: Price | None) -> Decimal | None:
        if not price:
            self.checks.append(Check(id=key + "__unresolved", outcome="unknown"))
            return None
        rounded = price.value.quantize(self.quantum, rounding=ROUND_HALF_UP)
        self.checks.append(compare(key + "__" + price.rule, actual, rounded, price.basis))
        return rounded if actual is not None else None

    def _service(self, ref: tuple[str, str], service: str, unit: str, line: str) -> Price | None:
        facts = self.facts.get(ref)
        if not facts:
            return None
        if service in {"filing", "retrieval"} and unit == "each":
            once = re.fullmatch(
                rf"({NUM}) once per lot and period, includes retrieval",
                self.terms.get("filing", ""),
            )
            ids = self.filing.get(ref, [])
            if (
                not once
                or not ids
                or len(set(ids)) != len(ids)
                or not all(re.fullmatch(r"[A-Za-z]*\d{1,9}", v) for v in ids)
            ):
                return None
            # Use explicit line numbers rather than the order pages were read.
            if len({v.rstrip("0123456789") for v in ids}) != 1:
                return None
            original = min(ids, key=lambda v: int(re.sub(r"^\D+", "", v)))
            if service == "retrieval":
                return Price(
                    "included", ZERO, f"Included in filing {original} for this lot and period"
                )
            if line != original:
                return Price(
                    "duplicate", ZERO, f"Only one filing allowed, already billed on {original}"
                )
            return Price("once", D(once[1]), "One filing per lot and period")
        return service_price(self.terms.get(service, ""), unit, facts)

    def add(self, i: int, row: Item) -> tuple[str, Decimal | None, Decimal | None]:
        key = f"item_{i}_"
        amount = money(row.get("amount"), self.currency)
        ref = lot_key(row)
        facts = self.facts.get(ref, {})
        if "adjustment" in row or "posting" in row:
            group = "adjustments"
            price = journal_price(
                row, self.currency, self.terms.get("exchange", ""), self.terms.get("journal", "")
            )
            if self.dated and "posting" in row:
                result = numbered.posting(self.fields, row, self.currency)
                price = Price(*result) if result else None
            allowed = self.check(key + "amount", amount, price)
        elif any(k in row for k in COMPONENTS):
            group = "freight"
            unknown_columns = row.keys() - {
                *COMPONENTS,
                "lot",
                "term",
                "amount",
                "line_number",
                "destination",
                "id",
                "description",
            }
            printed = []
            supported = []
            for k in COMPONENTS:
                if k not in row:
                    continue
                value = money(row[k], self.currency)
                printed.append(value)
                clause = self.terms.get({"base": "freight", "screen": "screening"}.get(k, k), "")
                supported.append(self.check(key + k, value, matrix_price(k, clause, facts)))
            self.checks.append(
                compare(
                    key + "amount__sum",
                    amount,
                    None if unknown_columns else complete(printed),
                    "Sum of printed charge components",
                )
            )
            allowed = complete(supported) if amount is not None and not unknown_columns else None
        else:
            group = "services"
            qty = number(text(row, "quantity"))
            rate = money(row.get("unit_price"), self.currency)
            adjustments = row.keys() & {"tax", "fees", "discount", "net_amount"}
            subtotal = (
                (qty * rate).quantize(self.quantum, rounding=ROUND_HALF_UP)
                if (qty is not None and rate is not None and not adjustments)
                else None
            )
            self.checks.append(
                compare(
                    key + "amount__product",
                    amount,
                    subtotal,
                    f"Printed quantity {qty} × rate {rate}",
                )
            )
            service = text(row, "description").lower()
            unit = text(row, "unit").casefold()
            if self.dated and service in {"storage block", "storage blocks"} and not unit:
                service, unit = "storage", "block"
            price = self._service(
                ref,
                service,
                unit,
                text(row, "line_number") if service == "filing" else "",
            )
            if self.dated and facts:
                scoped = numbered.hours(self.fields, service, qty)
                if scoped and not unit:
                    price = Price(*scoped)
                ref_service, sep, waybill = service.partition(" / ")
                parent = numbered.included_in(self.bundles, ref_service)
                if parent and sep:
                    owners = self.originals.get((ref, parent), [])
                    awb = identifier("air_waybill", waybill)
                    if (
                        awb
                        and awb == identifier("air_waybill", facts["air_waybill"])
                        and len(owners) == 1
                        and owners[0]
                    ):
                        price = Price(
                            "included",
                            ZERO,
                            f"Included in {parent} on {owners[0]} for this waybill",
                        )
            allowed = self.check(key + "amount", amount, None if adjustments else price)
        return group, amount, allowed


def complete(values: Sequence[Decimal | None]) -> Decimal | None:
    if not values or None in values:
        return None
    return sum((v for v in values if v is not None), ZERO)
