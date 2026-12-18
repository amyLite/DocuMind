"""Reconcile plain air-cargo charges against explicit invoice terms."""

import re
from decimal import ROUND_HALF_UP, Decimal

from ..extract.invoice.cargo import AWB, FREIGHT, GROUPED, REBATE, TERMS, WEIGHT
from ..extract.invoice.totals import parse_amount
from ..schemas import Check
from .common import Item, compare, money


def _text(row: Item, key: str) -> str:
    field = row.get(key)
    return field.value.strip() if field and isinstance(field.value, str) else ""


def _clause(fields: Item, key: str) -> re.Match[str] | None:
    return re.fullmatch(TERMS[key], _text(fields, key).rstrip(".:"), re.I)


def _rate(
    match: re.Match[str] | None, currency: str | None, *, reverse: bool = False
) -> Decimal | None:
    if not match or not currency:
        return None
    code, raw = (match[2], match[1]) if reverse else (match[1], match[2])
    if code.upper() != currency:
        return None
    value, _ = parse_amount(raw, currency)
    return value if value is not None and value >= 0 else None


def _awb(value: str) -> str:
    return re.sub(r"[- ]", "", value) if re.fullmatch(AWB, value) else ""


def _weight(raw: str) -> Decimal | None:
    if re.fullmatch(WEIGHT, raw) or re.fullmatch(GROUPED, raw):
        return Decimal(raw.replace(",", ""))
    return None


