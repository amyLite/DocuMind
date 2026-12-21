"""Validate page-local measurements and a document-wide, evidence-bound tariff."""

import re
from collections import defaultdict
from collections.abc import Sequence
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

from ..extract.invoice.sections import keys
from ..extract.invoice.totals import parse_amount
from ..extract.relations import identifier
from ..schemas import Check, Table
from .common import Item, compare, money
from .rates import NUM, text

_INTEGER = r"(?:\d{1,9}|\d{1,3}(?:,\d{3}){1,2})"
_VOLUME = (
    rf"volume kg *= *pieces *× *length *× *width *× *height in cm "
    rf"*/ *({_INTEGER})\. use the higher of gross and volume"
)
_ROUND = (
    rf"round up to the nearest ({_INTEGER}) kg for all kg services"
    r"(?:\. an exact multiple remains unchanged)?"
)
_TIERS = (
    rf"below ({_INTEGER}) kg use ([a-z]{{3}}) ({NUM})/kg\. at or above "
    rf"\1 kg use \2 ({NUM})/kg on the full weight"
)
_EXTRAS = (
    rf"fuel ([a-z]{{3}}) ({NUM})/kg and screening \1 ({NUM})/kg apply to the same chargeable weight"
)
_STORAGE = (
    rf"(?:first|one) day free per (?:shipment|awb)\. each additional day costs ([a-z]{{3}}) ({NUM})"
)
_DOC = (
    rf"([a-z]{{2,8}}) is payable once per master awb at "
    rf"([a-z]{{3}}) ({NUM})(, including relay processing)?"
)
_CREDIT = (
    rf"memo ([\w-]+) grants an? ([a-z]{{3}}) ({NUM}) credit for "
    rf"([a-z]{{3}} */ *[a-z]{{3}})\. deduct it from shipment charges"
)
_SETTLEMENT = r"deduct the fixed ([a-z]{3}) ([\d,.]+) rebate and the \1 ([\d,.]+) deposit once each"
_FREIGHT = {"air carriage", "air freight", "base freight"}
_SURCHARGES = {"fuel adjustment", "fuel surcharge", "security screening", "screening"}


PATTERNS = {
    "weight": _VOLUME,
    "rounding": _ROUND,
    "carriage": _TIERS,
    "additions": _EXTRAS,
    "storage": _STORAGE,
    "documents": _DOC,
    "credits": _CREDIT,
    "settlement": _SETTLEMENT,
}


def awb(value: str) -> str:
    return identifier("air_waybill", value)


def _integer(s: str) -> Decimal:
    return Decimal(s.replace(",", ""))


