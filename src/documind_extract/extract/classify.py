"""Choose a parser from document evidence before extracting any identifying fields."""

import re
from collections.abc import Collection

from ..errors import DocumentTypeDisabledError, DocumentTypeMismatchError
from ..schemas import DOCUMENT_TYPES, DocumentKind, DocumentType, ScanMode
from .passport_labels import identity_signals

_TITLE = re.compile(
    r"^(?:(?:bank|account|current account|savings account|bank account) +statement|"
    r"statement +of +account(?:s)?|(?:credit card|loan) +statement)\b",
    re.I | re.M,
)


def is_statement(text: str) -> bool:
    if _TITLE.search(text):
        return True
    return bool(
        re.search(
            r"\b(?:(?:opening|closing|beginning|ending) +balance|account +(?:number|no)|iban)\b",
            text,
            re.I,
        )
        and any(
            all(
                re.search(pattern, line, re.I)
                for pattern in (
                    r"\bdate\b",
                    r"\b(?:debit|credit|withdrawals?|deposits?|amount)\b",
                    r"\bbalance\b",
                )
            )
            for line in text.splitlines()
        )
    )


_UNSUPPORTED_ID = re.compile(
    r"^(?:(?:entry |residence |tourist )?visa|(?:national )?(?:id|identity) card|"
    r"driv(?:ing|er'?s?) licen[cs]e|travel document)\b|^V[A-Z<][A-Z<]{3}[A-Z<]{30,}",
    re.M | re.I,
)
_PASSPORT = re.compile(
    r"\b(?:passport|passeport|reisepass|pasaporte|جواز سفر|پاسپورٹ|পাসপোর্ট)\b", re.I
)
_INVOICE = re.compile(
    r"\binvoice\b|(?:^|\n)(?:tax +)?(?:bill (?:to|no)|amount due|balance due"
    r"|sub ?total|total (?:amount|due)|vat number|supplier[ :])"
    r"|\b(?:qty|quantity|unit price)\b[^\n]{0,100}\b(?:amount|total|rate|price)\b"
    r"|(?:^|\n)(?:grand +)?total *:? *(?:[A-Z]{3} *)?[$€£(0-9]",
    re.I,
)


def enabled_types(values: Collection[str] | None) -> frozenset[DocumentKind]:
    if values is None:
        return frozenset(DOCUMENT_TYPES)
    if isinstance(values, (str, bytes)) or not isinstance(values, Collection) or not values:
        raise ValueError("Specify a non-empty collection of document types")
    if any(kind not in DOCUMENT_TYPES for kind in values):
        raise ValueError("Unknown document type in allowed_document_types")
    return frozenset(kind for kind in DOCUMENT_TYPES if kind in values)


def passport_evidence(text: str) -> bool:
    if _UNSUPPORTED_ID.search(text):
        return False
    if "<" in text or "«" in text:
        for line in text.splitlines():
            compact = "".join(line.upper().split())
            if (
                16 <= len(compact) <= 60
                and re.match(r"P[A-Z<«][A-Z<]{3}", compact)
                and ("<<" in compact or "«" in compact)
            ):
                return True
    return bool(_PASSPORT.search(text) and len(identity_signals(text)) >= 2)


def passport_supplement(text: str, number: str) -> bool:
    """Recognize a matching back page without collecting any of its fields."""
    if (
        not re.fullmatch(r"[A-Z0-9]{6,}", number)
        or _UNSUPPORTED_ID.search(text)
        or _INVOICE.search(text)
        or is_statement(text)
        or identity_signals(text)
        or passport_evidence(text)
    ):
        return False
    from .passport.mrz import lower_line, normalized, upper_line

    matched = False
    previous = False
    for row in text.splitlines():
        line = normalized(row)
        if upper_line(line) or lower_line(line) or "<<" in line or "«" in line:
            return False
        # A back page can list an earlier passport number as well.
        old_label = bool(re.search(r"\b(?:old|previous|prior)\s+passport\b", row, re.I))
        if (
            not previous
            and not old_label
            and re.search(rf"(?<![A-Z0-9]){number}(?![A-Z0-9])", row.upper())
        ):
            matched = True
        if line:
            previous = old_label
    # Independent evidence of a supplementary page. A number alone can also
    # occur on an unrelated document or an application form.
    return bool(
        matched
        and re.search(r"\baddress\b", text, re.I)
        and re.search(
            r"\b(?:mother|father|parent|guardian|spouse|(?:old|previous) passport)\b", text, re.I
        )
    )


def route(text: str, hint: ScanMode, allowed: frozenset[DocumentKind]) -> DocumentType:
    if _UNSUPPORTED_ID.search(text) and not re.search(r"^(?:tax +)?invoice\b", text, re.I | re.M):
        if hint == "auto":
            return "unknown"
        raise DocumentTypeMismatchError("Unsupported identity document")
    passport = passport_evidence(text)
    statement = is_statement(text)
    invoice = bool(_INVOICE.search(text))
    # Account statements also contain totals and references to invoices.
    if statement and not re.search(r"^(?:tax +)?invoice\b", text, re.I | re.M):
        invoice = False
    matches: list[DocumentKind] = []
    if passport:
        matches.append("passport")
    if statement:
        matches.append("bank_statement")
    if invoice:
        matches.append("invoice")
    if any(match not in allowed for match in matches):
        raise DocumentTypeDisabledError("Document type is disabled")
    if len(matches) > 1:
        if hint == "auto":
            return "unknown"
        raise DocumentTypeMismatchError("Conflicting document types. Submit one document.")
    if matches:
        if hint not in ("auto", matches[0]):
            name = {"invoice": "Invoice", "bank_statement": "Statement", "passport": "Passport"}[
                matches[0]
            ]
            raise DocumentTypeMismatchError(f"{name} evidence conflicts with {hint} mode")
        return matches[0]
    if hint == "passport" and _PASSPORT.search(text) and identity_signals(text):
        return "passport"
    return "unknown"
