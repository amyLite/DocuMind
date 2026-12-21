"""Project detected grids onto invoice roles, retaining the untouched source tables."""

import re
from collections.abc import Sequence

from ...expressions import has_product_column
from ...schemas import Table
from ..layout import Line, Sections, cell, groups, text
from ..relations import column_names, name
from ..semantics import predict
from ..tables import Grid
from .columns import by_subtotal, infer
from .details import Observations, Part
from .items import _NAMES, Cells
from .totals import NUMBER, parse_amount
from .transfers import transfers

MONEY_HEADER = re.compile(r"(?i:net|amount|total) ([A-Z]{3})")
SCHEDULE_AMOUNT = re.compile(r"schedule_[a-z0-9_-]{1,32}_amount")
SECTION_MONEY = re.compile(
    r"(?:(?:freight|services|adjustments)_carried|shipment_[a-z0-9-]{1,24}_subtotal|summary_[a-z0-9-]{1,24}_amount|adjustment_[a-z0-9-]{1,32})"
)
_COMPONENTS = {"handling", "storage", "transfer", "freight", "fuel"}
_KEYS = {
    "to": "destination",
    "billable_kg": "bill_kg",
    "billed_kg": "bill_kg",
    "accepted_pieces": "accepted_pcs",
    "hours_held": "elapsed_h",
    "weight_kg": "bill_kg",
    "work_order": "description",
    "charge_category": "description",
    "activity": "description",
    "procedure": "description",
    "task": "description",
    "ln": "line_number",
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
    "purchase order": "purchase_order",
    "currency": "currency",
}
_TERMS = re.compile(
    r"\b(?:agreed rates|contract(?:ual)? (?:terms|rates)|rate schedule|agreed charges)\b", re.I
)
_SUM = re.compile(r"(?:schedule|section) +([\w.-]+) *(?:/|[-–:]|subtotal) *.*", re.I)


def keys(table: Table) -> list[str]:
    result = []
    labels = column_names(table)
    for j, heading in enumerate(table.headers):
        label = labels[j]
        if MONEY_HEADER.fullmatch(heading.raw):
            label = "amount"
        key = _KEYS.get(label, _NAMES.get(label.replace("_", " "), label))
        if (key == "lot" and labels.count("lot") > 1) or (
            key == "term" and labels.count("period") + labels.count("term") > 1
        ):
            key = ""
        if not key or key in result or len(key) > 64:
            key = f"column_{j + 1}"
        result.append(key)
    # Shipment grids often label the service "Charge". Resolve this before
    # considering an AI proposal so a known layout leaves the fallback free.
    if "description" not in result and {"charge", "quantity", "unit_price", "amount"} <= set(
        result
    ):
        index = result.index("charge")
        if any(
            (value := row[index]) and re.search(r"[a-zA-Z]{2}", value.raw) for row in table.rows
        ):
            result[index] = "description"
    return result


def classify(grids: list[Grid], layout: list[Line]) -> list[Grid]:
    result = []
    for grid in grids:
        labels = keys(grid.table)
        columns = set(labels)
        if columns & {"supplier", "vendor", "seller", "issued_by"} and columns & {
            "bill_to",
            "customer",
            "buyer",
        }:
            continue
        if {"issue_date", "purchase_order"} <= columns and any("bill_to" in c for c in columns):
            continue
        if "amount" in columns and (
            {"entry", "ledger", "support"} <= columns
            or "schedule" in columns
            or {"sheet", "air_waybill"} <= columns
            or {"lot", "air_waybill", "source_page"} <= columns
        ):
            role = "summary"
        elif has_product_column(grid.table, labels):
            grid.mapped = tuple(labels)
            role = "charges"
        elif not {"schedule", "sheet", "ledger"} & columns and transfers(grid.table, labels):
            role = "summary"
        elif mapped := infer(grid.table, labels) or (
            by_subtotal(grid.table, labels, layout[grid.end]) if grid.end < len(layout) else ()
        ):
            grid.mapped = mapped
            role = "charges"
        elif "amount" in columns or "net_amount" in columns:
            role = "charges"
        elif (
            (
                "lot" in columns
                and bool(columns & {"elapsed_h", "accepted_pcs", "bill_kg", "approved_h"})
            )
            or {"pieces", "gross_kg"} <= columns
            or "air_waybill" in columns
            or any(k.endswith(("_id", "_ref", "_code")) for k in columns)
        ):
            role = "reference"
        else:
            role = "unclassified"
        grid.table = grid.table.model_copy(update={"role": role})
        result.append(grid)
    return result


