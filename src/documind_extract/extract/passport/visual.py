"""Read labelled identity fields without a country template."""

import re
import unicodedata
from datetime import date

from ...schemas import Field, Span
from ..layout import Line, cell, text
from ..passport_labels import CAPTIONS as _PATTERN
from ..passport_labels import LABELS as LABELS

DATES = {"date_of_birth", "expiry_date", "issue_date", "previous_issue_date"}
_MONTHS = {
    token: month
    for month, variants in enumerate(
        (
            "JAN JANV JANUARY JANVIER JANUAR ENE ENERO",
            "FEB FEV FEVR FEBRUARY FEVRIER FEBRUAR FEBRERO",
            "MAR MARCH MARS MARZ MAERZ MRZ MARZO",
            "APR AVR ABR APRIL AVRIL ABRIL",
            "MAY MAI MAYO",
            "JUN JUNE JUIN JUNI JUNIO",
            "JUL JULY JUIL JUILLET JULI JULIO",
            "AUG AOU AOUT AGO AUGUST AGOSTO",
            "SEP SEPT SEPTEMBER SEPTEMBRE SEPTIEMBRE",
            "OCT OKT OCTOBER OCTOBRE OKTOBER OCTUBRE",
            "NOV NOVEMBER NOVEMBRE NOVIEMBRE",
            "DEC DEZ DIC DECEMBER DECEMBRE DEZEMBER DICIEMBRE",
        ),
        1,
    )
    for token in variants.split()
}


def has_label(text: str) -> bool:
    return _PATTERN.search(text) is not None


def printed_date(raw: str) -> date | None:
    folded = "".join(
        str(unicodedata.decimal(c)) if c.isdecimal() else c
        for c in unicodedata.normalize("NFKD", raw.upper())
        if not unicodedata.combining(c) and c not in "\u200e\u200f"
    )
    parts = re.split(r"[\s/.-]+", folded.strip())
    if len(parts) == 4 and parts[1] in _MONTHS and _MONTHS.get(parts[2]) == _MONTHS[parts[1]]:
        del parts[2]
    if len(parts) != 3:
        return None
    day, month, year = parts
    if len(day) == 4:
        day, year = year, day
    if not re.fullmatch("[0-9]{4}", year) or not re.fullmatch("[0-9]{1,2}", day):
        return None
    try:
        m = int(month) if month.isdecimal() else _MONTHS.get(month, 0)
        return date(int(year), m, int(day))
    except ValueError:
        return None


def region(line: Line, start: int, end: int) -> Span | None:
    """Use whole observed words for highlights, even for combined OCR tokens."""
    offset = 0
    words = []
    for t in line:
        stop = offset + len(t.span.raw)
        if start < stop and end > offset:
            words.append(t)
        offset = stop + 1
    raw = text(line)[start:end].strip(" :#.-")
    if not raw or len(raw) > 160 or not (span := cell(words)):
        return None
    return span.model_copy(update={"raw": raw})


