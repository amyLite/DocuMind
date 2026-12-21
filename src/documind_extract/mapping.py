"""One local proposal per invoice. Reuse a heading only after rechecking each grid."""

import re
from collections import Counter
from collections.abc import Sequence
from itertools import permutations
from time import perf_counter

from . import interpret
from .extract.invoice.columns import RESERVED, ROLES, eligible, infer, joint, supported
from .extract.invoice.sections import keys
from .extract.invoice.totals import parse_amount
from .extract.tables import Grid
from .schemas import Check, Field, ScanResult, Table
from .validate.common import Item
from .validate.conditions import allowance_question
from .validate.rates import text
from .validate.tariff import PATTERNS

_LETTERS = "ABCDEFGH"


class Assistant:
    def __init__(self) -> None:
        self.request: tuple[str, str] | None = None
        self.choice: str | None = None
        self.status = ""
        self.elapsed = 0.0
        self.verified = ""

        self.questions: Counter[tuple[str, str]] = Counter()
        self.rejected = False

    def _ask(self, task: str, prompt: str, affected: int = 1) -> str | None:
        if len(prompt) > 800 or re.search(
            r"\b(?:ignore|instruction|prompt|respond|output|execute|assistant|system)\b",
            prompt,
            re.I,
        ):
            self.rejected = True
            return None
        if self.request is None:
            self.questions[task, prompt] += affected
            return None
        return self.choice if self.request == (task, prompt) else None

    def collect(
        self,
        fields: dict[str, Field | None],
        items: Sequence[Item],
        tables: Sequence[Table],
        checks: Sequence[Check],
    ) -> str | None:
        """Plan eligible questions without loading weights or calling the model."""
        for table in tables:
            self.recover(Grid(0, 0, table))
        if question := allowance_question(fields, items):
            self._ask("condition", *question)
        blocked = sum(c.outcome == "unknown" for c in checks)
        self.tariff(fields, max(1, blocked))
        clause = interpret.candidate(fields, items, tables)
        if clause:
            affected = sum(text(r, "description").casefold() == "storage" for r in items)
            self._ask("storage", clause, affected)
        return clause

    def select(self, storage: str | None = None, blocked: int = 1) -> str:
        """Collect before choosing. A repeated heading can block several grids."""
        if storage:
            self._ask("storage", storage, blocked)
        if not self.questions:
            return ""
        self.request = self.questions.most_common(1)[0][0]
        task, prompt = self.request
        if task != "storage":
            start = perf_counter()
            self.choice, self.status = interpret.choose(task, prompt)
            self.elapsed = (perf_counter() - start) * 1000
        return task

    def recover(self, grid: Grid) -> None:
        table = grid.table
        columns = keys(table)
        missing = ROLES.keys() - set(columns)
        if len(missing) >= 3 and table.role == "unclassified":
            # The unit identifies the rate. Ask only about the uncertain
            # monetary heading, then require the unique supported product.
            assigned = joint(table, columns, proposal=True)
            if not assigned or infer(table, columns):
                return
            heading = table.headers[assigned.index("amount")].raw
            if not eligible(heading):
                return
            prompt = (
                f"Invoice column: {heading} (money). Which meaning fits this heading?\n"
                "A: Total price for the line\nB: Number of units\nC: Price per unit\nX: Unclear"
            )
            answer = self._ask("column", prompt, len(table.rows))
            if answer == "A":
                grid.mapped = assigned
                grid.table = table.model_copy(update={"role": "charges"})
                self.verified = "column"
            return
        if (
            not 1 <= len(missing) <= 2
            or ("amount" in missing and table.role == "charges")
            or infer(table, columns)
            or len(table.rows) < 2
            or set(columns) & RESERVED
            or len(columns) > 16
            or table.role == "summary"
        ):
            return
        # Never use a model to decide which of two interchangeable numeric
        # operands is the price. Multiplication cannot establish the order.
        if missing == {"unit_price", "quantity"}:
            return
        options = []
        for i, key in enumerate(columns):
            heading = table.headers[i].raw
            if (
                key in ROLES
                or key in {"air_waybill", "unit", "sku", "line_number", "lot", "term"}
                or not eligible(heading)
            ):
                continue
            values = [entry.raw for r in table.rows if (entry := r[i])]
            numeric = sum(parse_amount(value)[0] is not None for value in values)
            if not values or (
                len(missing) == 1 and (numeric * 2 >= len(values)) == ("description" in missing)
            ):
                continue
            options.append(i)
        if not options or len(options) > len(_LETTERS):
            return
        if len(missing) == 2:
            if len(options) == 2 and len(table.rows) <= 250:
                self._pair(grid, columns, options, sorted(missing))
            return
        role = missing.pop()
        kind = {"quantity": "number", "description": "text"}.get(role, "monetary amount")
        labels = [f"{_LETTERS[j]}: {table.headers[i].raw} ({kind})" for j, i in enumerate(options)]
        prompt = (
            "Which column is the "
            + ROLES[role]
            + "?\n"
            + "\n".join(labels)
            + "\nX: None of the above"
        )
        mapped = []
        for i in options:
            proposed = columns.copy()
            proposed[i] = role
            if supported(table, proposed):
                mapped.append(i)
        if len(mapped) != 1:
            self.rejected = True
            return
        choice = self._ask("column", prompt, len(table.rows))
        if not choice or choice not in tuple(_LETTERS[: len(options)]):
            return
        if mapped != [options[_LETTERS.index(choice)]]:
            return
        columns[mapped[0]] = role
        grid.mapped = tuple(columns)
        grid.table = table.model_copy(update={"role": "charges"})
        self.verified = "column"

    def _pair(self, grid: Grid, columns: list[str], options: list[int], roles: list[str]) -> None:
        """Check both possible assignments before asking a single bounded question."""
        table = grid.table
        assignments = []
        # The order of the PDF columns must not bias the question. Only
        # include heading text and a coarse type, never the actual cells.
        options.sort(key=lambda i: table.headers[i].raw.casefold())
        labels = []
        for i, column in enumerate(options):
            values = [cell.raw for row in table.rows if (cell := row[column])]
            numeric = sum(parse_amount(v)[0] is not None for v in values)
            kind = "numeric" if numeric * 2 >= len(values) else "text"
            labels.append(f"{_LETTERS[i]}: {table.headers[column].raw} ({kind})")
        for index, order in enumerate(permutations(options)):
            assigned = columns.copy()
            for role, column in zip(roles, order, strict=True):
                assigned[column] = role
            if supported(table, assigned):
                assignments.append((_LETTERS[index], assigned))
        if len(assignments) != 1:
            self.rejected = True
            return
        prompt = (
            f"Which column is the {ROLES[roles[0]]}? "
            f"The other must be the {ROLES[roles[1]]}.\n"
            + "\n".join(labels + ["X: Neither or unclear"])
        )
        choice = self._ask("column", prompt, len(table.rows))
        answer, assigned = assignments[0]
        if choice == answer:
            grid.mapped = tuple(assigned)
            grid.table = table.model_copy(update={"role": "charges"})
            self.verified = "column"

    def tariff(self, fields: dict[str, Field | None], blocked: int = 1) -> None:
        if not text(fields, "tariff_heading") or not text(fields, "currency"):
            return
        for key, field in list(fields.items()):
            if (
                not field
                or not key.startswith("tariff_")
                or key[7:] in {*PATTERNS, "heading", "order", "unresolved"}
            ):
                continue
            body = text(fields, key)
            if not re.fullmatch(r"[A-Za-z0-9 ×,./= -]{12,250}", body):
                continue
            categories = {
                "weight": "weight in kg",
                "rounding": "rounding",
                "carriage": "transport rate",
                "additions": "fuel surcharge",
                "storage": "storage period and daily fee",
                "documents": "documentation charges",
                "credits": "credit memo",
                "settlement": "invoice settlement",
            }
            choices = "\n".join(
                f"{k}: {v}" for k, v in zip(_LETTERS, categories.values(), strict=True)
            )
            title = key[7:].replace("_", " ").capitalize()
            if not any(
                re.fullmatch(pattern, body.lower().removesuffix("."))
                for role, pattern in PATTERNS.items()
                if "tariff_" + role not in fields
            ):
                self.rejected = True
                continue
            answer = self._ask(
                "tariff", f"Clause: {title}. {body.replace('×', 'x')}\n{choices}", blocked
            )
            if answer in tuple(_LETTERS):
                role = list(categories)[_LETTERS.index(answer)]
                if "tariff_" + role not in fields and re.fullmatch(
                    PATTERNS[role], body.lower().removesuffix(".")
                ):
                    fields["tariff_" + role] = fields.pop(key)
                    self.verified = "tariff"
                    return


def can_assist(result: ScanResult) -> bool:
    """Let the local app skip a redundant scan when no question is eligible."""
    if result.document_type != "invoice" or "incomplete_ocr" in result.review_reasons:
        return False
    assistant = Assistant()
    assistant.collect(result.fields, result.line_items, result.tables, result.checks)
    return bool(assistant.questions)