def project(table: Table, mapped: tuple[str, ...] = ()) -> list[Cells]:
    fields = list(mapped) or keys(table)
    return [
        {key: [value] if value else [] for key, value in zip(fields, row, strict=True)}
        for row in table.rows
    ]


def summary_fields(table: Table, found: Observations) -> None:
    columns = keys(table)
    if not {"ledger", "schedule", "sheet"} & set(columns) and (
        entries := transfers(table, columns)
    ):
        for entry in entries:
            found[f"summary_{entry.page}_amount"].append((entry.amount,))
        return
    for row in table.rows:
        if "ledger" in columns:
            label = row[columns.index("ledger")]
            value = row[columns.index("amount")]
            if label and value:
                key = {
                    "invoice total": "total",
                    "advance applied": "amount_paid",
                    "station services": "services_carried",
                    "services": "services_carried",
                    "air transport": "freight_carried",
                    "freight": "freight_carried",
                    "adjustments": "adjustments_carried",
                }.get(label.raw.casefold())
                if re.fullmatch(r"invoice total,? (?:zero|no) tax", label.raw, re.I):
                    key = "total"
                if re.fullmatch(r"[a-z ]{1,32} and adjustments", label.raw, re.I):
                    key = "adjustments_carried"
                if key:
                    found[key].append((value,))
                    if key == "amount_paid":
                        found["advance_label"].append((label,))
            continue
        schedule = "schedule" in columns
        reference = row[
            columns.index("schedule" if schedule else "sheet" if "sheet" in columns else "lot")
        ]
        value = row[columns.index("amount")]
        if reference and value:
            key = f"schedule_{reference.raw.lower()}_amount"
            if not schedule:
                key = f"summary_{reference.raw.lower()}_amount"
            if SCHEDULE_AMOUNT.fullmatch(key) or SECTION_MONEY.fullmatch(key):
                found[key].append((value,))