def visible(lines: list[Line]) -> dict[str, Field]:
    found: dict[str, Field] = {}
    for i, line in enumerate(lines):
        body = text(line)
        # A single caption may have several translations separated by slashes.
        # Keep the left edge of translated captions when searching below them.
        matches: list[tuple[re.Match[str], int]] = []
        for hit in _PATTERN.finditer(body):
            if (
                matches
                and matches[-1][0].lastgroup == hit.lastgroup
                and (
                    not body[matches[-1][1] : hit.start()].strip(" .:/|-")
                    or body[matches[-1][1] : hit.start()].strip().startswith(("/", "·"))
                )
            ):
                matches[-1] = matches[-1][0], hit.end()
            else:
                matches.append((hit, hit.end()))
        for n, (match, end_label) in enumerate(matches):
            key = match.lastgroup
            if not key or key == "boundary":
                continue
            next_label = matches[n + 1][0] if n + 1 < len(matches) else None
            stop = next_label.start() if next_label else len(body)
            if next_label and (number := re.search(r"\s+\(\d{1,2}\)\s*$", body[end_label:stop])):
                stop = end_label + number.start()
            raw = body[end_label:stop].strip()
            # A second bilingual caption can begin with an OCR fragment
            # before its slash. Do not read that fragment as the first date.
            caption = raw.startswith(("/", "·")) or raw.endswith(("/", "·"))
            # A bilingual prefix in the next OCR box belongs to the next
            # caption. Preserve genuine inline values in the current box.
            if next_label and raw:
                current = region(line, match.start(), match.end())
                adjacent = region(line, next_label.start(), next_label.end())
                between = region(line, end_label, stop)
                if (
                    current
                    and adjacent
                    and between
                    and current.bbox != adjacent.bbox == between.bbox
                ):
                    caption = True
            if key in DATES and raw and not any(c.isdigit() for c in raw):
                caption = True
            span = None if caption else region(line, end_label, stop)
            if not span and i + 1 < len(lines):
                label = region(line, match.start(), match.end())
                right = region(line, next_label.start(), next_label.end()) if next_label else None
                below = lines[i + 1]
                if not label or below[0].y - line[0].y > min(0.10, 3.3 * line[0].height):
                    continue
                # Use upright layout positions for rotated images.
                offsets = [0]
                for word in line:
                    offsets.append(offsets[-1] + len(word.span.raw) + 1)
                positions = [(w.box[0], end) for w, end in zip(line, offsets[1:], strict=True)]
                left = next(x for x, end in positions if end > match.start()) - 0.026
                limit = (
                    next(x for x, end in positions if next_label and end > next_label.start())
                    - 0.026
                    if right
                    else 1.0
                )
                aligned = [t for t in below if left <= t.box[0] < limit]
                # A narrow date may be centred under a wide bilingual
                # caption. Pair complete date columns in reading order.
                paired_dates = (
                    len(matches) > 1
                    and len(matches) == len(below)
                    and all(m.lastgroup in DATES for m, _ in matches)
                    and all(printed_date(t.span.raw) for t in below)
                    and abs(below[n].box[0] - left) <= 0.14
                )
                if paired_dates:
                    aligned = [below[n]]
                if len(aligned) > 1 and not next_label:
                    for j in range(1, len(aligned)):
                        if aligned[j].box[0] - aligned[j - 1].box[2] > 0.075:
                            aligned = aligned[:j]
                            break
                if (
                    not aligned
                    or (not paired_dates and aligned[0].box[0] - left > 0.10)
                    or _PATTERN.search(text(aligned))
                ):
                    continue
                span = cell(aligned)
            if (
                not span
                or len(span.raw) > 160
                or "<<" in span.raw
                or not any(c.isalnum() for c in span.raw)
            ):
                continue
            value = span.raw.strip()
            if key in {
                "surname",
                "given_names",
                "full_name",
                "middle_name",
                "father_name",
                "parent_or_spouse_name",
            } and (any(c.isdigit() for c in value) or "/" in value.strip("/ ") or "[" in value):
                continue
            if key == "issuing_country" and not re.fullmatch(r"[^\W\d_]+(?:[ -][^\W\d_]+)*", value):
                continue
            if key == "nationality":
                value = value.strip("/ ")
                if not value or not any(c.isalpha() for c in value):
                    continue
            if key == "passport_number" and not re.fullmatch(
                r"[A-Za-z0-9][A-Za-z0-9 -]{2,29}", value
            ):
                continue
            if key == "sex" and value.upper() not in {"MALE", "FEMALE", "M", "F", "X", "<"}:
                continue
            field = Field(
                **span.model_dump(),
                kind="date" if key in DATES else "text",
                value=printed_date(value) if key in DATES else value,
            )
            prior = found.get(key)
            if (
                prior
                and key in DATES
                and (prior.value is None or field.value is None)
                and not prior.candidates
            ):
                if field.value:
                    found[key] = field
            elif prior and prior.raw != field.raw:
                found[key] = prior.model_copy(
                    update={"value": None, "candidates": (*prior.candidates, span)}
                )
            else:
                found.setdefault(key, field)
    return found


def unlabelled_dates(lines: list[Line], printed: dict[str, Field]) -> dict[str, list[Field]]:
    """Find isolated, complete calendar dates where OCR missed the caption."""
    candidates: dict[str, list[Field]] = {}
    used = {f.bbox for f in printed.values() if f.value is not None}
    for line in lines:
        if has_label(text(line)) or "<<" in text(line):
            continue
        for token in line:
            span = token.span
            if span.bbox in used or len(span.raw) > 30:
                continue
            value = printed_date(span.raw)
            if not value and re.fullmatch(r"[0-9]{8}", span.raw):
                raw = span.raw
                value = printed_date(f"{raw[:2]}/{raw[2:4]}/{raw[4:]}")
            if value:
                candidates.setdefault(value.strftime("%y%m%d"), []).append(
                    Field(**span.model_dump(), kind="date", value=value)
                )
    return candidates
