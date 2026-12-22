"""Passport checks cover consistency only. They do not authenticate a document."""

import re
import unicodedata
from collections.abc import Mapping
from datetime import date

from ..extract.passport.mrz import outcome, parse
from ..schemas import Check, Field
from .common import Item


def _comparable(key: str, value: str) -> str:
    value = unicodedata.normalize("NFKD", value.upper())
    if key == "sex":
        return {"FEMALE": "F", "MALE": "M", "X": "<"}.get(value, value)
    return re.sub(r"[\s.'\-<]", "", "".join(c for c in value if not unicodedata.combining(c)))


def validate_passport(
    original: Mapping[str, Field | None], reviewed: Item | None = None, *, today: date | None = None
) -> tuple[Check, ...]:
    def raw(key: str) -> str:
        f = original.get(key)
        return f.raw if f else ""

    values = original if reviewed is None else reviewed
    reading = parse(
        raw("mrz_line_1"),
        raw("mrz_line_2"),
        reread=raw("mrz_nationality_retry"),
        printed=raw("nationality"),
    )
    checks = list(reading.checks)
    for key, part in reading.parts.items():
        field = values.get(key)
        match: bool | None = None
        if (
            field
            and field.value is not None
            and field != original.get("mrz_" + key)
            and field != original.get("mrz_linked_" + key)
        ):
            if isinstance(field.value, date):
                encoded = "".join(raw("mrz_line_2").split())[part.start : part.end]
                if encoded.isdigit():
                    match = field.value.strftime("%y%m%d") == encoded
            elif part.value:
                observed = _comparable(key, str(field.value))
                expected = _comparable(key, part.value)
                match = observed == expected
                if not match and (
                    key in ("given_names", "surname")
                    or (key in ("nationality", "issuing_country") and len(observed) != 3)
                ):
                    match = None
        checks.append(outcome("compare_" + key, match))

    def when(key: str) -> date | None:
        field = values.get(key)
        return field.value if field and isinstance(field.value, date) else None

    birth, issued, expires = when("date_of_birth"), when("issue_date"), when("expiry_date")
    reference = today or date.today()
    if original.get("back_passport_number"):
        front = values.get("passport_number")
        back = values.get("back_passport_number")
        same = None
        if front and front.value and back and back.value:
            same = _comparable("passport_number", str(front.value)) == _comparable(
                "passport_number", str(back.value)
            )
        checks.append(outcome("passport_number_both_pages", same))
        previous = when("previous_issue_date")
        if previous or original.get("previous_issue_date"):
            checks.append(
                outcome(
                    "previous_issue_before_current",
                    previous <= issued if previous and issued else None,
                )
            )
    checks.extend(
        (
            outcome("birth_not_future", birth <= reference if birth else None),
            outcome("birth_before_issue", birth <= issued if birth and issued else None),
            outcome("issue_before_expiry", issued < expires if issued and expires else None),
            outcome("birth_before_expiry", birth < expires if birth and expires else None),
            outcome("passport_not_expired", expires >= reference if expires else None),
        )
    )
    return tuple(checks)
