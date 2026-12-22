"""Read a matched passport reverse using the existing page layout, without another OCR pass."""

import re

from ...errors import MultipleDocumentsError
from ...ingest.geometry import rows
from ...ocr.page import SearchPage
from ...schemas import Field, Span
from ..layout import Line, text
from .visual import printed_date, region

BACK_FIELDS = (
    "back_passport_number",
    "father_or_guardian_name",
    "mother_name",
    "spouse_name",
    "address",
    "postal_code",
    "file_number",
    "previous_passport_number",
    "previous_issue_date",
    "previous_place_of_issue",
)
_LABELS = {
    "previous_passport_number": (
        r"(?:old|previous|prior)\s+passport(?:\s*(?:number|no\.?|#))?"
        r"(?:\s*[,/-]?\s*date\s+(?:and|&)\s+place\s+of\s+[il]ssue)?"
    ),
    "back_passport_number": r"(?:current\s+)?passport\s*(?:number|no\.?|#)",
    "father_or_guardian_name": (
        r"(?:name of )?(?:father(?:\s*(?:/|or)\s*(?:legal )?guardian)?|(?:legal )?guardian|parent)"
        r"(?:'s)?(?: name)?"
    ),
    "mother_name": r"(?:name of )?mother(?:'s)?(?: name)?",
    "spouse_name": r"(?:name of )?(?:spouse|husband|wife)(?:'s)?(?: name)?",
    "address": r"(?:(?:permanent|residential|present) )?address",
    "file_number": r"file\s*(?:number|no\.?|#)",
    "previous_issue_date": r"(?:previous )?date of [il]ssue",
    "previous_place_of_issue": r"(?:previous )?place of [il]ssue",
}
_LABEL = re.compile(
    r"(?<!\w)(?:" + "|".join(f"(?P<{k}>{v})" for k, v in _LABELS.items()) + r")(?!\w)", re.I
)
_POSTAL = re.compile(
    r"\b(?:pin(?:\s*code)?|postal code|zip(?: code)?)\s*[:.-]?\s*(\d{4,10})\b", re.I
)
_HISTORY = re.compile(
    r"([A-Z0-9]{5,20})(?:[ ,]+(\d{1,4}[/.-]\d{1,2}[/.-]\d{2,4}|\d{1,2} [A-Z]{3} \d{4})"
    r"(?:[ ,]+(.+))?)?",
    re.I,
)


def extract_supplement(page: SearchPage, number: str) -> dict[str, Field | None]:
    fields: dict[str, Field | None] = dict.fromkeys(BACK_FIELDS)
    address: list[Span] = []

    def put(key: str, span: Span) -> None:
        value = span.raw.strip(" /:.")
        if not value:
            return
        if key == "back_passport_number" and value.upper() != number:
            raise MultipleDocumentsError("Conflicting passport numbers")
        prior = fields[key]
        if prior:
            if prior.raw != span.raw:
                fields[key] = prior.model_copy(
                    update={"value": None, "candidates": (*prior.candidates, span)}
                )
            return
        is_date = key == "previous_issue_date"
        fields[key] = Field(
            **span.model_dump(),
            kind="date" if is_date else "text",
            value=printed_date(value) if is_date else value,
        )

    def consume(key: str, line: Line, start: int, end: int) -> None:
        span = region(line, start, end)
        if not span:
            return
        if key == "address":
            address.append(span)
            if postal := _POSTAL.search(text(line), start, end):
                if code := region(line, *postal.span(1)):
                    put("postal_code", code)
        elif key == "previous_passport_number":
            history = _HISTORY.fullmatch(span.raw)
            if history:
                offset = text(line).index(span.raw, start)
                for group, name in enumerate(
                    ("previous_passport_number", "previous_issue_date", "previous_place_of_issue"),
                    1,
                ):
                    if history[group] and (
                        part := region(
                            line, offset + history.start(group), offset + history.end(group)
                        )
                    ):
                        put(name, part)
        elif key.endswith("_name"):
            if any(c.isalpha() for c in span.raw) and not any(c.isdigit() for c in span.raw):
                put(key, span)
        elif key != "file_number" or re.fullmatch(r"[A-Z0-9][A-Z0-9 /-]{2,39}", span.raw, re.I):
            put(key, span)

    pending = ""
    last: Line = []
    for line in rows(page.table_words()):
        body = text(line)
        labels = list(_LABEL.finditer(body))
        # The current number may be printed beside the first family caption.
        # Only trust a standalone token or an explicitly labelled number.
        if not pending and (
            not labels or all((m.lastgroup or "").endswith("_name") for m in labels)
        ):
            for token in line:
                if token.span.raw.upper() == number and (labels or len(line) == 1):
                    put("back_passport_number", token.span)
                    line = [word for word in line if word is not token]
                    body = text(line)
                    labels = list(_LABEL.finditer(body))
                    break
        if not line:
            continue
        if labels:
            pending = ""
            for n, match in enumerate(labels):
                key = match.lastgroup
                if not key:
                    continue
                end = labels[n + 1].start() if n + 1 < len(labels) else len(body)
                tail = body[match.end() : end].strip(" :#.-")
                if tail and not tail.startswith("/"):
                    consume(key, line, match.end(), end)
                if n == len(labels) - 1 and (key == "address" or not tail or tail.startswith("/")):
                    pending = key
        elif pending:
            if (
                line[0].y - last[0].y <= min(0.12, 3.5 * last[0].height)
                and abs(line[0].box[0] - last[0].box[0]) < 0.15
            ):
                consume(pending, line, 0, len(body))
                if pending != "address" or len(address) >= 6:
                    pending = ""
            else:
                pending = ""
        last = line
    if not fields["back_passport_number"]:
        raise MultipleDocumentsError("Cannot match the supplementary page")
    if address:
        fields["address"] = Field(
            **address[0].model_dump(),
            value="\n".join(s.raw for s in address),
            additional_spans=tuple(address[1:]),
        )
    return fields
