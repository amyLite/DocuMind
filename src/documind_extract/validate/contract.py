"""Closed billing operations. A partial match never authorizes a charge."""

import re
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from ..extract.invoice.header import parse_date
from ..extract.invoice.totals import NUMBER, parse_amount
from ..schemas import Field, StorageProposal
from .common import Item
from .rates import NUM, Rate, text

_DAYS = {
    word: i
    for i, word in enumerate("zero one two three four five six seven eight nine ten".split())
}
_DATE = r"[a-z]{3,9} \d{1,2}"
_WEIGHT = re.compile(
    rf"(?:carriage|freight) use registered bill kg for all weight charges\. "
    rf"departures through ({_DATE}) cost ({NUM})/kg\. "
    rf"from ({_DATE}) onward the rate is ({NUM})/kg\. fuel is ({NUM})/kg throughout\.?"
)
_STORAGE = re.compile(
    rf"storage first (\d{{1,3}}|{'|'.join(_DAYS)}) days? free, then ({NUM})/day\. "
    rf"maximum ({NUM}) per shipment\.?"
)
_DOCUMENTATION = re.compile(
    rf"documentation (?:one|1) ({NUM}) fee per (?:awb|air waybill)"
    r"(?:\. includes ([a-z -]+))?\.?"
)
_SETTLEMENT = re.compile(
    rf"settlement deduct ((?:(?:service )?(?:credit|rebate) [\w-]{{1,32}} of {NUMBER})"
    rf"(?: and (?:service )?(?:credit|rebate) [\w-]{{1,32}} of {NUMBER})*)\."
    rf"(?: apply the full ({NUMBER}) advance received under receipt ([\w-]{{1,32}})\.)?"
    r"( tax is zero\.)?"
)


@dataclass(frozen=True)
class Rule:
    source: str
    unit: str
    rate: Rate
    minimum: Decimal = Decimal(0)
    through: date | None = None
    start: date | None = None
    includes: tuple[str, ...] = ()

    def applies(self, departure: date | None) -> bool:
        if self.start:
            return bool(departure and departure.year == self.start.year and departure >= self.start)
        if self.through:
            return bool(
                departure and departure.year == self.through.year and departure <= self.through
            )
        return True


def storage(clause: str) -> Rate | None:
    if match := _STORAGE.fullmatch(clause.lower()):
        days = int(match[1]) if match[1].isdigit() else _DAYS[match[1]]
        return Rate(Decimal(match[2]), days, ceiling=Decimal(match[3]))
    parsed = _storage_parts(clause)
    if parsed:
        return Rate(
            Decimal(parsed["daily_rate"]), int(parsed["free_days"]), ceiling=Decimal(parsed["cap"])
        )
    return None


def verify_storage(clause: str, proposal: StorageProposal) -> Rate | None:
    """Accept a proposal only when the complete source supports each binding."""
    if not all(re.fullmatch(NUM, v) for v in (proposal.daily_rate, proposal.cap)):
        return None
    days, rate, cap = map(re.escape, (proposal.free_days, proposal.daily_rate, proposal.cap))
    allowance = rf"(?:the )?(?:first )?{days} (?:complimentary|free) days?"
    price = rf"{rate}(?: per day|/day| daily)"
    limit = rf"{cap} per (?:shipment|awb)"
    ceiling = rf"(?:up to|capped at|with a ceiling of|limited to) {limit}"
    # Bind each copied number to its own phrase. Reject additional conditions.
    templates = (
        rf"{allowance}(?: followed by| then|, then| before) {price},? {ceiling}",
        rf"{price} after {allowance},? {ceiling}",
        rf"{price},? {ceiling},? after {allowance}",
        rf"(?:maximum|limit) {limit},? {price} after {allowance}",
    )
    if not any(re.fullmatch(rf"storage {body}\.?", clause, re.I) for body in templates):
        return None
    return Rate(
        Decimal(proposal.daily_rate), int(proposal.free_days), ceiling=Decimal(proposal.cap)
    )