class Tariff:
    def __init__(self, fields: Item, items: Sequence[Item], currency: str | None, quantum: Decimal):
        self.fields = fields
        self.currency = currency
        self.quantum = quantum
        self.active = "tariff_heading" in fields
        self.scope = bool(
            currency
            and text(fields, "tariff_heading")
            and not any(
                k.startswith("tariff_") and k[7:] not in {*PATTERNS, "heading", "order"}
                for k in fields
            )
            and (
                "tariff_order" not in fields
                or (
                    text(fields, "tariff_order")
                    and text(fields, "tariff_order") == text(fields, "purchase_order")
                )
            )
        )
        self.originals: dict[str, list[tuple[int, Item]]] = defaultdict(list)
        self.memos: dict[str, int] = defaultdict(int)
        if self.active:
            for i, row in enumerate(items, 1):
                unit = text(row, "unit").lower()
                if unit == "file" and text(row, "description").lower() in {
                    "waybill processing",
                    "documentation",
                    "awb documentation",
                }:
                    self.originals[awb(text(row, "air_waybill"))].append((i, row))
                if unit == "memo":
                    self.memos[text(row, "description").split(" ")[-1].lower()] += 1

    def clause(self, key: str, pattern: str) -> re.Match[str] | None:
        field = self.fields.get("tariff_" + key)
        if not self.scope or not field or not field.page:
            return None
        return re.fullmatch(pattern, text(self.fields, "tariff_" + key).lower().removesuffix("."))

    def weight(self, prefix: str) -> Decimal | None:
        formula = self.clause("weight", _VOLUME)
        rounding = self.clause("rounding", _ROUND)
        dimensions = re.fullmatch(
            r"(\d{1,6}) *[×x] *(\d{1,6}) *[×x] *(\d{1,6})",
            text(self.fields, prefix + "each_l_w_h_cm"),
        )
        pieces = text(self.fields, prefix + "pieces")
        gross = text(self.fields, prefix + "gross_kg")
        if not (
            formula
            and rounding
            and dimensions
            and re.fullmatch(r"\d{1,6}", pieces)
            and re.fullmatch(NUM, gross)
        ):
            return None
        divisor, step = _integer(formula[1]), _integer(rounding[1])
        if not divisor or not step:
            return None
        volume = Decimal(pieces)
        for dimension in dimensions.groups():
            volume *= Decimal(dimension)
        if not volume:
            return None
        return (max(Decimal(gross), volume / divisor) / step).to_integral_value(
            rounding=ROUND_CEILING
        ) * step

    def check(self, index: int, row: Item) -> Check | None:
        cell = row.get("amount")
        if (
            not self.active
            or "air_waybill" not in row
            or not cell
            or not cell.page
            or row.keys() & {"fees", "discount", "tax", "net_amount"}
        ):
            return None
        prefix = f"page_{cell.page}_"
        item = f"item_{index}_"
        section = awb(text(self.fields, prefix + "air_waybill"))
        ref = awb(text(row, "air_waybill"))
        unit = text(row, "unit").lower()
        service = text(row, "description").lower()
        amount = money(cell, self.currency)
        unknown = Check(id=item + "billing_terms", outcome="unknown")

        def result(key: str, expected: Decimal, basis: str) -> Check:
            heading = self.fields.get("tariff_heading")
            return compare(
                item + key,
                amount,
                expected.quantize(self.quantum, rounding=ROUND_HALF_UP),
                f"{basis} (tariff p. {heading.page if heading else '?'})",
            )

        if unit == "file" and service in {
            "waybill processing",
            "waybill processing / relay",
            "documentation",
            "awb documentation",
        }:
            doc = self.clause("documents", _DOC)
            if not (
                doc
                and ref
                and section
                and doc[1] == text(row, "sku").lower()
                and doc[2].upper() == self.currency
            ):
                return unknown
            rate = Decimal(doc[3])
            if service.endswith("/ relay"):
                if not doc[4] or len(self.originals[ref]) != 1:
                    return unknown
                pos, original = self.originals[ref][0]
                source = original.get("amount")
                if (
                    not source
                    or not source.page
                    or pos >= index
                    or money(source, self.currency) != rate
                    or text(original, "sku").lower() != doc[1]
                    or awb(text(self.fields, f"page_{source.page}_air_waybill")) != ref
                ):
                    return unknown
                line = text(original, "line_number") or str(pos)
                return result(
                    "duplicate_documentation",
                    Decimal(0),
                    f"Already billed on page {source.page}, line {line} for AWB {ref}. "
                    "Relay processing is included",
                )
            if section != ref or len(self.originals[ref]) != 1:
                return unknown
            return result("documentation_charge", rate, f"One fee per AWB {ref}")
        if not ref or section != ref:
            return unknown if "air_waybill" in row else None
        if unit == "memo":
            credit = self.clause("credits", _CREDIT)
            route = text(self.fields, prefix + "route").replace(" ", "").lower()
            if not (
                credit
                and credit[2].upper() == self.currency
                and route == credit[4].replace(" ", "")
                and service.endswith(" " + credit[1])
                and self.memos[credit[1]] == 1
            ):
                return unknown
            return result(
                "service_credit",
                -Decimal(credit[3]),
                f"Deduct memo {credit[1].upper()} for {route.upper()}",
            )
        if service in {"storage", "bonded storage"}:
            storage = self.clause("storage", _STORAGE)
            held = text(self.fields, prefix + "days_held")
            if not (
                unit in {"day", "days"}
                and storage
                and storage[1].upper() == self.currency
                and re.fullmatch(r"\d{1,6}", held)
            ):
                return unknown
            days = max(0, int(held) - 1)
            return result(
                "storage_charge",
                Decimal(storage[2]) * days,
                f"{held} days less one free day, {days} × {storage[2]}",
            )
        if service not in _FREIGHT and service not in _SURCHARGES:
            return None
        if unit != "kg":
            return unknown
        weight = self.weight(prefix)
        if weight is None:
            return unknown
        if service in _FREIGHT:
            tiers = self.clause("carriage", _TIERS)
            if not tiers or tiers[2].upper() != self.currency:
                return unknown
            rate = Decimal(tiers[3] if weight < _integer(tiers[1]) else tiers[4])
        else:
            extras = self.clause("additions", _EXTRAS)
            if not extras or extras[1].upper() != self.currency:
                return unknown
            rate = Decimal(extras[2] if service.startswith("fuel") else extras[3])
        qty = text(row, "quantity")
        wrong_weight = bool(re.fullmatch(NUM, qty) and Decimal(qty) != weight)
        basis = f"Rounded higher of gross and dimensional weight, {weight} kg × {rate}"
        if amount == weight * rate and wrong_weight:
            return compare(item + "quantity", Decimal(qty), weight, basis)
        return result("chargeable_weight" if wrong_weight else "po_rate", weight * rate, basis)

    def settlement(self) -> list[Check]:
        if not self.active:
            return []
        terms = self.clause("settlement", _SETTLEMENT)
        if not terms or terms[1].upper() != self.currency:
            return (
                [Check(id="settlement_terms", outcome="unknown")]
                if "tariff_settlement" in self.fields
                else []
            )
        discount = money(self.fields.get("discount"), self.currency)
        return [
            compare(
                "tariff_rebate",
                abs(discount) if discount is not None else None,
                parse_amount(terms[2], self.currency)[0],
                "Fixed contractual rebate",
            ),
            compare(
                "advance_receipt",
                money(self.fields.get("amount_paid"), self.currency),
                parse_amount(terms[3], self.currency)[0],
                "Contractual deposit received",
            ),
        ]


