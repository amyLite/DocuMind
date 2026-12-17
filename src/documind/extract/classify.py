"""Choose a parser from document evidence before extracting any identifying fields."""

import re

from ..errors import InvalidDocumentError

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


def statement_route(text: str, hint: str) -> bool:
    detected = is_statement(text)
    if hint == "invoice" and detected:
        raise InvalidDocumentError("Statement evidence conflicts with invoice mode")
    return detected or hint == "bank_statement"
