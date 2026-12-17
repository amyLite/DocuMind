"""Capture amounts by label, preserving the printed currency and signs."""

import re
from decimal import Decimal

from ...ingest.native import NativePage
from ...schemas import Span

LABELS = {
    "subtotal": r"sub ?total|net(?: +amount| +total)?",
    "tax": r"(?:total +)?(?:VAT|tax)(?! +invoice\b)(?: +amount)?(?: +\(?\d+(?:\.\d+)?%\)?)?",
    "total": (
        r"grand +total|gross(?: +total)?|invoice +total|"
        r"total(?! +(?:due|paid|tax|vat|amount +due)\b)(?: +amount| +incl\.? +(?:VAT|tax))?"
    ),
    "amount_paid": r"(?:(?:amount|total) +)?paid|payments?",
    "balance_due": r"(?:balance|amount|total|total +amount) +due|due|remaining +balance",
}

# Decimal point, optional thousands groups, optional minus. Never guess a decimal comma.
NUMBER = r"-?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]{1,2})?"
AMOUNT = re.compile(
    rf"(?:(?P<before>[A-Z]{{3}}) *)?(?P<number>{NUMBER})(?: *(?P<after>[A-Z]{{3}}))?", re.I
)


def amount_spans(page: NativePage) -> dict[str, list[Span]]:
    found = {}
    for name, label in LABELS.items():
        # Keep malformed amounts for review, but skip headings such as "Due date".
        pattern = rf"^(?:{label})(?: *: *| +)((?=(?:[A-Z]{{3}} *)?[-+($€£0-9]).+?) *$"
        found[name] = list(page.find(pattern))

    labels = "|".join(LABELS.values())
    prefix = rf"^(?:{labels})(?: *: *| +)"
    found["currency"] = [
        *page.find(prefix + rf"([A-Z]{{3}}) *{NUMBER} *$"),
        *page.find(prefix + rf"{NUMBER} *([A-Z]{{3}}) *$"),
    ]
    return found


def parse_amount(raw: str) -> tuple[Decimal | None, str | None]:
    match = AMOUNT.fullmatch(raw)
    if not match or (match["before"] and match["after"]):
        return None, None
    number = match["number"].replace(",", "")
    if len(number) > 24:
        return None, None
    code = match["before"] or match["after"]
    return Decimal(number), code.upper() if code else None