def specialized(table: Table) -> bool:
    columns = set(keys(table))
    return bool(
        columns & _COMPONENTS
        or columns & {"visit_id", "period", "shipment", "shipment_id"}
        or "lot" in columns
        or "adjustment" in columns
        or any(MONEY_HEADER.fullmatch(h.raw) for h in table.headers)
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
        elif re.fullmatch(r"consolidated shipments|total shipments", label, re.I):
            found["subtotal"].append((value,))
        elif adjustment := re.fullmatch(
            r"(?:(?:volume )?rebate|(?:service )?credit) */ *([a-z0-9-]{1,32})", label, re.I
        ):
            found[f"adjustment_{adjustment[1].lower()}"].append((value,))
        elif section := _SUM.fullmatch(label):
            found[f"page_{page}_subtotal"].append((value,))
            found[f"page_{page}_schedule"].append((left.span(*section.span(1)),))
            # Preserve the title as independent corroboration of any later page link.
            if len(parts) >= 4 and text(parts[1]) in {"/", "-", "–", ":"}:
                stop = -2 if re.fullmatch("[A-Z]{3}", text(parts[-2])) else -1
                if category := cell([w for part in parts[2:stop] for w in part]):
                    found[f"page_{page}_section_title"].append((category,))
        elif re.fullmatch(r"net (?:account )?adjustments", label, re.I):
            found[f"page_{page}_subtotal"].append((value,))
            found[f"page_{page}_category"].append((left.span(4),))


_CONJUNCTION = re.compile(r" +(?:and|&|/) +", re.I)
# A second section title is distinct from a restriction on the rate card.
_SECTION_NOUNS = {"settlement", "terms", "adjustments", "fees", "payments", "credits", "charges"}


def _pricing_section(lines: list[Line]) -> int | None:
    """Use the surrounding price clauses to corroborate a short heading."""
    for i, line in enumerate(lines):
        heading = text(line).strip(" :.")
        if _TERMS.fullmatch(heading):
            return i
        if len(heading) > 90 or " " not in heading or not heading[0].isalpha():
            continue
        parts = _CONJUNCTION.split(heading.casefold())
        if len(parts) > 1:
            # Reject an unparsed qualifier on either side of a joint heading.
            titles = [p for p in parts if not set(p.split()) <= _SECTION_NOUNS]
            if len(titles) != 1:
                continue
            heading = titles[0]
            if _TERMS.fullmatch(heading):
                return i
        guess = predict(heading)
        if not guess or guess.role != "pricing":
            continue
        for below in lines[i + 1 : i + 5]:
            cells = groups(below)
            if len(cells) < 2 or not re.fullmatch(r"[a-zA-Z][a-zA-Z -]{1,32}", text(cells[0])):
                continue
            body = text(below[len(cells[0]) :])
            if re.search(r"\d", body) and re.search(
                r"/[a-z]+|\b(?:per|free|once|maximum|minimum|progressive)\b", body, re.I
            ):
                return i
    return None


def term_lines(sections: Sections, grids: list[Grid], found: Observations) -> set[int]:
    """Read aligned clause names and wrapped prose only in an explicit terms section."""
    lines = sections.body
    start = _pricing_section(lines)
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
        if re.search(r"\b(?:amounts|rates) in [A-Z]{3}\b", raw, re.I) or re.match(
            r"^(?:except|unless|excluding|subject to|provided that|only if|if|excludes)\b",
            raw,
            re.I,
        ):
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


def metadata(lines: list[Line], found: Observations) -> None:
    """Read side-by-side labels with values on the following baseline."""
    for i, line in enumerate(lines):
        part = Part(line)
        if title := re.search(r"\binvoice */ *([A-Z0-9][\w.-]{2,40})$", part.text, re.I):
            if any(c.isdigit() for c in title[1]):
                found["invoice_id"].append((part.span(*title.span(1)),))
        if scope := re.search(r"\ball charges in ([A-Z]{3})\.?$", part.text, re.I):
            found["charge_currency"].append((part.span(*scope.span(1)),))
            found["currency"].append((part.span(*scope.span(1)),))
        if i + 1 == len(lines) or not re.match(r"issued?\b", part.text, re.I):
            continue
        labels = groups(line)
        values = groups(lines[i + 1])
        if (
            len(labels) != len(values)
            or len(labels) < 2
            or not any(text(label).lower().startswith("due") for label in labels)
            or not re.fullmatch(r"\d[\d/-]+", text(values[0]))
        ):
            continue
        for label, value in zip(labels, values, strict=True):
            key = _STACK.get(re.split(r"\s+[•-]?\s*net\b", text(label).lower())[0])
            if key in {"issue_date", "due_date", "purchase_order"} and (source := cell(value)):
                found[key].append((source,))


def shipment(lines: list[Line], start: int, grid: Grid, found: Observations) -> Cells | None:
    """Bind a charge grid to its own footer and the heading after the previous grid."""
    if grid.table.role != "charges" or grid.end >= len(lines):
        return None
    footer = Part(lines[grid.end])
    match = re.fullmatch(
        rf"(?:shipment|lot) ([a-z0-9-]{{1,24}}) */? *sub ?total *:? *({NUMBER})", footer.text, re.I
    )
    if not match:
        return None
    lot = footer.span(*match.span(1))
    found[f"shipment_{lot.raw.lower()}_subtotal"].append((footer.span(*match.span(2)),))
    refs = []
    for line in lines[start : grid.start]:
        part = Part(line)
        for ref in re.finditer(
            r"\b(?:AWB|air waybill) *[:#]? *(\d{3}[- ]?\d{5} ?\d{3})\b", part.text, re.I
        ):
            refs.append(part.span(*ref.span(1)))
    context: Cells = {"shipment": [lot]}
    if "air_waybill" not in keys(grid.table):
        context["air_waybill"] = refs if len(refs) == 1 else []
    return context
