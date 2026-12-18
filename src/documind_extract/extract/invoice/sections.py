"""Project detected grids onto invoice roles, retaining the untouched source tables."""

import re
from collections.abc import Sequence

from ...schemas import Table
from ..layout import Line, Sections, cell, groups, text
from ..relations import name
from ..tables import Grid
from .details import Observations, Part
from .items import _NAMES, Cells
from .totals import NUMBER, parse_amount

SCHEDULE_AMOUNT = re.compile(r"schedule_[a-z0-9_-]{1,32}_amount")
_COMPONENTS = {"handling", "storage", "transfer", "freight", "fuel"}
_KEYS = {
    "to": "destination",
    "billable_kg": "bill_kg",
    "billed_kg": "bill_kg",
    "weight_kg": "bill_kg",
    "work_order": "description",
    "charge_category": "description",
    "activity": "description",
    "procedure": "description",
    "task": "description",
    "line_id": "line_number",
    "line_no": "line_number",
    "memo_no": "memo",
    "line_value": "amount",
    "sum": "amount",
    "extended_cost": "amount",
}
_STACK = {
    "invoice no": "invoice_id",
    "invoice number": "invoice_id",
    "invoice id": "invoice_id",
    "issued": "issue_date",
    "issue date": "issue_date",
    "due": "due_date",
    "due date": "due_date",
    "order": "purchase_order",
    "currency": "currency",
}
_TERMS = re.compile(
    r"\b(?:agreed rates|contract(?:ual)? (?:terms|rates)|rate schedule|agreed charges)\b", re.I
)
_SUM = re.compile(r"(?:schedule|section) +([\w.-]+) *(?:/|[-–:]|subtotal) *.*", re.I)


def keys(table: Table) -> list[str]:
    result = []
    for j, heading in enumerate(table.headers):
        label = name(heading.raw)
        key = _KEYS.get(label, _NAMES.get(label.replace("_", " "), label))
        if not key or key in result or len(key) > 64:
            key = f"column_{j + 1}"
        result.append(key)
    return result


def classify(grids: list[Grid]) -> list[Grid]:
    result = []
    for grid in grids:
        columns = set(keys(grid.table))
        if columns & {"supplier", "vendor", "seller"} and columns & {
            "bill_to",
            "customer",
            "buyer",
        }:
            continue
        if "schedule" in columns and "amount" in columns:
            role = "summary"
        elif "amount" in columns or "net_amount" in columns:
            role = "charges"
        elif "air_waybill" in columns or any(k.endswith(("_id", "_ref", "_code")) for k in columns):
            role = "reference"
        else:
            role = "unclassified"
        grid.table = grid.table.model_copy(update={"role": role})
        result.append(grid)
    return result


def project(table: Table) -> list[Cells]:
    fields = keys(table)
    return [
        {key: [value] if value else [] for key, value in zip(fields, row, strict=True)}
        for row in table.rows
    ]


def summary_fields(table: Table, found: Observations) -> None:
    columns = keys(table)
    for row in table.rows:
        reference = row[columns.index("schedule")]
        value = row[columns.index("amount")]
        if reference and value:
            key = f"schedule_{reference.raw.lower()}_amount"
            if SCHEDULE_AMOUNT.fullmatch(key):
                found[key].append((value,))


def specialized(table: Table) -> bool:
    columns = set(keys(table))
    return bool(
        columns & _COMPONENTS
        or "memo" in columns
        or ("air_waybill" in columns and any(name(h.raw) == "work_order" for h in table.headers))
    )


def sidebar(lines: list[Line], found: Observations) -> None:
    for row, following in zip(lines, lines[1:], strict=False):
        label = text(row).lower().rstrip(".:")
        if label.startswith("due ") and "net" in label:
            label = "due"
        key = _STACK.get(label)
        if key and following[0].y - row[0].y < 0.08 and (value := cell(following)):
            if text(following).lower().rstrip(".:") not in _STACK:
                found[key].append((value,))


def financial(lines: Sequence[Line], found: Observations, page: int) -> None:
    for row in lines:
        parts = groups(row)
        if len(parts) < 2:
            continue
        value = cell(parts[-1])
        if not value or parse_amount(value.raw)[0] is None:
            continue
        left = Part([word for part in parts[:-1] for word in part])
        label = left.text.rstrip(":")
        if total := re.fullmatch(
            rf"(?:invoice|grand) total including (?:tax|vat) of ((?:[A-Z]{{3}} )?{NUMBER})",
            label,
            re.I,
        ):
            found["total"].append((value,))
            found["tax"].append((left.span(*total.span(1)),))
        elif match := re.fullmatch(r"advance (?:received|payment)(?: */ *([\w-]+))?", label, re.I):
            found["amount_paid"].append((value,))
            found["advance_label"].append((left.span(),))
            if match[1]:
                found["advance_reference"].append((left.span(*match.span(1)),))
        elif re.fullmatch(r"balance due */ *[0-9/-]+", label, re.I):
            found["balance_due"].append((value,))
        elif section := _SUM.fullmatch(label):
            found[f"page_{page}_subtotal"].append((value,))
            found[f"page_{page}_schedule"].append((left.span(*section.span(1)),))
        elif re.fullmatch(r"net (?:account )?adjustments", label, re.I):
            found[f"page_{page}_subtotal"].append((value,))
            found[f"page_{page}_category"].append((left.span(4),))


def term_lines(sections: Sections, grids: list[Grid], found: Observations) -> set[int]:
    """Read aligned clause names and wrapped prose only in an explicit terms section."""
    lines = sections.body
    start = next((i for i, line in enumerate(lines) if _TERMS.search(text(line))), None)
    if start is None:
        return set()
    skip = set()
    index = ""
    indent = 0.0
    occupied = {i for g in grids for i in range(g.start, g.end)}
    for i in range(start + 1, len(lines)):
        if i in occupied:
            index = ""
            continue
        line = lines[i]
        raw = text(line)
        if re.search(r"\b(?:amounts|rates) in [A-Z]{3}\b", raw, re.I):
            found["rate_scope"].append((Part(line).span(),))
            continue
        parts = groups(line)
        if len(parts) >= 2 and re.fullmatch(r"[a-zA-Z][a-zA-Z -]{1,32}", text(parts[0])):
            key = name(text(parts[0]))
            if key in {
                "net",
                "tax",
                "total",
                "subtotal",
                "invoice_total",
                "balance_due",
                "supplier",
                "currency",
            }:
                index = ""
                continue
            if not re.search(
                r"\d|\b(?:per|free|deduct|including|only|apply|charges?)\b", raw, re.I
            ):
                continue
            index = "terms_" + key
            indent = parts[1][0].box[0]
            found[index].append((Part(line).span(),))
            skip.add(i)
        elif (
            index and abs(line[0].box[0] - indent) < 0.035 and line[0].y - lines[i - 1][0].y < 0.075
        ):
            found[index][-1] += (Part(line).span(),)
            skip.add(i)
        else:
            index = ""
    return skip
