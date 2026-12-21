"""Check shipment sections, register evidence and carried amounts independently."""

import re
from collections import Counter, defaultdict
from collections.abc import Sequence
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from ..extract.invoice.header import parse_date
from ..extract.invoice.sections import SECTION_MONEY, keys
from ..extract.relations import identifier, reference_rows
from ..schemas import Check, Field, Span, StorageProposal, Table
from .common import Item, compare, money
from .contract import rules, settlement
from .rates import text

_SERVICES = {
    "base carriage": "carriage",
    "carriage": "carriage",
    "air freight": "carriage",
    "base freight": "carriage",
    "fuel": "fuel",
    "fuel levy": "fuel",
    "fuel surcharge": "fuel",
    "screening": "screening",
    "security screening": "screening",
    "piece handling": "handling",
    "handling": "handling",
    "storage": "storage",
    "awb documentation": "documentation",
    "documentation": "documentation",
}
_INCLUDED = {
    "e-filing": "electronic filing",
    "electronic filing": "electronic filing",
    "archive": "archive retrieval",
    "archive retrieval": "archive retrieval",
}
_UNITS = {"pc": "piece", "pcs": "piece", "pieces": "piece", "days": "day", "awb": "file"}


def _fact(row: dict[str, Span], key: str) -> str:
    return row[key].raw if key in row else ""


def _awb(row: Item) -> str:
    return identifier("air_waybill", text(row, "air_waybill"))


def _service(row: Item) -> str:
    return _SERVICES.get(text(row, "description").lower(), "")


def _locale(register: dict[str, dict[str, Span]], fields: Item) -> str | None:
    hints = set()
    dates = [_fact(r, "departure") for r in register.values()]
    issued = fields.get("issue_date")
    if isinstance(issued, Field) and isinstance(issued.value, date):
        dates.append(issued.raw)
    for raw in dates:
        if re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", raw):
            if parse_date(raw, "en-US") and not parse_date(raw, "en-GB"):
                hints.add("en-US")
            if parse_date(raw, "en-GB") and not parse_date(raw, "en-US"):
                hints.add("en-GB")
    return hints.pop() if len(hints) == 1 else None


def _sum(values: list[Decimal | None]) -> Decimal | None:
    if values and None not in values:
        return sum((v for v in values if v is not None), Decimal(0))
    return None


