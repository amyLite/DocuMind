"""Reconcile reference data, printed components and contract clauses independently."""

import re
from collections import defaultdict
from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal

from ..extract.invoice.sections import SCHEDULE_AMOUNT, keys
from ..extract.invoice.totals import parse_amount
from ..extract.invoice.transfers import transfers
from ..extract.relations import identifier, reference_rows
from ..schemas import Check, Span, Table
from .common import Item, compare, money
from .rates import NUM, credits, freight_rates, parse_services, parse_storage, text


def _count(value: str) -> Decimal | None:
    if re.fullmatch(r"\d{1,12}(?:\.\d{1,3})?", value):
        return Decimal(value)
    return None


def _fact(register: dict[str, Span], *keys: str) -> str:
    values = {register[key].raw for key in keys if key in register}
    return values.pop() if len(values) == 1 else ""


class Schedules:
    def __init__(
        self,
        fields: Item,
        items: Sequence[Item],
        tables: Sequence[Table],
        currency: str | None,
        quantum: Decimal,
    ):
        self.fields = fields
        self.currency = currency
        self.quantum = quantum
        self.register = reference_rows(tables, "air_waybill")
        self.transfers: dict[str, list[Item]] = defaultdict(list)
        self.hours: dict[tuple[str, str], Decimal] = defaultdict(Decimal)
        for row in items:
            if "transfer" in row and (awb := identifier("air_waybill", text(row, "air_waybill"))):
                self.transfers[awb].append(row)
        scope = text(fields, "rate_scope")
        order = text(fields, "purchase_order")
        # Scope must describe the whole register. A destination qualifier,
        # exception, different PO or currency invalidates the proposed rates.
        contract = re.fullmatch(
            r"(?:schedule(?: [a-z0-9]+)? to ([\w-]+) */ *)?"
            r"(?:valid for|applies to) all (?:([a-z0-9]+) )?shipments */ *"
            r"(?:amounts|rates) in ([a-z]{3})\.?",
            scope,
            re.I,
        )
        counts = (
            "zero",
            "one",
            "two",
            "three",
            "four",
            "five",
            "six",
            "seven",
            "eight",
            "nine",
            "ten",
        )
        size = len(self.register)
        allowed_counts = {str(size)}
        if size < len(counts):
            allowed_counts.add(counts[size])
        self.authorized = bool(
            contract
            and currency
            and contract[3].upper() == currency
            and (not contract[1] or order == contract[1])
            and (not contract[2] or contract[2].casefold() in allowed_counts)
        )
        self.routes = freight_rates(self.term("base_freight"))
        self.fuel = re.fullmatch(
            rf"fuel add ({NUM})/kg for all lanes, using the same register weights\.?",
            self.term("fuel"),
            re.I,
        )
        self.handling = re.fullmatch(
            rf"handling (?:charge )?({NUM}) per (?:accepted )?piece\.?", self.term("handling"), re.I
        )
        self.storage = parse_storage(self.term("storage"))
        self.transfer = re.fullmatch(
            rf"transfer one fee of ({NUM}) per (?:awb|air waybill) covers all transfers, "
            r"including ([a-z -]+)\.?",
            self.term("transfer"),
            re.I,
        )
        self.services = parse_services(self.term("special_services"))
        self.credits = credits(self.term("credits"), currency)
        self.active = bool(
            self.register or "rate_scope" in fields or any(k.startswith("terms_") for k in fields)
        )

    def term(self, key: str) -> str:
        return text(self.fields, "terms_" + key) if self.authorized else ""

    def source(self, key: str) -> str:
        field = self.fields.get("terms_" + key)
        return f" (terms on page {field.page})" if field and field.page else ""

    def check(self, index: int, row: Item) -> list[Check]:
        prefix = f"item_{index}_"
        amount = money(row.get("amount"), self.currency)

        def unknown(rule: str) -> Check:
            return Check(id=prefix + rule, outcome="unknown")

        def check(rule: str, actual: Decimal | None, expected: Decimal, basis: str) -> Check:
            return compare(
                prefix + rule,
                actual,
                expected.quantize(self.quantum, rounding=ROUND_HALF_UP),
                basis,
            )

        if "memo" in row and self.active:
            memo = text(row, "memo")
            if memo not in self.credits:
                return [unknown("credit_memo")]
            return [
                check(
                    "credit_memo",
                    amount,
                    self.credits[memo],
                    f"Deduct credit {memo} from service charges" + self.source("credits"),
                )
            ]

        awb = identifier("air_waybill", text(row, "air_waybill"))
        register = self.register.get(awb, {})
        page = next(iter(register.values())).page if register else None
        label = f"AWB {text(row, 'air_waybill')}, register page {page}"
        if {"freight", "fuel", "bill_kg"} <= row.keys():
            weight = _count(_fact(register, "bill_kg", "billable_kg", "weight_kg"))
            place = _fact(register, "to", "destination").casefold()
            rate = self.routes.get(place)
            base = money(row.get("freight"), self.currency)
            fuel = money(row.get("fuel"), self.currency)
            price = money(row.get("unit_price"), self.currency)
            billed = _count(text(row, "bill_kg"))
            results = [
                compare(
                    prefix + "components",
                    amount,
                    base + fuel if base is not None and fuel is not None else None,
                    "Printed freight + fuel",
                )
            ]
            if (
                not self.fuel
                or weight is None
                or rate is None
                or price is None
                or billed is None
                or text(row, "destination").casefold() != place
            ):
                return [*results, unknown("freight_terms")]
            fuel_rate = Decimal(self.fuel[1])
            basis = (
                f"{label}. {weight} kg × ({rate} freight + {fuel_rate} fuel) for {place.title()}"
                + self.source("base_freight")
            )
            if weight != billed or price != rate:
                rule = "register_weight" if weight != billed else "lane_rate"
                basis += f". Billed {billed} kg at {price}/kg plus fuel"
                correction = check(rule, amount, weight * (rate + fuel_rate), basis)
                if correction.outcome == "pass":
                    if weight != billed:
                        return [*results, compare(prefix + "bill_kg", billed, weight, basis)]
                    return [*results, check("unit_price", price, rate, basis)]
                return [*results, correction]
            return [
                *results,
                check("freight", base, weight * rate, basis),
                check("fuel", fuel, weight * fuel_rate, basis),
            ]

        if {"handling", "storage", "transfer"} <= row.keys():
            charges = {
                key: money(row.get(key), self.currency)
                for key in ("handling", "storage", "transfer")
            }
            values = [v for v in charges.values() if v is not None]
            results = [
                compare(
                    prefix + "components",
                    amount,
                    sum(values, Decimal(0)) if len(values) == 3 else None,
                    "Printed handling + storage + transfer",
                )
            ]
            pieces = _count(_fact(register, "pieces"))
            days = _count(_fact(register, "days"))
            if pieces is not None and self.handling and pieces == _count(text(row, "pieces")):
                rate = Decimal(self.handling[1])
                results.append(
                    check(
                        "handling",
                        charges["handling"],
                        pieces * rate,
                        f"{label}. {pieces} accepted pieces × {rate}" + self.source("handling"),
                    )
                )
            else:
                results.append(unknown("handling"))
            if days is not None and self.storage and days == _count(text(row, "days")):
                term = self.storage
                results.append(
                    check(
                        "storage",
                        charges["storage"],
                        term.charge(days),
                        f"{label}. {days} days less {term.free} free × {term.price}, "
                        f"capped at {term.ceiling}" + self.source("storage"),
                    )
                )
            else:
                results.append(unknown("storage"))
            if self.transfer and register and len(self.transfers[awb]) == 1:
                results.append(
                    check(
                        "transfer",
                        charges["transfer"],
                        Decimal(self.transfer[1]),
                        f"{label}. One transfer fee per waybill" + self.source("transfer"),
                    )
                )
            else:
                results.append(unknown("transfer"))
            return results

        if not self.active or "air_waybill" not in row or "quantity" not in row:
            return []
        service = text(row, "description").casefold()
        unit = text(row, "unit").casefold()
        if self.transfer and service and self.transfer[2].casefold() in {service, service + "s"}:
            originals = self.transfers.get(awb, [])
            if register and len(originals) == 1 and unit in {"trip", "transfer", "awb"}:
                original = originals[0]
                value = original.get("transfer")
                if value and money(value, self.currency) == Decimal(self.transfer[1]):
                    return [
                        check(
                            "included_transfer",
                            amount,
                            Decimal(0),
                            f"Already billed on page {value.page}, "
                            f"line {text(original, 'line_number')}. "
                            f"One transfer covers {self.transfer[2]} for AWB {awb}"
                            + self.source("transfer"),
                        )
                    ]
            return [unknown("included_transfer")]
        # A service name must be identical or have a unique qualified suffix.
        rates = [r for (key, u), r in self.services.items() if u == unit and service == key]
        if not rates and service.startswith("export "):
            rates = [
                r
                for (key, u), r in self.services.items()
                if u == unit and service == "export " + key
            ]
        qty = _count(text(row, "quantity"))
        if not register or qty is None or len(rates) != 1:
            return [unknown("service_terms")]
        rule_rate = rates[0]
        before = self.hours[awb, service]
        self.hours[awb, service] += qty
        due = rule_rate.charge(before + qty) - rule_rate.charge(before)
        limit = rule_rate.max_units
        formula = f"{qty} {unit} × {rule_rate.price}"
        if limit is not None:
            formula += f", maximum {limit} hours per AWB ({before} already billed)"
        return [
            check(
                "billable_limit" if limit is not None else "service_rate",
                amount,
                due,
                f"{label}. {formula}" + self.source("special_services"),
            )
        ]


