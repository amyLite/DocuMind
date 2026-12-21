"""Closed alternatives for dated rate sheets, independent of issuer and page order."""

import re
from datetime import date
from decimal import Decimal

from ..extract.invoice.totals import NUMBER, parse_amount
from .common import Item
from .rates import NUM, text

_COUNTS = {
    w: str(i) for i, w in enumerate("zero one two three four five six seven eight nine ten".split())
}


def active(fields: Item, currency: str) -> bool:
    start, issued, end = (fields.get(k) for k in ("valid_from", "issue_date", "valid_through"))
    return bool(
        start
        and issued
        and end
        and isinstance(start.value, date)
        and isinstance(issued.value, date)
        and isinstance(end.value, date)
        and start.value <= issued.value <= end.value
        and currency
        and text(fields, "charge_currency").upper() == currency
        and not fields.get("rate_scope")
    )


def rates(fields: Item) -> dict[str, str]:
    """Translate full, scoped clauses to the same operators as columnar terms."""
    result = {}

    def read(key: str) -> str:
        return text(fields, "contract_" + key).lower().removesuffix(".")

    base = re.fullmatch(
        rf"for each awb charge ({NUM})/kg for the first ({NUM}) kg and "
        rf"({NUM})/kg only on the excess",
        read("base_carriage"),
    )
    if base:
        result["freight"] = f"first {base[2]} kg at {base[1]}/kg, then {base[3]}/kg progressive"
    fuel = re.fullmatch(
        rf"zone ([a-z0-9]+) costs ({NUM})/kg and zone ([a-z0-9]+) costs "
        rf"({NUM})/kg on the full accepted bill weight",
        read("fuel"),
    )
    if fuel:
        result["fuel"] = f"zone {fuel[1]} {fuel[2]}/kg, zone {fuel[3]} {fuel[4]}/kg"
    bounds = re.fullmatch(
        rf"apply ({NUM})/kg with a minimum of ({NUM}) and a maximum of "
        rf"({NUM}) per awb",
        read("screening"),
    )
    if bounds:
        result["screening"] = f"{bounds[1]}/kg, minimum {bounds[2]}, maximum {bounds[3]}"
    handling = re.fullmatch(rf"charge ({NUM}) per accepted piece", read("handling"))
    if handling:
        result["handling"] = handling[1] + " per accepted piece"
    storage = re.fullmatch(
        rf"first ({NUM}) hours free\. each started ({NUM})-hour block "
        rf"thereafter costs ({NUM})\. limit ([a-z]+|\d+) blocks per awb",
        read("storage"),
    )
    if storage:
        cap = _COUNTS.get(storage[4], storage[4])
        result["storage"] = (
            f"{storage[1]} h free, {storage[3]} per started {storage[2]} h, maximum {cap} blocks"
        )
    return result


def advance(fields: Item) -> Decimal | None:
    clause = text(fields, "contract_advance")
    match = re.fullmatch(
        rf"receipt ([\w-]+) confirms ({NUMBER}) paid on [0-9/-]+\. "
        r"apply the full amount to ([\w-]+)\.?",
        clause,
        re.I,
    )
    if match and match[3] == text(fields, "invoice_id"):
        amount, _ = parse_amount(match[2])
        if amount is not None and amount >= 0:
            return amount
    return None


