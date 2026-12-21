"""Recover invoice evidence from aligned labels, shipment facts and numbered tariffs."""

import re

from ..layout import Line, cell, groups, text
from ..relations import WAYBILL, name
from ..tables import Grid
from .details import Observations, Part
from .sections import MONEY_HEADER, keys
from .totals import parse_amount

_TITLE = re.compile(r"(?:[a-z][a-z&-]* +){1,4}invoice", re.I)
_PARTIES = re.compile(
    r"\b(?:bill(?:ed)? to|invoice date|issue date|payment terms|purchase order)\b", re.I
)
_NEGATIVE = re.compile(
    r"\b(?:not|sample of|request|quote|quotation|estimate|receipt|cancelled|copy of a)\b", re.I
)
_TARIFF = re.compile(
    r"(?:agreed |contract |applicable )?tariff(?: schedule)?"
    r"(?: */ *([\w-]+)(?: */ *schedule [\w-]+)?)?",
    re.I,
)
_MEASURES = {"pieces", "gross_kg", "volume_kg", "bill_kg", "days_held", "each_l_w_h_cm"}


def invoice_evidence(lines: list[Line], grids: list[Grid], found: Observations) -> bool:
    """An unfamiliar heading needs independent billing evidence."""
    charges = any(g.table.role == "charges" and "quantity" in keys(g.table) for g in grids)
    labels = set(_PARTIES.findall(" ".join(text(row).lower() for row in lines[:12])))
    total = any(re.search(r"\binvoice total\b.*\d", text(row), re.I) for row in lines)
    for i, row in enumerate(lines[:8]):
        if row[0].y > 0.28 or _NEGATIVE.search(text(row)):
            continue
        if any(_TITLE.fullmatch(text(part)) for part in groups(row)):
            if not (labels or charges or total):
                continue
            if i + 1 < len(lines):
                following = Part(lines[i + 1])
                match = re.search(
                    r"\b([A-Z]{1,10}[-/]\d[\w/-]{2,38})\s+(?:[|/1] +)?(?:sheet|page) +\d+",
                    following.text,
                    re.I,
                )
                if match:
                    found["invoice_id"].append((following.span(*match.span(1)),))
            return True
    return total and (len(labels) >= 2 or bool(labels and charges))


def table_region(lines: list[Line]) -> list[Line]:
    """Numbered clauses in the final tariff are prose, even when aligned."""
    for i, line in enumerate(lines):
        if (
            _TARIFF.fullmatch(text(line))
            and i + 1 < len(lines)
            and re.match(r"^\d+[.)]? +[a-z]", text(lines[i + 1]), re.I)
        ):
            return lines[:i]
    return lines


def collect(lines: list[Line], grids: list[Grid], found: Observations, page: int) -> set[int]:
    prefix = f"page_{page}_"
    skip: set[int] = set()
    for grid in grids:
        columns = keys(grid.table)
        for title_span in grid.table.headers:
            if code := MONEY_HEADER.fullmatch(title_span.raw):
                found["currency"].append((title_span.model_copy(update={"raw": code[1]}),))
        if grid.table.role == "reference" and {"pieces", "gross_kg"} <= set(columns):
            for row in grid.table.rows:
                for key, value in zip(columns, row, strict=True):
                    if value and key in _MEASURES:
                        found[prefix + key].append((value,))
    tariff = False
    for i, line in enumerate(lines):
        raw = text(line)
        part = Part(line)
        if title := _TARIFF.fullmatch(raw):
            tariff = True
            found["tariff_heading"].append((part.span(),))
            if title[1]:
                found["tariff_order"].append((part.span(*title.span(1)),))
            skip.add(i)
            continue
        parts = groups(line)
        if tariff and len(parts) >= 2:
            heading = re.fullmatch(r"(?:\d{1,3}[.)]? +)?([a-zA-Z][a-zA-Z -]{1,32})", text(parts[0]))
            if heading and name(heading[1]) not in {"order", "heading"}:
                body = Part([t for p in parts[1:] for t in p])
                found["tariff_" + name(heading[1])].append((body.span(),))
                skip.add(i)
                continue
        if tariff:
            found["tariff_unresolved"].append((part.span(),))
            continue
        if match := re.search(rf"\bmaster (?:AWB|air waybill) *:? *({WAYBILL})$", raw, re.I):
            found[prefix + "air_waybill"].append((part.span(*match.span(1)),))
            if route := re.search(r"\b([A-Z]{3} */ *[A-Z]{3})\b", raw[: match.start()]):
                found[prefix + "route"].append((part.span(*route.span(1)),))
        if match := re.search(r"\b[Cc]urrency *:? *([A-Z]{3})$", raw):
            found["currency"].append((part.span(*match.span(1)),))
        if len(parts) < 2:
            continue
        if "bill to" in raw.lower() and "issue date" in raw.lower() and i + 1 < len(lines):
            values = groups(lines[i + 1])
            if len(parts) == len(values):
                for column, below in zip(parts, values, strict=True):
                    key = name(text(column))
                    if key in {"account_bill_to", "bill_to"}:
                        key = "customer"
                    if re.fullmatch(r"net_\d+_due", key):
                        key = "due_date"
                    if key in {"purchase_order", "customer", "issue_date", "due_date"} and (
                        span := cell(below)
                    ):
                        found[key].append((span,))
        amount = cell(parts[-1])
        if not amount or parse_amount(amount.raw)[0] is None:
            continue
        label = text(parts[-2]).rstrip(":")
        if label.casefold() in {"freight carried", "services carried", "adjustments carried"}:
            found[name(label)].append((amount,))
        elif re.fullmatch(r"(?:shipment|consignment) sub ?total(?: */ *[a-z0-9-]+)?", label, re.I):
            found[prefix + "subtotal"].append((amount,))
        elif re.fullmatch(r"deposit (?:received|paid)", label, re.I):
            found["amount_paid"].append((amount,))
            found["advance_label"].append((Part(parts[-2]).span(),))
        elif re.fullmatch(r"(?:contract(?:ual)? )?rebate(?: *\(fixed\))?", label, re.I):
            found["discount"].append((amount,))
        elif len(parts) > 2 and (key := name(label)) in {
            "invoice_total",
            "subtotal",
            "tax",
            "balance_due",
        }:
            found["total" if key == "invoice_total" else key].append((amount,))
    return skip


