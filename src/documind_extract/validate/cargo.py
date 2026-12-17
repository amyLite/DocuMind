"""Reconcile plain air-cargo charges against explicit invoice terms."""

import re
from decimal import ROUND_HALF_UP, Decimal

from ..extract.invoice.cargo import AWB, FREIGHT, REBATE, TERMS, WEIGHT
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


class CargoChecks:
    """Only one documentation charge may survive for each explicitly covered AWB."""

    def __init__(self, fields: Item, currency: str | None, quantum: Decimal):
        self.fields = fields
        self.currency = currency
        self.quantum = quantum
        self.documentation: dict[str, str] = {}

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
        if service in {"documentation", "awb documentation"} and awb:
            clause = _clause(fields, "po_documentation")
            if clause and amount >= 0 and _rate(clause, self.currency) is not None:
                if original := self.documentation.get(awb):
                    basis = (
                        f"PO allows documentation once per AWB {waybill}. "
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
                if amount > 0:
                    line = _text(row, "line_number") or str(index)
                    self.documentation[awb] = f"page {cell.page}, line {line}{location}"
        if wrong_section:
            reasons.append(item + "waybill_outside_shipment")
            return None
        if service == "service credit" and _clause(fields, "po_service_credit"):
            memo = _text(fields, page + "credit_memo_rebate")
            rebate = _rate(re.fullmatch(REBATE, memo, re.I), self.currency)
            if rebate is None:
                rebate = abs(quantity * price)
                basis = "PO service credits reduce the amount due"
            else:
                basis = f"Credit memo on page {cell.page} reduces the amount due by {rebate:,.2f}"
            return compare(
                item + "service_credit",
                amount,
                -rebate.quantize(self.quantum, rounding=ROUND_HALF_UP),
                basis,
            )
        if _text(row, "unit").upper() != "KG" or not awb:
            return None
        weight = quantity
        rate = price
        facts = []
        if _clause(fields, "po_weight_basis") and _clause(fields, "po_kg_charges"):
            gross = _text(fields, page + "gross_weight_kg")
            volume = _text(fields, page + "volume_weight_kg")
            if (
                _awb(section) == awb
                and re.fullmatch(WEIGHT, gross)
                and re.fullmatch(WEIGHT, volume)
            ):
                weight = max(Decimal(gross), Decimal(volume))
                if weight != quantity:
                    facts.append(f"Higher of gross {gross} and volume {volume} kg, billed {qty} kg")
            else:
                reasons.append(item + "unverified_chargeable_weight")
        if service == "air freight" and _awb(section) == awb:
            match = re.fullmatch(FREIGHT, _text(fields, page + "freight_rate"), re.I)
            agreed = _rate(match, self.currency, reverse=True)
        elif service in ("fuel surcharge", "security screening"):
            agreed = _rate(_clause(fields, "po_" + service.replace(" ", "_")), self.currency)
        else:
            agreed = None
        if agreed is not None and agreed != price:
            rate = agreed
            facts.append(f"PO {service} rate {rate:f}/kg, billed {price:f}/kg")
        if not facts:
            return None
        expected = (weight * rate).quantize(self.quantum, rounding=ROUND_HALF_UP)
        basis = ". ".join([*facts, f"{weight:,f} kg × {rate:,f}"])
        # Once the amount is corrected, direct review to any remaining wrong input.
        if amount == expected:
            if weight != quantity:
                return compare(item + "quantity", quantity, weight, basis)
            return compare(item + "unit_price", price, rate, basis)
        rule = "chargeable_weight" if weight != quantity else "po_rate"
        return compare(item + rule, amount, expected, basis)
