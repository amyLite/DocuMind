"""Extract a single deposit account without retaining the source document."""

import re
from collections.abc import Iterable

from ...errors import InvalidDocumentError
from ...ocr.page import SearchPage
from ...schemas import Field, Page
from ..classify import is_statement
from .account import Account
from .rows import Ledger, Transaction


def extract_statement(
    pages: Iterable[SearchPage], locale: str | None
) -> tuple[tuple[Page, ...], dict[str, Field | None], tuple[Transaction, ...], tuple[str, ...]]:
    account = Account(locale)
    ledger = Ledger()
    methods = []
    titled = False
    for page in pages:
        if re.search(r"^(?:(?:tax|fee|sales|commercial) +)?invoice\b", page.text, re.I | re.M):
            raise InvalidDocumentError("Invoice evidence conflicts with bank statement mode")
        titled |= is_statement(page.text)
        methods.append(Page(number=page.number, method=page.method))
        account.read(page)
        ledger.read(page)
    if not titled and not (ledger.columns and account.observed["account_reference"]):
        raise InvalidDocumentError("Expected an English bank statement")
    fields = account.fields(len(methods))
    code = fields["currency"]
    currency = str(code.value) if code and code.value else None
    for row in ledger.entries:
        row.cells = {k: account.redact(span) for k, span in row.cells.items()}
        row.continuation = [account.redact(span) for span in row.continuation]
        row.alternatives = {k: account.redact(span) for k, span in row.alternatives.items()}
    transactions = tuple(row.normalize(currency, locale) for row in ledger.entries)
    warnings = tuple(dict.fromkeys(account.warnings + ledger.warnings))
    return tuple(methods), fields, transactions, warnings
