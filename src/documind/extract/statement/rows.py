"""Locate columns from each ledger header and keep transactions in physical order."""

import re
from dataclasses import dataclass

from ...ingest.geometry import Token, rows, span_for
from ...ocr.page import SearchPage
from ...schemas import Field, Span
from ..invoice.header import parse_date
from .account import DATE
from .balances import money, movement

ALIASES = {
    "posting_date": r"(?:(?:transaction|posting|posted|txn|trans|post) +)?date",
    "value_date": r"value +date",
    "description": r"(transaction +)?(description|details|particulars|narrative|narration|memo)",
    "reference": r"ref(?:erence)?(?: +(?:no\.?|number|id))?",
    "debit": r"(?:debits?|withdrawals?|money out|dr)(?: +amount)?",
    "credit": r"(?:credits?|deposits?|money in|cr)(?: +amount)?",
    "amount": r"(?:signed +|transaction +)?amount",
    "balance": r"(?:(?:running|account|available) +)?balance",
}
SKIP = re.compile(
    r"^(?:page +\d+|continued\b|(?:opening|closing|beginning|ending|starting|final) +balance|"
    r"balance +(?:brought|carried|b/f|c/f)|(?:brought|carried) +forward|"
    r"(?:sub)?totals?\b|end of statement|statement period|account (?:number|no\.|type)|"
    r"currency\b|bank(?: name)?:|(?:bank|account) statement)",
    re.I,
)
NUMERIC = {"debit", "credit", "amount", "balance"}
Transaction = dict[str, Field | None]


@dataclass(frozen=True)
class Column:
    name: str
    left: float
    right: float


def header(line: list[Token]) -> list[Column]:
    text = " ".join(t.span.raw for t in line).lower()
    if "date" not in text or not re.search(
        r"amount|debit|credit|withdraw|deposit|money|\bdr\b", text
    ):
        return []
    columns = []
    i = 0
    while i < len(line):
        for n in range(min(3, len(line) - i), 0, -1):
            group = line[i : i + n]
            if any(b.box[0] - a.box[2] > 0.035 for a, b in zip(group, group[1:], strict=False)):
                continue
            label = " ".join(t.span.raw for t in group).strip(": ")
            label = re.sub(r" *\([a-z]{3}\)$", "", label, flags=re.I)
            name = next((k for k, p in ALIASES.items() if re.fullmatch(p, label, re.I)), None)
            if name:
                columns.append(Column(name, line[i].box[0], line[i + n - 1].box[2]))
                i += n
                break
        else:
            i += 1
    names = {c.name for c in columns}
    if (
        len(names) != len(columns)
        or "posting_date" not in names
        or not names.intersection({"debit", "credit", "amount"})
    ):
        return []
    return columns


def split(line: list[Token], columns: list[Column]) -> dict[str, Span]:
    groups: dict[str, list[Token]] = {}
    # Text starts at its heading and can extend to the next column. Amounts
    # are often right-aligned and can begin left of a short column label.
    for token in line:
        x = token.box[0]
        col = columns[0]
        for left, right in zip(columns, columns[1:], strict=False):
            boundary = right.left - 0.012
            if right.name in NUMERIC:
                if left.name in NUMERIC:
                    boundary = (left.right + right.left) / 2
                elif re.search(r"\d|^[-+−(]|^(?:CR|DR|[A-Z]{3})$", token.span.raw):
                    boundary -= 0.025
                if (x + token.box[2]) / 2 < boundary:
                    break
            elif x < boundary:
                break
            col = right
        groups.setdefault(col.name, []).append(token)
    return {k: span_for(v) for k, v in groups.items()}


@dataclass
class Observation:
    cells: dict[str, Span]
    continuation: list[Span]
    alternatives: dict[str, Span]

    def normalize(self, currency: str | None, locale: str | None) -> Transaction:
        result: Transaction = {}
        for key in ("posting_date", "value_date", "description", "reference"):
            if key not in self.cells and key in ("value_date", "reference"):
                continue
            span = self.cells.get(key)
            if not span:
                result[key] = None
            elif key.endswith("_date"):
                result[key] = Field(
                    **span.model_dump(), kind="date", value=parse_date(span.raw, locale)
                )
            else:
                parts = tuple(self.continuation) if key == "description" else ()
                result[key] = Field(
                    **span.model_dump(),
                    additional_spans=parts,
                    value=" ".join(s.raw for s in (span, *parts)),
                )
        result["amount"] = movement(self.cells, currency)
        balance = self.cells.get("balance")
        result["balance"] = money(balance, currency) if balance else None
        for name, alternative in self.alternatives.items():
            key = "amount" if name in ("debit", "credit") else name
            field = result.get(key)
            if field:
                result[key] = field.model_copy(
                    update={"value": None, "candidates": (*field.candidates, alternative)}
                )
        return result


class Ledger:
    def __init__(self) -> None:
        self.columns: list[Column] = []
        self.entries: list[Observation] = []
        self.warnings: list[str] = []

    def read(self, page: SearchPage) -> None:
        layout = list(rows(page.table_words()))
        new_header = any(header(line) for line in layout)
        active = bool(self.columns) and not new_header
        last: Observation | None = None
        for line in layout:
            # Compare cells from overlapping layers without counting a purchase twice.
            native = [t for t in line if t.span.source == "native"]
            ocr = [t for t in line if t.span.source == "ocr"]
            found = header(native) or header(ocr)
            if found:
                self.columns = found
                active = True
                last = None
                continue
            if not active:
                continue
            text = " ".join(t.span.raw for t in line)
            if SKIP.match(text):
                last = None
                continue
            cells = split(native, self.columns)
            alternatives = {}
            for name, span in split(ocr, self.columns).items():
                if name not in cells:
                    cells[name] = span
                elif span.raw != cells[name].raw:
                    alternatives[name] = span
            if "description" in cells and re.match(
                r"(?:(?:balance +)?(?:carried|brought|c/f|b/f)|(?:opening|closing) +balance)\b",
                cells["description"].raw,
                re.I,
            ):
                continue
            if re.fullmatch(r"[-+−]|DR|CR", text, re.I):
                self.warnings.append("detached_sign")
                continue
            if set(cells) == {"description"} and last:
                last.continuation.append(cells["description"])
                continue
            has_amount = any(
                k in cells and re.search(r"\d", cells[k].raw) for k in ("debit", "credit", "amount")
            )
            dated = "posting_date" in cells and re.match(DATE, cells["posting_date"].raw, re.I)
            if not has_amount and not dated:
                continue
            if not has_amount or not dated:
                self.warnings.append("incomplete_transaction")
                last = None
                continue
            if any(
                s.raw in ("-", "+", "−") or re.search(r"[-+−] +\d", s.raw)
                for k, s in cells.items()
                if k in NUMERIC
            ):
                self.warnings.append("detached_sign")
            last = Observation(cells, [], alternatives)
            self.entries.append(last)
