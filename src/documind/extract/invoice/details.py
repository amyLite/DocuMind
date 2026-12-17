"""Discover labeled invoice details without treating table cells as header fields."""

import re
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass

from ...ingest.geometry import Token, span_for
from ...schemas import Span
from . import header, totals

Observations = dict[str, list[tuple[Span, ...]]]
_LABEL = re.compile(r"([A-Za-z][A-Za-z0-9 ./&()_#'-]{0,54}?)\s*:\s*(?!//)")
_ORGANIZATION = re.compile(
    r"^([\w&.' -]+?\b(?:school|academy|college|university|hospital|clinic|medical cent(?:er|re)|"
    r"utilities|LLC|Ltd|limited|Inc|corporation|Corp|LLP)\.?)(?=$| +[-–—|])",
    re.I,
)
_HEADING = re.compile(rf"^{header.INVOICE_TITLE}$|^page +\d+", re.I)
_BUYER = re.compile(r"^(?:bill(?:ed)? to|ship to|customer|buyer|client|recipient)\b", re.I)
_SUMMARY = re.compile("|".join(totals.LABELS.values()), re.I)
_ALIASES = {
    "bill_to": "customer",
    "billed_to": "customer",
    "customer_name": "customer",
    "grade_class": "grade",
    "class_grade": "grade",
    "class": "grade",
    "tel": "phone",
    "telephone": "phone",
    "phone_number": "phone",
    "e_mail": "email",
    "email_address": "email",
    "school": "school_name",
    "vat_rate": "tax_rate",
}
_ISSUERS = {"school_name", "hospital_name", "clinic_name", "company_name", "provider_name"}
_KNOWN_LINE = re.compile(
    rf"^(?:{'|'.join([*header.LABELS.values(), *totals.LABELS.values()])})(?: +|:|$)", re.I
)
_RESERVED = {*totals.LABELS, *totals.TREATMENT, *header.LABELS, "tax_rate"}


@dataclass(frozen=True)
class Part:
    """A group of nearby words on one line, in a single source layer."""

    words: list[Token]

    @property
    def text(self) -> str:
        return " ".join(w.span.raw for w in self.words)

    @property
    def left(self) -> float:
        return self.words[0].box[0]

    def span(self, start: int = 0, end: int | None = None) -> Span:
        # OCR sometimes returns one box for a whole phrase. Keep its actual box.
        text = self.text
        end = len(text) if end is None else end
        selected = []
        offset = 0
        for word in self.words:
            if offset < end and offset + len(word.span.raw) > start:
                selected.append(word)
            offset += len(word.span.raw) + 1
        return span_for(selected).model_copy(update={"raw": text[start:end].strip()})


def _parts(row: list[Token]) -> list[Part]:
    groups: list[Part] = []
    for word in row:
        if not groups or word.box[0] - groups[-1].words[-1].box[2] > 0.035:
            groups.append(Part([]))
        groups[-1].words.append(word)
    return groups


def has_invoice_title(layout: list[list[Token]]) -> bool:
    """A title on the right can share a baseline with a supplier on the left."""
    return any(
        re.fullmatch(header.INVOICE_TITLE, part.text, re.I)
        for row in layout
        if row[0].y < 0.30
        for part in _parts(row)
    )


def _key(label: str) -> str | None:
    if _SUMMARY.fullmatch(label):
        return None
    for key, pattern in header.LABELS.items():
        if re.fullmatch(pattern, label, re.I):
            return key
    name = re.sub("[^a-z0-9]+", "_", label.lower()).strip("_")
    name = _ALIASES.get(name, name)
    if name in _RESERVED or len(name.split("_")) > 7:
        return None
    return name


def _below(part: Part, following: list[Part]) -> Part | None:
    for other in following:
        if abs(other.left - part.left) > 0.035:
            continue
        if other.words[0].y - part.words[0].y > 2.6 * part.words[0].height:
            continue
        if ":" in other.text or _HEADING.match(other.text) or _KNOWN_LINE.match(other.text):
            continue
        return other
    return None


def _pairs(
    line: list[Part], following: list[Part], after: list[Part]
) -> Iterator[tuple[str, tuple[Span, ...]]]:
    for index, part in enumerate(line):
        for segment in re.finditer(r"[^|]+", part.text):
            raw = segment.group().strip()
            label = _LABEL.match(raw)
            if not label or not (key := _key(label[1].strip())):
                continue
            continuation = None
            if label.end() < len(raw):
                value = part
                offset = segment.start() + segment.group().index(raw)
                start, end = offset + label.end(), offset + len(raw)
            else:
                # A separate column may contain the value or a second label.
                right = line[index + 1] if index + 1 < len(line) else None
                if right and not _LABEL.match(right.text) and not _HEADING.match(right.text):
                    value = right
                    next_line = following
                else:
                    below = _below(part, following)
                    if below is None:
                        continue
                    value = below
                    next_line = after
                start, end = 0, len(value.text)
                if key.endswith("address"):
                    continuation = _below(value, next_line)
            if key == "grade":
                match = re.fullmatch(
                    r"(.+?)\s*[,;/]\s*((?:term|semester)\s+.+)", value.text[start:end], re.I
                )
                if match:
                    yield "grade", (value.span(start, start + match.end(1)),)
                    yield "term", (value.span(start + match.start(2), end),)
                    continue
            span = value.span(start, end)
            yield key, (span, continuation.span()) if continuation else (span,)


def discover(layout: list[list[Token]], consumed: set[int]) -> tuple[Observations, list[Span]]:
    found: Observations = defaultdict(list)
    footers: list[Span] = []
    for source in ("native", "ocr"):
        # A second text layer must not get concatenated with the first one.
        lines = [
            _parts(words)
            for i, row in enumerate(layout)
            if i not in consumed and (words := [t for t in row if t.span.source == source])
        ]
        school_header = False
        buyer_block = False
        for i, line in enumerate(lines):
            lead = line[0]
            y = lead.words[0].y
            if _BUYER.match(lead.text):
                buyer_block = True
            if y > 0.88 or (y < 0.20 and not buyer_block):
                org = _ORGANIZATION.match(lead.text)
                if org and not _BUYER.match(lead.text):
                    name = lead.span(0, org.end(1))
                    if y > 0.88:
                        footers.append(name)
                    else:
                        found["supplier"].append((name,))
            following = lines[i + 1] if i + 1 < len(lines) else []
            after = lines[i + 2] if i + 2 < len(lines) else []
            for key, spans in _pairs(line, following, after):
                if y < 0.30 and not buyer_block:
                    if key in _ISSUERS:
                        found["supplier"].append(spans)
                        school_header = key == "school_name"
                    if school_header and key in ("phone", "email"):
                        key = f"school_{key}"
                found[key].append(spans)
    return found, footers
