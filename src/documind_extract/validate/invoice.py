"""Reconcile observations with Decimal arithmetic, without filling missing values."""

from decimal import ROUND_HALF_UP, Decimal, localcontext

from ..extract.invoice.totals import PAGE_SUBTOTAL, decimal_places
from ..schemas import Check, StorageProposal, Table
from .billing import Billing, applicable
from .cargo import CargoChecks
from .common import Item, compare, money
from .conditions import verify_conditions
from .extensions import extensions
from .schedules import Schedules, reconcile, summary_amount
from .shipments import Shipments
from .tariff import Tariff, reconcile_sheets

REQUIRED = ("invoice_id", "supplier", "issue_date", "currency", "total")


def _adjustments(
    row: Item, base: Decimal, currency: str | None, basis: str, *, line: bool = False
) -> tuple[Decimal | None, str]:
    """Apply signed fees and deduct discounts once, regardless of printed sign."""
    for key in ("discount", "fees"):
        if key not in row or (row[key] is None and not line):
            continue
        if key == "discount" and row.get("discount_included") and not row.get("net_amount"):
            continue
        value = money(row[key], currency)
        if value is None:
            return None, basis
        if key == "discount":
            base -= abs(value)
            basis += " − discount"
        else:
            base += value
            basis += " + fees"
    if not line:
        for key, cell in row.items():
            if key.startswith("adjustment_"):
                adjustment = money(cell, currency)
                if adjustment is None:
                    return None, basis
                base += adjustment
                basis += " + signed " + key.removeprefix("adjustment_").upper()
    return base, basis


def _invoice_checks(
    fields: Item, currency: str | None, reasons: list[str], tables: tuple[Table, ...]
) -> list[Check]:
    subtotal = money(fields.get("subtotal"), currency)
    total = money(fields.get("total"), currency)
    adjusted, basis = (
        (None, "Subtotal")
        if subtotal is None
        else _adjustments(fields, subtotal, currency, "Subtotal")
    )
    checks = []
    if fields.get("net_amount"):
        net = money(fields["net_amount"], currency)
        checks.append(compare("net_sum", net, adjusted, basis))
        basis = "Net amount"
    else:
        net = adjusted
    tax = money(fields.get("tax"), currency)
    gross = net
    if not fields.get("tax_included"):
        gross = net + tax if net is not None and tax is not None else None
        basis += " + tax"
    if subtotal is None and tax is not None and not fields.get("net_amount"):
        schedules = summary_amount(tables, currency, fields)
        if schedules is not None:
            gross = schedules + tax
            basis = "Sum of printed schedules + tax"
    checks.append(compare("invoice_sum", total, gross, basis))
    if fields.get("amount_paid") or fields.get("balance_due"):
        paid = money(fields.get("amount_paid"), currency)
        balance = money(fields.get("balance_due"), currency)
        # The review link opens balance_due, so solve for that field.
        expected = total - paid if total is not None and paid is not None else None
        checks.append(compare("payment_balance", balance, expected, "Gross total − amount paid"))
        # Compare against the printed charges without filling in a missing gross
        # total or payment. An unreadable payment makes the suggestion unsafe.
        if fields.get("total") is None and gross is not None and balance is not None:
            if paid is not None:
                checks.append(
                    compare("calculated_balance", balance, gross - paid, basis + " − amount paid")
                )
            elif fields.get("amount_paid") is None and balance != gross:
                checks.append(
                    compare(
                        "calculated_balance",
                        balance,
                        gross,
                        basis + " (before any unlisted payment or credit)",
                    )
                )
                reasons.append("unexplained_balance_difference")
    return checks


