"""Score normalized observations without recording document text or values in reports."""

from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from documind_extract import Field, ScanResult

from .manifest import CRITICAL, MONEY, Case


def ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def accuracy(correct: int, expected: int) -> dict[str, int | float | None]:
    return {"correct": correct, "expected": expected, "accuracy": ratio(correct, expected)}


@dataclass(frozen=True)
class Score:
    id: str
    layout: str
    split: str
    quality: str
    status: str
    fields: dict[str, bool]
    expected_rows: int
    predicted_rows: int
    correct_rows: int
    amounts: int
    signs: int
    error: str | None


def _matches(key: str, expected: str, field: Field | None) -> bool:
    if field is None or field.value is None:
        return False
    if key in MONEY:
        return field.value == Decimal(expected)
    return str(field.value) == expected


def score(
    case: Case, result: ScanResult | None, *, status: str = "failed", error: str | None = None
) -> Score:
    fields = result.fields if result else {}
    hits = {key: _matches(key, expected, fields.get(key)) for key, expected in case.fields.items()}
    rows = result.line_items if result else ()
    correct = amounts = signs = 0
    # The annotation order is the printed order. A prediction can satisfy one position only.
    for (description, expected), row in zip(case.rows, rows, strict=False):
        label, amount = row.get("description"), row.get("amount")
        value = amount.value if amount else None
        if isinstance(value, Decimal):
            amounts += int(value == expected)
            signs += int((value < 0) == (expected < 0))
            correct += int(value == expected and label is not None and label.value == description)
    return Score(
        case.id,
        case.layout,
        case.split,
        case.quality,
        result.status if result else status,
        hits,
        len(case.rows),
        len(rows),
        correct,
        amounts,
        signs,
        error,
    )


def summarize(scores: list[Score], critical_keys: tuple[str, ...] = CRITICAL) -> dict[str, Any]:
    counts = Counter(s.status for s in scores)
    accepted = counts["accepted"]
    wrong = sum(
        s.status == "accepted" and not all(s.fields[k] for k in critical_keys) for s in scores
    )
    fields = {}
    for key in sorted({k for s in scores for k in s.fields}):
        values = [s.fields[key] for s in scores if key in s.fields]
        fields[key] = accuracy(sum(values), len(values))
    critical = [s.fields[k] for s in scores for k in critical_keys]
    all_fields = [hit for s in scores for hit in s.fields.values()]
    expected = sum(s.expected_rows for s in scores)
    predicted = sum(s.predicted_rows for s in scores)
    correct = sum(s.correct_rows for s in scores)
    tables = [s for s in scores if s.expected_rows or s.predicted_rows]
    complete = sum(s.correct_rows == s.expected_rows == s.predicted_rows for s in tables)
    return {
        "documents": len(scores),
        "outcomes": {k: counts[k] for k in ("accepted", "review", "rejected", "failed")},
        "acceptance_coverage": ratio(accepted, len(scores)),
        "accepted_errors": wrong,
        "accepted_error_rate": ratio(wrong, accepted),
        "critical_fields": accuracy(sum(critical), len(critical)),
        "all_fields": accuracy(sum(all_fields), len(all_fields)),
        "by_field": fields,
        "rows": {
            "expected": expected,
            "predicted": predicted,
            "correct": correct,
            "precision": ratio(correct, predicted),
            "recall": ratio(correct, expected),
            "amount": accuracy(sum(s.amounts for s in scores), expected),
            "sign": accuracy(sum(s.signs for s in scores), expected),
            "whole_table": accuracy(complete, len(tables)),
        },
    }