def reconcile_sheets(
    fields: Item, tables: Sequence[Table], currency: str | None, pages: dict[int, Decimal]
) -> list[Check]:
    checks = []
    amounts = []
    seen = set()
    for table in tables:
        columns = keys(table)
        if table.role != "summary" or not {"air_waybill", "sheet", "amount"} <= set(columns):
            continue
        for cells in table.rows:
            data = {k: c.raw for k, c in zip(columns, cells, strict=True) if c}
            sheet = data.get("sheet", "")
            if not re.fullmatch(r"\d{1,2}", sheet):
                checks.append(Check(id="unresolved_sheet", outcome="unknown"))
                continue
            page = int(sheet)
            ref = awb(data.get("air_waybill", ""))
            key = f"summary_{sheet}_amount"
            actual = money(fields.get(key), currency)
            linked = (
                ref and ref == awb(text(fields, f"page_{page}_air_waybill")) and page not in seen
            )
            checks.append(
                compare(
                    key,
                    actual,
                    pages.get(page) if linked else None,
                    f"Printed shipment subtotal on page {page}",
                )
            )
            seen.add(page)
            if actual is not None:
                amounts.append(actual)
    if checks:
        expected = (
            sum(amounts, Decimal(0))
            if len(checks) == len(amounts) == len(seen) and seen == pages.keys()
            else None
        )
        checks.append(
            compare(
                "page_subtotals_sum",
                money(fields.get("subtotal"), currency),
                expected,
                "Sum of printed shipment summary amounts",
            )
        )
    return checks
