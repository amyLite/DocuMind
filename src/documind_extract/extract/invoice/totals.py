"""Capture monetary observations separately from their accounting treatment."""

import re
from decimal import Decimal

from ...ocr.page import SearchPage
from ...schemas import Span

_INCLUDED = r"(?:already +)?included(?: +in +(?:net|subtotal))?"
_TAX = r"(?:incl\.?|including) +(?:VAT|tax)|(?:tax|VAT)[ -]inclusive"
_DISCOUNT = r"after +discount|net +of +discount|discount +(?:already +)?included"
_RATE = r"\d+(?:\.\d+)?%"
_BASE = r"(?:sub ?total|net(?: +amount| +total)?)"
_QUALIFIER = rf"(?: +\(?(?:{_TAX}|{_DISCOUNT})\)?)?"
PAGE_SUBTOTAL = re.compile(r"page_([1-9][0-9]?)_subtotal")
LABELS = {
    "subtotal": rf"sub ?total{_QUALIFIER}(?:,? +pages? +[0-9]+ *[-–—] *[0-9]+)?",
    "net_amount": rf"net(?: +amount| +total)?{_QUALIFIER}",
    "tax": (
        r"(?:total +)?(?:VAT|tax)(?! +invoice\b)(?: +amount)?"
        rf"(?: +\(?(?:{_RATE}|{_INCLUDED})\)?)?"
    ),
    "discount": rf"(?:invoice +)?discount(?: +\(?(?:{_RATE}|{_INCLUDED})\)?)?",
    "fees": (
        r"fees?(?! +(?:due|paid)\b)|service +fees?|shipping(?: +fee)?|"
        r"delivery +fee|handling(?: +fee)?"
    ),
    "total": (
        r"(?:grand +)?total +fees?(?: +amount)?(?! +(?:due|paid)\b)|"
        r"gross +payable|grand +total(?! +fees?\b)|gross(?: +total)?|invoice +total|"
        r"total(?! +(?:due|paid|tax|vat|fees?|amount +due)\b)"
        r"(?: +amount| +incl\.? +(?:VAT|tax))?"
    ),
    "amount_paid": (
        r"deposit +applied|"
        r"(?:(?:amount|total|(?:total +)?fees?) +)?paid|payments?(?: +received)?"
    ),
    "balance_due": (
        r"(?:balance|amount|total|total +amount|(?:total +)?fees?(?: +amount)?) +due|"
        r"due(?! +[0-9]{1,4}[/.-][0-9]{1,2}[/.-][0-9]{1,4}\b)|remaining +balance"
    ),
}
TREATMENT = {
    "tax_included": rf"{_BASE} +\(?(?:{_TAX})\)?|(?:tax|vat) +\(?{_INCLUDED}\)?",
    "discount_included": rf"{_BASE} +\(?(?:{_DISCOUNT})\)?|discount +\(?{_INCLUDED}\)?",
}
NUMBER = r"[+-]?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]{1,3})?"
AMOUNT = re.compile(
    rf"(?:(?P<before>[A-Z]{{3}}) *)?(?P<number>{NUMBER})(?: *(?P<after>[A-Z]{{3}}))?",
    re.I | re.ASCII,
)


def amount_spans(page: SearchPage) -> dict[str, list[Span]]:
    found = {}
    # A printed separator ends the value even when several fields share one line.
    start, end = (r"(?:^|\| *)", r"(?=\||$)") if "|" in page.text else ("^", "$")
    for name, label in LABELS.items():
        pattern = (
            rf"{start}(?:{label})(?: +\([A-Z]{{3}}\))?(?: *: *| +)"
            rf"((?=(?:[A-Z]{{3}} *)?[-+−($€£0-9])[^|\n]+?) *{end}"
        )
        found[name] = list(page.find(pattern))
        if name in ("discount", "fees"):
            # A label with an empty value is evidence of an unresolved adjustment.
            # Keep its source so it cannot be mistaken for an absent charge.
            found[name].extend(page.find(rf"^((?:{label}) *:?) *$"))
    page_total = list(page.find(r"^page +[0-9]+ +sub ?total *:? *(.+?) *$"))
    if page_total:
        found[f"page_{page.number}_subtotal"] = page_total
    for name, label in TREATMENT.items():
        found[name] = list(page.find(rf"^({label})(?! *:? *(?:no|false|excluded)\b)(?: *:| +|$)"))

    found["tax_rate"] = list(
        page.find(rf"^(?:total +)?(?:VAT|tax)(?: +rate)? *:? *\(?({_RATE})\)?(?: *:| +|$)")
    )
    labels = "|".join(LABELS.values())
    prefix = rf"{start}(?:{labels})(?: *: *| +)"
    found["currency"] = [
        *page.find(rf"{start}(?:{labels}) +\(([A-Z]{{3}})\) *:? *{NUMBER} *{end}"),
        *page.find(r"\ball +prices +in +([A-Z]{3}) *$"),
        *page.find(prefix + rf"([A-Z]{{3}}) *{NUMBER} *{end}"),
        *page.find(prefix + rf"{NUMBER} *([A-Z]{{3}}) *{end}"),
    ]
    return found


def decimal_places(currency: str | None) -> int:
    if currency in {"JPY", "KRW", "VND", "CLP", "ISK"}:
        return 0
    if currency in {"BHD", "KWD", "OMR", "JOD", "TND", "IQD", "LYD"}:
        return 3
    return 2


def parse_amount(raw: str, currency: str | None = None) -> tuple[Decimal | None, str | None]:
    raw = raw.strip().replace("−", "-")
    parenthesized = raw.startswith("(") and raw.endswith(")")
    match = AMOUNT.fullmatch(raw[1:-1].strip() if parenthesized else raw)
    if not match or (match["before"] and match["after"]):
        return None, None
    number = match["number"]
    code = match["before"] or match["after"]
    code = code.upper() if code else None
    # A lone separator followed by three digits may be a decimal comma.
    if (
        len(number) > 24
        or ("," in number and "." not in number)
        or len(number.partition(".")[2]) > decimal_places(code or currency)
        or (parenthesized and number.startswith(("-", "+")))
    ):
        return None, code
    value = Decimal(number.replace(",", ""))
    return value.copy_negate() if parenthesized else value, code