def posting(fields: Item, row: Item, currency: str) -> tuple[str, Decimal, str] | None:
    basis = text(row, "basis_as_posted")
    exchange = text(fields, "contract_exchange")
    rates = re.fullmatch(
        r"use (.+) on both fees and credits\. round each posting to (?:fils|cents)\.?",
        exchange,
        re.I,
    )
    conversion = re.fullmatch(rf"([A-Z]{{3}}) ({NUM}) [×x] \d{{1,6}}(?:\.\d{{1,8}})?", basis)
    if conversion and rates and conversion[1] != currency:
        matches = []
        for part in re.split(" and ", rates[1], flags=re.I):
            quote = re.fullmatch(r"(\d{1,6}(?:\.\d{1,8})?) ([A-Z]{3})/([A-Z]{3})", part)
            if not quote or not Decimal(quote[1]):
                return None
            if quote[2] == currency and quote[3] == conversion[1]:
                matches.append(Decimal(quote[1]))
        kind = text(row, "posting").casefold().split()
        if len(matches) == 1 and kind and kind[-1] in {"fee", "credit", "rebate"}:
            sign = 1 if kind[-1] == "fee" else -1
            value = sign * Decimal(conversion[2]) * matches[0]
            return "fx", value, f"{sign * Decimal(conversion[2])} {conversion[1]} × {matches[0]}"
    clause = text(fields, "contract_adjustments")
    rules: dict[str, tuple[str, Decimal, str]] = {}
    for instruction in clause.removesuffix(".").split(". "):
        if undo := re.fullmatch(r"([\w-]+) was reversed on ([\w-]+)", instruction, re.I):
            if undo[1] in rules or not re.fullmatch(r"[A-Za-z]+-\d+", undo[2]):
                return None
            rules[undo[1]] = ("reversal", Decimal(0), f"Already reversed on {undo[2]}")
            continue
        deduct = instruction.lower().startswith("deduct ")
        entries = re.split(r" and ", instruction[7:], flags=re.I) if deduct else [instruction]
        for entry in entries:
            pattern = rf"([\w-]+) \(({NUMBER})\)" if deduct else rf"([\w-]+) adds ({NUMBER})"
            m = re.fullmatch(pattern, entry, re.I)
            if not m or m[1] in rules:
                return None
            amount = parse_amount(m[2])[0]
            if amount is None or amount < 0:
                return None
            rules[m[1]] = (
                ("credit", -amount, f"Deduct credit {m[1]}")
                if deduct
                else ("debit", amount, f"Add debit {m[1]}")
            )
    reference = re.fullmatch(
        r"(?:(reversal|reversed|authorization|authorisation) +)?([\w-]+)", basis, re.I
    )
    if not reference or not (entry_rule := rules.get(reference[2])):
        return None
    reversal = (reference[1] or "").lower() in {"reversal", "reversed"}
    if reversal != (entry_rule[0] == "reversal"):
        return None
    return entry_rule


def singular(phrase: str) -> str:
    return re.sub(r"ies$", "y", phrase.lower()).removesuffix("s")


def bundles(fields: Item) -> dict[str, str]:
    clause = text(fields, "contract_bundles").lower()
    pairs = {}
    if not clause.endswith("bill each bundle once."):
        return {}
    for entry in clause.removesuffix("bill each bundle once.").strip().split(". "):
        m = re.fullmatch(r"([a-z ]{2,40}) includes ([a-z ]{2,40})\.?", entry)
        if not m or singular(m[2]) in pairs:
            return {}
        pairs[singular(m[2])] = singular(m[1])
    return pairs if not pairs.keys() & set(pairs.values()) else {}


def included_in(pairs: dict[str, str], description: str) -> str | None:
    """Accept an activity noun and its verb only if the parent is unambiguous."""
    key = singular(description)
    parents = {pairs[k] for k in (key, key + "ing") if k in pairs}
    return next(iter(parents)) if len(parents) == 1 else None


def hours(fields: Item, service: str, qty: Decimal | None) -> tuple[str, Decimal, str] | None:
    time = re.fullmatch(r"([a-z ]+) *, *(?:hrs?|hours?)", service)
    clause = text(fields, "contract_equipment").lower()
    rule = re.fullmatch(
        rf"([a-z ]+) use costs ({NUM})/hour for up to ([a-z]+|\d+) billable hours\."
        rf"(?: [a-z ]+ cost {NUM} per [a-z]+[.])?",
        clause,
    )
    if not rule or not time or time[1] != rule[1] or qty is None:
        return None
    maximum = _COUNTS.get(rule[3], rule[3])
    if not re.fullmatch(r"\d{1,4}", maximum):
        return None
    return (
        "hours",
        min(qty, Decimal(maximum)) * Decimal(rule[2]),
        f"{qty} hours capped at {maximum} × {rule[2]}",
    )
