"""Read the two TD3 lines as observed. No OCR substitutions or century guessing."""

import re
from dataclasses import dataclass
from datetime import date

from ...schemas import Check


@dataclass(frozen=True)
class Part:
    line: int
    start: int
    end: int
    value: str | None
    continuation: tuple[int, int] | None = None


@dataclass(frozen=True)
class Reading:
    parts: dict[str, Part]
    checks: tuple[Check, ...]
    warnings: tuple[str, ...]


def normalized(raw: str) -> str:
    return "".join(raw.split()).upper()


def upper_line(line: str) -> bool:
    return bool(re.fullmatch(r"P[A-Z<][A-Z<]{3}[A-Z<]{39}", line) and line[5:].strip("<"))


def lower_line(line: str) -> bool:
    return bool(
        re.fullmatch(
            r"[A-Z0-9<]{9}[0-9<][A-Z<]{3}[0-9<]{6}[0-9][MF<][0-9]{7}[A-Z0-9<]{14}[0-9<][0-9]", line
        )
        and line[:9].strip("<")
    )


def valid_date(raw: str) -> bool | None:
    if "<" in raw or not re.fullmatch("[0-9]{6}", raw):
        return None
    try:
        date(2000 + int(raw[:2]), int(raw[2:4]), int(raw[4:]))
    except ValueError:
        return False
    return True


def digit(data: str) -> str:
    """ICAO Doc 9303 Part 3, section 4.9."""
    total = 0
    for i, char in enumerate(data):
        value = 0 if char == "<" else int(char, 36)
        total += value * (7, 3, 1)[i % 3]
    return str(total % 10)


def outcome(name: str, passed: bool | None) -> Check:
    return Check(id=name, outcome="unknown" if passed is None else "pass" if passed else "fail")


def isolated_country_error(line: str) -> bool:
    return (
        len(line) == 44
        and not lower_line(line)
        and bool(re.fullmatch("[A-Z0-9<]{3}", line[10:13]))
        and lower_line(line[:10] + "<<<" + line[13:])
    )


def parse(first: str, second: str, *, reread: str = "", printed: str = "") -> Reading:
    a, b = normalized(first), normalized(second)
    parts: dict[str, Part] = {}
    notices = []
    if isolated_country_error(b) and reread:
        country = normalized(reread)
        if re.fullmatch("[A-Z]{3}", country) and country == normalized(printed):
            notices.append("mrz_nationality_recovered")
            b = b[:10] + country + b[13:]
        else:
            notices.append("mrz_nationality_retry_unconfirmed")
    upper, lower = upper_line(a), lower_line(b)
    checks = [outcome("mrz_format", upper and lower if a and b else None)]
    if not upper or not lower:
        notices.append("mrz_incomplete_or_damaged")
    if upper:
        parts["issuing_country"] = Part(1, 2, 5, a[2:5].rstrip("<") or None)
        surname, _, given = a[5:].partition("<<")
        if surname:
            parts["surname"] = Part(
                1, 5, 5 + len(surname), surname.replace("<", " ").strip() or None
            )
        if given.rstrip("<"):
            start = 7 + len(surname)
            parts["given_names"] = Part(
                1, start, start + len(given.rstrip("<")), given.rstrip("<").replace("<", " ")
            )
        if not a.endswith("<"):
            notices.append("mrz_name_may_be_truncated")

    # The nationality is outside all five check digits. Keep the bad
    # reading visible without invalidating independent, aligned operands.
    nationality_ok = lower
    if not lower:
        lower = isolated_country_error(b)
    number_ok: bool | None = None
    if lower:
        number = b[:9].rstrip("<")
        end = len(number)
        if b[9] == "<":
            # Extended identifiers carry the final characters and check digit
            # in the optional area. Never accept an incomplete prefix.
            continuation = re.fullmatch(r"([A-Z0-9]+)([0-9])<*", b[28:42])
            if continuation and len(number) == 9:
                number += continuation[1]
                end = 9
                number_ok = digit(number) == continuation[2]
            else:
                number = ""
                notices.append("mrz_extended_number_uncertain")
        else:
            number_ok = digit(b[:9]) == b[9]
        if number:
            parts["passport_number"] = Part(
                2,
                0,
                end,
                number.replace("<", " "),
                (28, 28 + len(number) - 9) if len(number) > 9 else None,
            )
        for key, start, stop in (
            ("nationality", 10, 13),
            ("sex", 20, 21),
            ("date_of_birth", 13, 19),
            ("expiry_date", 21, 27),
        ):
            if key == "nationality" and not nationality_ok:
                notices.append("mrz_nationality_uncertain")
                continue
            value = b[start:stop].rstrip("<")
            parts[key] = Part(
                2, start, stop, value if key in ("nationality", "sex") and value else None
            )

    checks.append(outcome("mrz_passport_number", number_ok))
    for key, start, stop in (("date_of_birth", 13, 19), ("expiry_date", 21, 27)):
        checks.append(outcome("mrz_" + key, digit(b[start:stop]) == b[stop] if lower else None))
        checks.append(outcome("calendar_" + key, valid_date(b[start:stop]) if lower else None))
    if lower and (b[28:42].strip("<") or b[42] != "<"):
        checks.append(
            outcome(
                "mrz_optional", digit(b[28:42]) == b[42] if b[9] != "<" or b[42] != "<" else None
            )
        )
    checks.append(
        outcome("mrz_composite", digit(b[:10] + b[13:20] + b[21:43]) == b[43] if lower else None)
    )
    return Reading(parts, tuple(checks), tuple(notices))