def summary_amount(tables: Sequence[Table], currency: str | None, fields: Item) -> Decimal | None:
    summaries = [t for t in tables if t.role == "summary"]
    if len(summaries) != 1 or not currency:
        return None
    # A partial summary is not a reliable basis for an invoice correction.
    schedules = {
        text(fields, k).casefold() for k in fields if re.fullmatch(r"page_\d+_schedule", k)
    }
    categories = {
        text(fields, k).casefold() for k in fields if re.fullmatch(r"page_\d+_category", k)
    }
    table = summaries[0]
    columns = keys(table)
    if "schedule" not in columns or "description" not in columns:
        return None
    refs = set()
    labels = set()
    for row in table.rows:
        ref = row[columns.index("schedule")]
        category = row[columns.index("description")]
        if not ref or not category:
            return None
        refs.add(ref.raw.casefold())
        labels.add(category.raw.casefold())
    if not schedules <= refs or not categories <= labels:
        return None
    amounts = {
        key: money(value, currency)
        for key, value in fields.items()
        if SCHEDULE_AMOUNT.fullmatch(key)
    }
    if len(amounts) != len(summaries[0].rows) or None in amounts.values():
        return None
    return sum((v for v in amounts.values() if v is not None), Decimal(0))


def reconcile(fields: Item, tables: Sequence[Table], currency: str | None) -> list[Check]:
    checks = []
    if "terms_advance" in fields:
        receipt = re.fullmatch(
            r"advance receipt ([\w-]+) confirms ([0-9,.]+) paid on [0-9/-]+\. "
            r"deduct once from total\.?",
            text(fields, "terms_advance"),
            re.I,
        )
        paid = None
        if (
            receipt
            and receipt[1] == text(fields, "advance_reference")
            and currency
            and text(fields, "rate_scope").upper().rstrip(".").endswith(" IN " + currency)
        ):
            paid, _ = parse_amount(receipt[2], currency)
        checks.append(
            compare(
                "advance_receipt",
                money(fields.get("amount_paid"), currency),
                paid,
                "Advance received must match the referenced receipt",
            )
        )
    referenced = defaultdict(list)
    for table in tables:
        if table.role != "summary":
            continue
        columns = keys(table)
        if not {"ledger", "schedule", "sheet"} & set(columns):
            for entry in transfers(table, columns):
                referenced[entry.page].append(entry)
        if "schedule" not in columns:
            continue
        for row in table.rows:
            ref = row[columns.index("schedule")]
            category = row[columns.index("description")] if "description" in columns else None
            if not ref:
                continue
            key = f"schedule_{ref.raw.lower()}_amount"
            if not SCHEDULE_AMOUNT.fullmatch(key):
                continue
            pages = [
                p
                for p in range(1, 11)
                if text(fields, f"page_{p}_schedule") == ref.raw
                or (
                    category
                    and text(fields, f"page_{p}_category").casefold() == category.raw.casefold()
                )
            ]
            expected = (
                money(fields.get(f"page_{pages[0]}_subtotal"), currency)
                if len(pages) == 1
                else None
            )
            checks.append(
                compare(
                    key,
                    money(fields.get(key), currency),
                    expected,
                    f"Printed subtotal for schedule {ref.raw} on page {pages[0]}"
                    if pages
                    else "Missing schedule",
                )
            )
    for page, entries in referenced.items():
        key = f"summary_{page}_amount"
        title = text(fields, f"page_{page}_section_title").casefold()
        entry = entries[0]
        linked = (
            len(entries) == 1
            and title in entry.labels
            and (not entry.currency or currency == entry.currency)
        )
        checks.append(
            compare(
                key,
                money(fields.get(key), currency),
                money(fields.get(f"page_{page}_subtotal"), currency) if linked else None,
                f"Printed section subtotal on page {page}",
            )
        )
    return checks