class Shipments:
    def __init__(
        self,
        fields: Item,
        items: Sequence[Item],
        tables: Sequence[Table],
        currency: str | None,
        quantum: Decimal,
        proposal: StorageProposal | None,
    ):
        self.fields = fields
        self.tables = tables
        self.currency = currency
        self.quantum = quantum
        self.register = reference_rows(tables, "air_waybill")
        self.locale = _locale(self.register, fields)
        self.rules = rules(fields, currency, proposal)
        self.lots = Counter(_fact(r, "lot").lower() for r in self.register.values())
        self.groups: dict[str, list[Item]] = defaultdict(list)
        self.services: dict[tuple[str, str], list[Item]] = defaultdict(list)
        for row in items:
            if "shipment" in row:
                self.groups[text(row, "shipment").lower()].append(row)
                self.services[_awb(row), _service(row)].append(row)

    def link(self, row: Item) -> dict[str, Span]:
        record = self.register.get(_awb(row), {})
        lot = text(row, "shipment").lower()
        if not lot or self.lots[lot] != 1 or _fact(record, "lot").lower() != lot:
            return {}
        return record

    def check(self, index: int, row: Item) -> Check | None:
        if not self.currency or row.keys() & {"tax", "net_amount", "discount", "fees"}:
            return None
        record = self.link(row)
        if not record:
            return None
        unit = text(row, "unit").lower()
        unit = _UNITS.get(unit, unit)
        service = _service(row)
        duplicate = re.fullmatch(
            r"([a-z -]+) */ *(?:awb )?([0-9 -]+)", text(row, "description").lower()
        )
        if duplicate:
            service = "documentation"
        departure = parse_date(_fact(record, "departure"), self.locale)
        options = [
            rule
            for rule in self.rules.get(service, ())
            if rule.unit == unit and rule.applies(departure)
        ]
        if len(options) != 1 or (not duplicate and len(self.services[_awb(row), service]) != 1):
            return None
        rule = options[0]
        source = self.fields.get(rule.source)
        if not source or not source.page:
            return None
        basis = f"Terms p. {source.page}, register p. {record['lot'].page}"
        basis += f", AWB {text(row, 'air_waybill')}"
        reason = service + "_charge"
        if duplicate:
            ref = identifier("air_waybill", duplicate[2])
            originals = self.services[ref, "documentation"]
            if _INCLUDED.get(duplicate[1].strip()) not in rule.includes or len(originals) != 1:
                return None
            original = originals[0]
            amount = money(original.get("amount"), self.currency)
            if (
                not self.link(original)
                or amount != rule.rate.price
                or not amount
                or text(original, "unit").lower() not in {"file", "awb"}
            ):
                return None
            original_cell = original.get("amount")
            page = original_cell.page if original_cell else None
            basis = f"Already billed on page {page}, line {text(original, 'line_number')}"
            basis += f" for AWB {ref}. Documentation includes {duplicate[1].strip()}"
            basis += f" (terms p. {source.page})"
            reason = "duplicate_documentation"
            expected = Decimal(0)
        else:
            key = {"kg": "bill_kg", "piece": "pieces", "day": "days_held"}.get(unit)
            raw = _fact(record, key) if key else "1"
            if not re.fullmatch(r"\d{1,12}(?:\.\d{1,3})?" if unit == "kg" else r"\d{1,9}", raw):
                return None
            units = Decimal(raw)
            expected = max(rule.minimum, rule.rate.charge(units))
            if service == "carriage":
                basis += f", departure {departure}"
            basis += f": {units} {unit}"
            if rule.rate.free:
                basis += f" less {rule.rate.free} free"
            basis += f" × {rule.rate.price}"
            if rule.rate.ceiling is not None:
                basis += f", cap {rule.rate.ceiling}"
            if rule.minimum:
                basis += f", minimum {rule.minimum}"
            if unit == "kg" and text(row, "quantity") and Decimal(text(row, "quantity")) != units:
                reason = "registered_weight"
            elif unit == "kg" and money(row.get("unit_price"), self.currency) != rule.rate.price:
                reason = service + "_rate"
        return compare(
            f"item_{index}_{reason}",
            money(row.get("amount"), self.currency),
            expected.quantize(self.quantum, rounding=ROUND_HALF_UP),
            basis,
        )

    def reconcile(self) -> list[Check]:
        checks = []
        origins = {}
        for lot, rows in self.groups.items():
            key = f"shipment_{lot}_subtotal"
            if not SECTION_MONEY.fullmatch(key):
                continue
            sources = {
                (cell.page, cell.bbox)
                for r in rows
                if isinstance((cell := r.get("shipment")), Field)
            }
            values = [money(r.get("amount"), self.currency) for r in rows]
            expected = _sum(values) if len(sources) == 1 else None
            printed = money(self.fields.get(key), self.currency)
            checks.append(
                compare(
                    key, printed, expected, f"Sum of printed charges for shipment {lot.upper()}"
                )
            )
            if len(sources) == 1 and all(self.link(r) for r in rows):
                origins[lot] = (_awb(rows[0]), str(next(iter(sources))[0]), printed)
        carried = []
        seen = set()
        for table in self.tables:
            columns = keys(table)
            if table.role != "summary" or not {"lot", "air_waybill", "source_page"} <= set(columns):
                continue
            for cells in table.rows:
                data = {k: c.raw for k, c in zip(columns, cells, strict=True) if c}
                lot = data.get("lot", "").lower()
                key = f"summary_{lot}_amount"
                origin = origins.get(lot)
                actual = money(self.fields.get(key), self.currency)
                linked = origin and origin[:2] == (
                    identifier("air_waybill", data.get("air_waybill", "")),
                    data.get("source_page"),
                )
                checks.append(
                    compare(
                        key,
                        actual,
                        origin[2] if origin and linked and lot not in seen else None,
                        f"Shipment {lot.upper()} subtotal on page {data.get('source_page')}",
                    )
                )
                carried.append(actual if lot not in seen else None)
                seen.add(lot)
        if carried:
            checks.append(
                compare(
                    "page_subtotals_sum",
                    money(self.fields.get("subtotal"), self.currency),
                    _sum(carried) if seen == self.groups.keys() else None,
                    "Sum of printed shipment summary entries",
                )
            )
        agreed = settlement(self.fields, self.currency)
        if "terms_settlement" in self.fields and not agreed:
            checks.append(Check(id="settlement_terms", outcome="unknown"))
        if (
            "terms_settlement" in self.fields
            and self.fields.get("amount_paid")
            and "amount_paid" not in agreed
        ):
            checks.append(Check(id="advance_receipt", outcome="unknown"))
        for key in sorted(set(agreed) | {k for k in self.fields if k.startswith("adjustment_")}):
            reference = key.removeprefix("adjustment_").upper()
            checks.append(
                compare(
                    "advance_receipt" if key == "amount_paid" else key,
                    money(self.fields.get(key), self.currency),
                    agreed.get(key),
                    f"Settlement terms for {reference}",
                )
            )
        return checks
