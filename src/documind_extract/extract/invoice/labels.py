"""Bounded phrase matching. Never normalize a digit, a field value or a source span."""

import re
import unicodedata
from dataclasses import dataclass

# All entries are whole phrases. A supplier-specific alias never overrides a printed role.
ALIASES = {
    "total": (
        "invoice gross total",
        "gross invoice total",
        "total invoice value",
        "gross invoice amount",
        "total incl vat",
        "total including vat",
        "total including tax",
        "total after tax",
        "total with vat",
        "total with tax",
        "total invoice amount",
        "invoice grand total",
        "grand total",
        "invoice total",
    ),
    "amount_paid": ("payment received", "amount received", "total paid", "payments applied"),
    "balance_due": (
        "outstanding balance",
        "remaining balance",
        "balance outstanding",
        "amount outstanding",
    ),
    "subtotal": (
        "total before tax",
        "total excluding tax",
        "total excluding vat",
        "total excl vat",
    ),
}
HEADERS = {
    "invoice ref": "invoice_id",
    "invoice reference": "invoice_id",
    "inv number": "invoice_id",
    "inv no": "invoice_id",
    "issued on": "issue_date",
    "date of issue": "issue_date",
    "supplier name": "supplier",
    "vendor name": "supplier",
    "learner name": "student_name",
    "grade level": "grade",
}
_EXACT = {label: key for key, labels in ALIASES.items() for label in labels}
# Do not fuzz the distinction between including and excluding tax.
_DENY = {
    "due",
    "prior",
    "previous",
    "advance",
    "estimate",
    "deposit",
    "credit",
    "net",
    "payable",
    "refund",
}
_INDEX: dict[tuple[int, int], list[tuple[str, tuple[str, ...]]]] = {}
for _label, _key in _EXACT.items():
    _parts = tuple(_label.split())
    for _length in range(len(_label) - 1, len(_label) + 2):
        _INDEX.setdefault((len(_parts), _length), []).append((_key, _parts))


def normalize(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", unicodedata.normalize("NFKC", text).casefold()))


@dataclass(frozen=True)
class Match:
    key: str
    exact: bool


def _near(a: str, b: str) -> bool:
    if a == b:
        return True
    if min(len(a), len(b)) < 4 or abs(len(a) - len(b)) > 1:
        return False
    if len(a) > len(b):
        a, b = b, a
    for i, ch in enumerate(a):
        if ch != b[i]:
            return a[i + int(len(a) == len(b)) :] == b[i + 1 :]
    return True


def match_money(text: str, *, fuzzy: bool = True) -> Match | None:
    if not 5 <= len(text) <= 55 or any(ch.isdigit() for ch in text):
        return None
    label = normalize(text)
    if exact := _EXACT.get(label):
        return Match(exact, True)
    tokens = label.split()
    if not fuzzy or len(label) < 10 or _DENY.intersection(tokens):
        return None
    candidates = _INDEX.get((len(tokens), len(label)), [])
    matches = set()
    for key, words in candidates[:16]:
        if key != "total":
            continue
        # Two substitutions are allowed only for identical OCR I/l confusions.
        if label.replace("i", "l") == " ".join(words).replace("i", "l"):
            matches.add(key)
            continue
        changed = [(a, b) for a, b in zip(tokens, words, strict=True) if a != b]
        if len(changed) == 1 and _near(*changed[0]):
            matches.add(key)
    return Match(matches.pop(), False) if len(matches) == 1 else None