class CargoChecks:
    """Only one documentation charge may survive for each explicitly covered AWB."""

    def __init__(self, fields: Item, currency: str | None, quantum: Decimal):
        self.fields = fields
        self.currency = currency
        self.quantum = quantum
        self.documentation: dict[str, str] = {}
        self.clauses = {k: _clause(fields, k) for k in TERMS}

    def _source(self, key: str) -> str:
        field = self.fields.get(key)
        return f" on page {field.page}" if field and field.page else ""

    def check(self, index: int, row: Item, reasons: list[str]) -> Check | None:
        # Do not override the ordinary discount, fee or tax calculations.
        if "air_waybill" not in row or row.keys() & {"discount", "fees", "tax", "net_amount"}:
            return None
        cell = row.get("amount")
        amount = money(cell, self.currency)
        price = money(row.get("unit_price"), self.currency)
        qty = _text(row, "quantity")
        if (
            not cell
            or not cell.page
            or amount is None
            or price is None
            or not re.fullmatch(WEIGHT, qty)
        ):
            return None
        page = f"page_{cell.page}_"
        item = f"item_{index}_"
        fields = self.fields
        quantity = Decimal(qty)
        service = _text(row, "description").casefold()
        waybill = _text(row, "air_waybill")
        awb = _awb(waybill)
        section = _text(fields, page + "air_waybill")
        route = _text(fields, page + "route")
        location = f" ({route})" if route else ""
        wrong_section = bool(awb and _awb(section) and awb != _awb(section))

        def unknown(reason: str) -> Check:
            reasons.append(item + reason)
            return Check(id=item + "billing_terms", outcome="unknown")

        if service in {"documentation", "awb documentation"}:
            if not awb and "po_documentation" in fields:
                return unknown("unverified_documentation")
            clause = self.clauses["po_documentation"]
            if "po_documentation" in fields and _rate(clause, self.currency) is None:
                return unknown("unverified_documentation")
            if clause and amount >= 0 and _rate(clause, self.currency) is not None:
                if original := self.documentation.get(awb):
                    basis = (
                        f"PO{self._source('po_documentation')} allows documentation once "
                        f"per AWB {waybill}. "
                        f"Already billed on {original}."
                    )
                    if wrong_section:
                        basis += f" This shipment{location} uses AWB {section}."
                    return compare(
                        item + "duplicate_documentation",
                        amount,
                        Decimal(0).quantize(self.quantum),
                        basis,
                    )
                if amount > 0 and not wrong_section:
                    line = _text(row, "line_number") or str(index)
                    self.documentation[awb] = f"page {cell.page}, line {line}{location}"
        if wrong_section:
            return unknown("waybill_outside_shipment")
        if service == "service credit":
            if not self.clauses["po_service_credit"] or not awb or _awb(section) != awb:
                return unknown("unverified_credit")
            memo = _text(fields, page + "credit_memo_rebate")
            rebate = _rate(re.fullmatch(REBATE, memo, re.I), self.currency)
            if rebate is None:
                return unknown("unverified_credit")
            basis = f"Credit memo on page {cell.page} reduces the amount due by {rebate:,.2f}"
            return compare(
                item + "service_credit",
                amount,
                -rebate.quantize(self.quantum, rounding=ROUND_HALF_UP),
                basis,
            )
        unit = _text(row, "unit").upper()
        fuel = service == "fuel surcharge"
        conditional = fuel and "po_fuel_discount" in fields
        rate_key = "po_" + service.replace(" ", "_")
        if conditional and (not awb or unit != "KG" or _awb(section) != awb):
            return unknown("unverified_fuel_discount")
        if unit != "KG" or not awb:
            if service in ("security screening", "fuel surcharge") and rate_key in fields:
                return unknown("unverified_billing_unit")
            return None
        weight = quantity
        rate = price
        facts = []
        if "po_weight_basis" in fields or "po_kg_charges" in fields:
            gross = _weight(_text(fields, page + "gross_weight_kg"))
            volume = _weight(_text(fields, page + "volume_weight_kg"))
            if (
                not self.clauses["po_weight_basis"]
                or not self.clauses["po_kg_charges"]
                or _awb(section) != awb
                or gross is None
                or volume is None
            ):
                return unknown("unverified_chargeable_weight")
            weight = max(gross, volume)
            if weight != quantity:
                facts.append(
                    f"Higher of gross {gross} and volume {volume} kg, billed {qty} kg"
                    f" (PO{self._source('po_weight_basis')})"
                )
        agreed = None
        if service == "air freight" and _awb(section) == awb:
            rate_key = page + "freight_rate"
            match = re.fullmatch(FREIGHT, _text(fields, rate_key), re.I)
            agreed = _rate(match, self.currency, reverse=True)
        elif service in ("fuel surcharge", "security screening"):
            agreed = _rate(self.clauses[rate_key], self.currency)
        if (
            service in ("fuel surcharge", "security screening", "air freight")
            and rate_key in fields
            and agreed is None
        ):
            return unknown("unverified_rate")
        if agreed is not None and agreed != price:
            rate = agreed
            facts.append(
                f"PO {service} rate {rate:f}/kg{self._source(rate_key)}, billed {price:f}/kg"
            )

        expected = weight * rate
        if conditional:
            term = self.clauses["po_fuel_discount"]
            kind = _text(fields, page + "cargo_type").casefold()
            if (
                term is None
                or agreed is None
                or kind not in {"refrigerated", "non-refrigerated"}
                or not self.clauses["po_weight_basis"]
                or not self.clauses["po_kg_charges"]
            ):
                return unknown("unverified_fuel_discount")
            threshold = Decimal(term[1].replace(",", ""))
            percent = Decimal(term[2])
            if weight > threshold and kind == "non-refrigerated":
                expected *= 1 - percent / 100
                facts.append(
                    f"PO{self._source('po_fuel_discount')} gives {percent}% off fuel "
                    f"above {threshold} kg for non-refrigerated cargo on page {cell.page}"
                )
        if not facts and not conditional:
            return None
        expected = expected.quantize(self.quantum, rounding=ROUND_HALF_UP)
        basis = ". ".join([f"{weight:,f} kg × {rate:,f}", *facts])
        # Once the amount is corrected, direct review to any remaining wrong input.
        if amount == expected:
            if weight != quantity:
                return compare(item + "quantity", quantity, weight, basis)
            if price != rate:
                return compare(item + "unit_price", price, rate, basis)
        rule = "chargeable_weight" if weight != quantity else "po_rate"
        if conditional and price == rate and weight == quantity:
            rule = "fuel_discount"
        return compare(item + rule, amount, expected, basis)