def _item_checks(
    items: tuple[Item, ...],
    fields: Item,
    currency: str | None,
    reasons: list[str],
    tables: tuple[Table, ...],
    proposal: StorageProposal | None,
) -> list[Check]:
    checks = []
    quantum = Decimal(1).scaleb(-decimal_places(currency))
    cargo = CargoChecks(fields, currency, quantum)
    schedules = Schedules(fields, items, tables, currency, quantum)
    shipments = (
        Shipments(fields, items, tables, currency, quantum, proposal)
        if any(k.startswith("shipment_") and k.endswith("_subtotal") for k in fields)
        else None
    )
    tariff = Tariff(fields, items, currency, quantum)
    checks.extend(tariff.settlement())
    amounts = []
    by_page: dict[int, list[Decimal | None]] = {}
    inline = extensions(fields, items, currency, quantum)
    for index, row in enumerate(items, 1):
        amount = money(row.get("amount"), currency)
        net = money(row.get("net_amount"), currency)
        for key, cell in row.items():
            if cell is None:
                reasons.append(f"item_{index}_missing_{key}")
            elif cell.value is None:
                reasons.append(f"item_{index}_ambiguous_{key}")
            if cell and cell.currency and cell.currency != currency:
                reasons.append(f"item_{index}_currency_mismatch")
        if "net_amount" in row:
            tax = money(row.get("tax"), currency)
            expected = net + tax if net is not None and tax is not None else None
            checks.append(compare(f"item_{index}_gross", amount, expected, "Net amount + line tax"))
        # A lone amount alongside a separate tax column may be net or gross.
        # Keep both observations, but do not assume a tax basis.
        unclear_tax = "tax" in row and "net_amount" not in row
        if unclear_tax:
            reasons.append(f"item_{index}_unclear_tax_basis")
        scoped = shipments is not None and "shipment" in row
        contract = shipments.check(index, row) if scoped and shipments else None
        if scoped:
            checks.append(contract or Check(id=f"item_{index}_billing_terms", outcome="unknown"))
        elif tariff_check := tariff.check(index, row):
            checks.append(tariff_check)
        elif schedule_checks := schedules.check(index, row):
            checks.extend(schedule_checks)
        elif rule := cargo.check(index, row, reasons):
            checks.append(rule)
        elif "quantity" in row or "unit_price" in row:
            quantity = row.get("quantity")
            price = money(row.get("unit_price"), currency)
            calculated = None
            basis = "Quantity × unit price"
            if quantity and quantity.value is not None and price is not None and not unclear_tax:
                qty = Decimal(str(quantity.value))
                calculated, basis = _adjustments(
                    row, qty * price, currency, f"{qty:,f} × {price:,f}", line=True
                )
                if calculated is not None:
                    calculated = calculated.quantize(quantum, rounding=ROUND_HALF_UP)
            checks.append(
                compare(
                    f"item_{index}_amount",
                    net if "net_amount" in row else amount,
                    calculated,
                    basis,
                )
            )
        elif index in inline:
            checks.append(inline[index])
        value = net if "net_amount" in row and not fields.get("tax_included") else amount
        if amount is None or unclear_tax:
            value = None
        if value is not None:
            amounts.append(value)
        if column := row.get("amount"):
            page = column.page
        else:
            page = next((cell.page for cell in row.values() if cell and cell.page), None)
        if page:
            by_page.setdefault(page, []).append(value)
    page_totals: dict[int, Decimal] = {}
    for key, field in fields.items():
        if match := PAGE_SUBTOTAL.fullmatch(key):
            printed = money(field, currency)
            if printed is not None:
                page_totals[int(match[1])] = printed
            printed_rows = by_page.get(int(match[1]), [])
            known = [value for value in printed_rows if value is not None]
            expected_sum = (
                sum(known, Decimal(0)) if known and len(known) == len(printed_rows) else None
            )
            checks.append(
                compare(
                    key,
                    money(field, currency),
                    expected_sum,
                    f"Sum of line items on page {match[1]}",
                )
            )
    if shipments:
        checks.extend(shipments.reconcile())
        if sum(map(len, shipments.groups.values())) != len(items):
            reasons.append("unassigned_shipment_rows")
        return checks
    if summaries := reconcile_sheets(fields, tables, currency, page_totals):
        return checks + summaries
    if any(t.role == "summary" for t in tables):
        if set(page_totals) != set(by_page):
            reasons.append("missing_schedule_subtotal")
        return checks
    # For itemized shipments reconcile each level once. A page arithmetic
    # error must not also be reported as a separate combined-subtotal error.
    if by_page and by_page.keys() == page_totals.keys() and all("air_waybill" in r for r in items):
        checks.append(
            compare(
                "page_subtotals_sum",
                money(fields.get("subtotal"), currency),
                sum(page_totals.values(), Decimal(0)),
                "Sum of printed shipment subtotals",
            )
        )
        return checks
    item_total = sum(amounts, Decimal(0)) if len(amounts) == len(items) else None
    checks.append(
        compare(
            "items_sum",
            money(fields.get("subtotal"), currency),
            item_total,
            "Sum of all line items",
        )
    )
    return checks


def validate_invoice(
    fields: Item,
    items: tuple[Item, ...] = (),
    tables: tuple[Table, ...] = (),
    proposal: StorageProposal | None = None,
    warnings: tuple[str, ...] = (),
    *,
    billing_history: list[Billing] | None = None,
) -> tuple[tuple[Check, ...], tuple[str, ...]]:
    reasons = ["uncalibrated_policy"]
    for key, field in fields.items():
        if field is None and key in REQUIRED:
            reasons.append(f"missing_{key}")
        elif field is not None and field.value is None:
            reasons.append(f"conflicting_{key}" if field.candidates else f"ambiguous_{key}")

    code = fields.get("currency")
    currency = code.value if code and isinstance(code.value, str) else None
    with localcontext() as context:
        context.prec = 50
        checks = _invoice_checks(fields, currency, reasons, tables)
        checks.extend(reconcile(fields, tables, currency))
        if applicable(fields, items):
            billing = Billing(
                fields, items, tables, currency, billing_history[0] if billing_history else None
            )
            if billing_history is not None:
                billing_history[:] = [billing]
            checks = [c for c in checks if c.id != "payment_balance"]
            checks.extend(billing.checks)
            checks.extend(
                billing.settlement(any(w.endswith("_no_readable_text") for w in warnings))
            )
        elif items:
            checks.extend(_item_checks(items, fields, currency, reasons, tables, proposal))
        verify_conditions(fields, items, tables, currency, checks, warnings)
    if any(w.endswith("_no_readable_text") for w in warnings):
        reasons.append("incomplete_ocr")
        checks = [
            Check(id=c.id, outcome="unknown") if c.id in {"items_sum", "page_subtotals_sum"} else c
            for c in checks
        ]
    reasons.extend(
        f"{check.id}_mismatch"
        for check in checks
        if check.outcome == "fail" and check.id not in {"corrected_payable", "corrected_total"}
    )
    return tuple(checks), tuple(dict.fromkeys(reasons))
