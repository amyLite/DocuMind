"""Header observations from English, same-line label/value pairs."""

import re
from datetime import date, datetime

from ...ocr.page import SearchPage
from ...schemas import Span

INVOICE_TITLE = r"(?:(?:tax|fee|sales|commercial|air +cargo) +)?invoice"
LABELS = {
    "invoice_id": r"invoice +(?:number|no\.?|id)|invoice *#",
    "supplier": (
        r"(?:supplier|vendor)(?! +(?:quote|ref(?:erence)?|address|trn|tax|id|no\.?)\b)"
        r"(?: +name)?|from|seller"
    ),
    "issue_date": r"invoice +date|issue +date|date +issued|^date",
    "due_date": r"(?:payment +)?due +date|pay +by",
    "currency": r"(?:invoice +)?currency",
}


def header_spans(page: SearchPage) -> dict[str, list[Span]]:
    found = {}
    for key, label in LABELS.items():
        value = r"[A-Z]{3}" if key == "currency" else r".+?"
        # A second column can follow unrelated text on the same baseline.
        # Require an explicit colon there and keep generic date/supplier labels anchored.
        prefix = rf"^(?:{label})(?: *: *| +|(?<=#))"
        if key != "supplier":
            prefix = rf"(?:{prefix}|(?<= )(?:{label}) *: *)"
        pattern = rf"{prefix}({value}) *$"
        found[key] = [
            span
            for span in page.find(pattern)
            if not re.fullmatch(INVOICE_TITLE, span.raw, re.I)
            and not re.match(
                r"^(?:bill to|ship to|invoice date|due date|purchase order|currency)\b",
                span.raw,
                re.I,
            )
        ]
    return found


def parse_date(raw: str, locale: str | None) -> date | None:
    for fmt in ("%Y-%m-%d", "%d %b %Y", "%d %B %Y", "%B %d, %Y", "%b %d, %Y"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    match = re.fullmatch(r"(\d{1,2})/([0-9]{1,2})/(\d{4})", raw)
    if match is None:
        return None
    first, second, year = map(int, match.groups())
    if locale == "en-US" or (locale is None and second > 12):
        month, day = first, second
    elif locale == "en-GB" or first > 12 or first == second:
        day, month = first, second
    else:
        return None
    try:
        return date(year, month, day)
    except ValueError:
        return None