def _storage_parts(clause: str) -> dict[str, str] | None:
    """Read independently labelled phrases in any order without inference."""
    body = clause.casefold().removeprefix("storage ").rstrip(".")
    slots: dict[str, str] = {}
    patterns = {
        "free_days": r"(?:first |initial )?(\d{1,3}) days? (?:are |is )?"
        r"(?:free|complimentary|included|at no charge)",
        "daily_rate": rf"(?:then |thereafter |additional days cost |daily rate )?"
        rf"({NUM})(?:/day| per day| daily| each additional day)",
        "cap": rf"(?:maximum|cap|limit|capped at|ceiling)(?: of)? ({NUM}) per (?:shipment|awb)",
    }
    for phrase in re.split(r"[,;] +|\. +", body):
        for key, pattern in patterns.items():
            if m := re.fullmatch(pattern, phrase):
                if key in slots:
                    return None
                slots[key] = m[1]
                break
        else:
            return None
    return slots if len(slots) == 3 else None


def rules(
    fields: Item, currency: str | None, proposed: StorageProposal | None
) -> dict[str, list[Rule]]:
    """Only invoice-wide currency declarations authorize unqualified amounts."""
    result: dict[str, list[Rule]] = {}
    if (
        not currency
        or text(fields, "charge_currency").upper() != currency
        or "rate_scope" in fields
    ):
        return result
    issued = fields.get("issue_date")
    source = "terms_carriage" if "terms_carriage" in fields else "terms_freight"
    if not {"terms_carriage", "terms_freight"} <= fields.keys() and (
        weight := _WEIGHT.fullmatch(text(fields, source).lower())
    ):
        if issued and isinstance(issued.value, date):
            end = parse_date(f"{weight[1]}, {issued.value.year}", None)
            start = parse_date(f"{weight[3]}, {issued.value.year}", None)
            if start and end and start - end == timedelta(days=1):
                result["carriage"] = [
                    Rule(source, "kg", Rate(Decimal(weight[2])), through=end),
                    Rule(source, "kg", Rate(Decimal(weight[4])), start=start),
                ]
        if "terms_fuel" not in fields:
            result["fuel"] = [Rule(source, "kg", Rate(Decimal(weight[5])))]
        if screening := re.fullmatch(
            rf"screening ({NUM})/kg with a minimum of ({NUM}) per shipment\.?",
            text(fields, "terms_screening").lower(),
        ):
            result["screening"] = [
                Rule(
                    "terms_screening",
                    "kg",
                    Rate(Decimal(screening[1])),
                    minimum=Decimal(screening[2]),
                )
            ]
    if handling := re.fullmatch(
        rf"handling ({NUM}) per accepted piece\.?", text(fields, "terms_handling").lower()
    ):
        result["handling"] = [Rule("terms_handling", "piece", Rate(Decimal(handling[1])))]
    clause = text(fields, "terms_storage")
    rate = storage(clause)
    field = fields.get("terms_storage")
    if (
        not rate
        and proposed
        and isinstance(field, Field)
        and clause == " ".join(" ".join(s.raw for s in (field, *field.additional_spans)).split())
    ):
        rate = verify_storage(clause, proposed)
    if rate:
        result["storage"] = [Rule("terms_storage", "day", rate)]
    if doc := _DOCUMENTATION.fullmatch(text(fields, "terms_documentation").lower()):
        included = tuple(doc[2].split(" and ")) if doc[2] else ()
        if set(included) <= {"electronic filing", "archive retrieval"}:
            result["documentation"] = [
                Rule("terms_documentation", "file", Rate(Decimal(doc[1])), includes=included)
            ]
    return result


def settlement(fields: Item, currency: str | None) -> dict[str, Decimal]:
    clause = _SETTLEMENT.fullmatch(text(fields, "terms_settlement").lower())
    if (
        not clause
        or not currency
        or text(fields, "charge_currency").upper() != currency
        or "rate_scope" in fields
    ):
        return {}
    result = {}
    for term in clause[1].split(" and "):
        ref, _, raw = term.split()[-3:]
        amount, _ = parse_amount(raw, currency)
        key = "adjustment_" + ref
        if amount is None or amount < 0 or key in result:
            return {}
        result[key] = -amount
    if clause[2] and text(fields, "advance_reference").lower() == clause[3]:
        paid, _ = parse_amount(clause[2], currency)
        if paid is not None and paid >= 0:
            result["amount_paid"] = paid
    if clause[4]:
        result["tax"] = Decimal(0)
    return result