def ledger_metadata(lines: list[Line], grids: list[Grid], found: Observations) -> None:
    """Pair a labelled balance with the amount directly below, within its column."""
    if not any(g.table.role == "summary" and "ledger" in keys(g.table) for g in grids):
        return
    for i, row in enumerate(lines[:10]):
        part = Part(row)
        if i < 2 and (code := re.search(r"\b([A-Z]{2,10}-\d{3,16})\b.*\d+ */ *\d+$", part.text)):
            found["invoice_id"].append((part.span(*code.span(1)),))
        for label, key in (("issued", "issue_date"), ("due", "due_date")):
            date = re.search(
                rf"\b{label} +(\d{{1,2}}/\d{{1,2}}/\d{{4}}|\d{{4}}-\d{{2}}-\d{{2}})$",
                part.text,
                re.I,
            )
            if date:
                found[key].append((part.span(*date.span(1)),))
        if i + 1 >= len(lines) or lines[i + 1][0].y - row[0].y > 0.08:
            continue
        for group in groups(row):
            left = Part(group)
            match = re.search(r"\bbalance due in ([A-Z]{3})$", left.text, re.I)
            if not match:
                continue
            found["currency"].append((left.span(*match.span(1)),))
            for column in groups(lines[i + 1]):
                if (
                    abs(column[0].box[0] - left.left) < 0.035
                    and parse_amount(text(column))[0] is not None
                ):
                    found["balance_due"].append((Part(column).span(),))


def numbered_terms(lines: list[Line], found: Observations) -> set[int]:
    """Read short numbered, heading-above-body rate clauses with a stated validity window."""
    date = r"(?:\d{1,2}/\d{1,2}/\d{4}|\d{4}-\d{2}-\d{2})"
    scope = re.compile(
        rf"\beffective ({date}) through ({date}) */ *all rates in ([A-Z]{{3}})$", re.I
    )
    skip = set()
    for i, line in enumerate(lines[:6]):
        part = Part(line)
        valid = scope.search(part.text)
        if not valid or not any(re.match(r"contract\b", text(prev), re.I) for prev in lines[:i]):
            continue
        # The general rate-card parser flags any currency heading as a
        # restriction. Only this exact, fully parsed scope is accounted for.
        if valid.start() == 0 and "rate_scope" in found:
            found["rate_scope"] = [v for v in found["rate_scope"] if v != (part.span(),)]
            if not found["rate_scope"]:
                del found["rate_scope"]
        for n, key in enumerate(("valid_from", "valid_through", "charge_currency"), 1):
            found[key].append((part.span(*valid.span(n)),))
        found["currency"].append((part.span(*valid.span(3)),))
        skip.add(i)
        for j in range(i + 1, len(lines) - 1):
            label = re.fullmatch(r"[A-Z]?\d{1,3}[.)]? +([A-Za-z][A-Za-z -]{1,36})", text(lines[j]))
            if not label:
                continue
            clause = name(label[1])
            body = lines[j + 1]
            if j + 2 < len(lines) and not re.match(r"[A-Z]?\d{1,3}[.)]? +", text(lines[j + 2])):
                # A continuation may qualify the line. Do not silently drop it.
                after = lines[j + 2]
                if after[0].y < 0.9 or re.search(
                    r"\b(?:unless|except|subject|if|only|provided|excluding|prior|partial|waived)\b",
                    text(after),
                    re.I,
                ):
                    continue
            found["contract_" + clause].append((Part(body).span(),))
            skip.update((j, j + 1))
    return skip
