"""Read labeled statement metadata. Mask account references before building results."""

import re
from collections.abc import Iterable

from ...errors import InvalidDocumentError
from ...ocr.page import SearchPage
from ...schemas import Field, Span
from ..invoice.header import parse_date
from .balances import money

DATE = (
    r"(?:\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4}|"
    r"\d{1,2} [a-z]+ \d{4}|[a-z]+ \d{1,2}, \d{4})"
)
PERIOD = r"^(?:statement +)?period *:? *(?:from +)?"
SEP = r" *(?:to|through|[-–—]) *"
END = (
    r"(?= *$| +(?:account|iban|currency|(?:statement +)?period|"
    r"(?:opening|beginning|starting|closing|ending|final) +balance)\b)"
)
ACCOUNT = (
    r"\b(?:account(?: +(?:number|no\.?|ref(?:erence)?|ending(?: +in)?))?|"
    r"a/c(?: +no\.?)?|iban) *(?:[:#] *| +)([\dX*•-][\dX*• -]{3,}|[A-Z]{2}\d[\dA-Z ]{8,}?)" + END
)
LABELS = {
    "bank": r"^bank(?: +name)? *: *(.+?)" + END,
    "account_reference": ACCOUNT,
    "currency": r"\b(?:account +)?currency *:? *([a-z]{3})\b",
    "period_start": rf"{PERIOD}({DATE}){SEP}{DATE}",
    "period_end": rf"{PERIOD}{DATE}{SEP}({DATE})",
    "opening_balance": r"\b(?:opening|beginning|starting) +balance *:? *(.+?)" + END,
    "closing_balance": r"\b(?:closing|ending|final) +balance *:? *(.+?)" + END,
}
REQUIRED = tuple(LABELS)
COUNT = r"^(?:total +transactions|number +of +transactions|transaction +count) *:? *(\d{1,6}) *$"


def masked(raw: str) -> str:
    digits = re.sub(r"[^0-9]", "", raw)
    return "****" + digits[-4:]


def _resolve(values: Iterable[Field]) -> Field | None:
    fields = list(values)
    if not fields:
        return None
    primary = fields[0]
    others = tuple(
        Span(**field.model_dump(include=set(Span.model_fields)))
        for field in fields[1:]
        if (field.value, field.currency) != (primary.value, primary.currency)
    )
    if others:
        return primary.model_copy(update={"value": None, "candidates": others})
    return primary


class Account:
    def __init__(self, locale: str | None) -> None:
        self.locale = locale
        self.observed: dict[str, list[Span]] = {k: [] for k in LABELS}
        self.references: set[str] = set()
        self.page_numbers: list[tuple[int, int, int]] = []
        self.warnings: list[str] = []

    def read(self, page: SearchPage) -> None:
        if re.search(
            r"^(?:credit card|loan|multi[- ]account) +statement\b|"
            r"^(?:account +)?type *: *(?:credit card|loan)\b",
            page.text,
            re.M | re.I,
        ):
            raise InvalidDocumentError("Only single deposit accounts are supported")
        for key, pattern in LABELS.items():
            for span in page.find(pattern):
                if key == "account_reference":
                    self.references.add(re.sub(r"[ -]", "", span.raw.upper()))
                    span = span.model_copy(update={"raw": masked(span.raw)})
                self.observed[key].append(span)
        for count in page.find(COUNT):
            self.observed.setdefault("transaction_count", []).append(count)
        if not self.observed["bank"]:
            self.observed["bank"].extend(page.find(r"^([A-Z][A-Z &'\-]{1,60} +bank) *$"))
        self.observed["currency"].extend(
            page.find(
                r"\b(?:opening|beginning|starting|closing|ending|final) +balance *:? *"
                r"(?:[-+()\d.,]+ +)?([a-z]{3})\b"
            )
        )
        self.observed["currency"].extend(
            page.find(r"\b(?:amount|balance|debit|credit) +\(([a-z]{3})\)")
        )
        for number, total in re.findall(
            r"\bpage +(\d{1,4}) *(?:of|/) *(\d{1,4})\b", page.text, re.I
        ):
            self.page_numbers.append((page.number, int(number), int(total)))

    def redact(self, span: Span) -> Span:
        # Banks sometimes repeat the account number in a transfer narrative.
        for reference in self.references:
            if 4 < len(reference) <= 40:
                pattern = r"[ -]*".join(map(re.escape, reference))
                safe = re.sub(pattern, masked(reference), span.raw, flags=re.I)
                if safe != span.raw:
                    return span.model_copy(update={"raw": safe})
        return span

    def fields(self, count: int) -> dict[str, Field | None]:
        if len(self.references) > 1 or any(len(r) > 40 for r in self.references):
            raise InvalidDocumentError("Multiple account references are unsupported")
        if any(page != printed or total != count for page, printed, total in self.page_numbers):
            self.warnings.append("missing_or_misordered_pages")
        fields: dict[str, Field | None] = {}
        code = _resolve(
            Field(**s.model_dump(), value=s.raw.upper()) for s in self.observed["currency"]
        )
        currency = str(code.value) if code and code.value else None
        for key, observations in self.observed.items():
            if key != "account_reference":
                observations = [self.redact(span) for span in observations]
            if key == "currency":
                fields[key] = code
            elif key.endswith("_balance"):
                fields[key] = _resolve(money(s, currency) for s in observations)
            elif key.startswith("period_"):
                fields[key] = _resolve(
                    Field(**s.model_dump(), kind="date", value=parse_date(s.raw, self.locale))
                    for s in observations
                )
            else:
                fields[key] = _resolve(Field(**s.model_dump(), value=s.raw) for s in observations)
        return fields
