"""Discover labeled invoice details without treating table cells as header fields."""

import re
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass

from ...ingest.geometry import Token, span_for
from ...schemas import Span
from ..semantics import predict
from . import header, labels, totals

Observations = dict[str, list[tuple[Span, ...]]]
_LABEL = re.compile(r"([A-Za-z][A-Za-z0-9 ./&()_#'-]{0,54}?)\s*:\s*(?!//)")
_ORGANIZATION = re.compile(
    r"^([\w&.' -]+?\b(?:school|academy|college|university|hospital|clinic|medical cent(?:er|re)|"
    r"utilities|LLC|Ltd|limited|Inc|corporation|Corp|LLP)\.?)(?=$| +[-–—|•])",
    re.I,
)
_HEADING = re.compile(rf"^{header.INVOICE_TITLE}$|^page +\d+", re.I)
_BUYER = re.compile(
    r"^(?:account */ *)?(?:bill(?:ed)? to|ship to|customer|buyer|client|recipient)\b", re.I
)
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
    if alternate := labels.HEADERS.get(labels.normalize(label)):
        return alternate
    if labels.match_money(label):
        return None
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


_GRID = {
    "invoice date": "issue_date",
    "issue date": "issue_date",
    "due date": "due_date",
    "invoice no": "invoice_id",
    "invoice number": "invoice_id",
    "invoice id": "invoice_id",
    "purchase order": "purchase_order",
    "po number": "purchase_order",
    "terms": "terms",
    "currency": "currency",
    "supplier": "supplier",
    "vendor": "supplier",
    "bill to": "customer",
    "ship to": "ship_to",
}
_ORDER_LABELS = {
    "po_date": r"PO +date",
    "delivery_date": r"delivery(?! +(?:terms|note)\b)(?: +date)?",
    "delivery_note": r"(?:delivery +)?note",
    "customer_account": r"account",
    "buyer_reference": r"buyer +reference",
    "supplier_quote": r"supplier +quote",
    "delivery_terms": r"delivery +terms",
    "payment_method": r"payment +method",
    "payment_terms": r"payment +terms",
    "prepared_by": r"prepared +by",
}


def _grid_key(part: Part) -> str | None:
    label = part.text.lower().rstrip(".:")
    if re.fullmatch(r"bill to */ *account +[\w-]+", label):
        return "customer"
    return _GRID.get(label)


def _column_pattern(key: str) -> re.Pattern[str]:
    aliases = [re.escape(name) + r"\.?" for name, role in labels.HEADERS.items() if role == key]
    label = "|".join([header.LABELS[key], *aliases])
    return re.compile(rf"(?:{label})(?:(?: +|(?<=#))(.+))?", re.I)


_COLUMN_HEADERS = {
    key: _column_pattern(key) for key in ("invoice_id", "issue_date", "due_date", "currency")
}
_NUMERIC_DATE = re.compile(r"(?:\d{4}[-/]\d\d?[-/]\d\d?|\d\d?[-/]\d\d?[-/]\d{4})")


def _column_headers(line: list[Part], found: Observations) -> None:
    """A column boundary can anchor a label even when the full line cannot."""
    if len(line) < 2:
        return
    for i, part in enumerate(line):
        text = part.text
        if ":" in text:  # Explicit label/value pairs are handled by _pairs.
            continue
        for key, pattern in _COLUMN_HEADERS.items():
            if not (match := pattern.fullmatch(text)):
                continue
            if match[1]:
                value, start = part, match.start(1)
            elif i + 1 < len(line):
                value, start = line[i + 1], 0
            else:
                break
            raw = value.text[start:]
            if key == "invoice_id":
                if not re.fullmatch(r"(?=.*\d)\w[\w./-]*", raw) or _NUMERIC_DATE.fullmatch(raw):
                    break
            elif key == "currency":
                if not re.fullmatch("[A-Z]{3}", raw):
                    break
            elif not header.parse_date(raw, None) and not re.fullmatch(r"\d\d?/\d\d?/\d{4}", raw):
                break
            found[key].append((value.span(start),))
            break


def _grid_values(line: list[Part], following: list[Part], found: Observations) -> None:
    """Read parallel columns without treating adjacent headings as values."""
    labels = [(p, _grid_key(p)) for p in line]
    if sum(bool(key) for _, key in labels) < 2:
        return
    for part, key in labels:
        if key == "terms":
            # "Net 30" under Terms is a payment condition, not a net amount.
            following_terms = [
                p for p in following if re.fullmatch(r"net +[0-9]+(?: +days)?", p.text, re.I)
            ]
            for terms in following_terms:
                if abs(part.left - terms.left) < 0.035:
                    found[key].append((terms.span(),))
        elif key and (value := _below(part, following)):
            found[key].append((value.span(),))


def _contacts(line: list[Part], following: list[list[Part]], found: Observations) -> None:
    """Keep addresses, tax registrations and emails under their own party heading."""
    parties = [(p, _grid_key(p)) for p in line]
    parties = [(p, key) for p, key in parties if key in ("supplier", "customer", "ship_to")]
    if len(parties) < 2 or not following:
        return
    for part, key in parties:
        name = _below(part, following[0])
        if name is None:
            continue
        previous = name
        address = []
        for row in following[1:5]:
            value = next((p for p in row if abs(p.left - part.left) < 0.018), None)
            if not value or value.words[0].y - previous.words[0].y > previous.words[0].height * 2.5:
                break
            previous = value
            if trn := re.fullmatch(r"TRN *:? *([0-9]{5,})", value.text, re.I):
                found[f"{key}_trn"].append((value.span(trn.start(1)),))
            elif re.fullmatch(r"[^ @]+@[^ @]+", value.text):
                found[f"{key}_email"].append((value.span(),))
            elif re.match(r"attn\.? +", value.text, re.I):
                found[f"{key}_attention"].append((value.span(value.text.index(" ") + 1),))
            elif (
                len(row) >= 2
                and not _KNOWN_LINE.match(value.text)
                and not re.search(
                    r":|\b(?:description|qty|amount|date|terms|total)\b", value.text, re.I
                )
            ):
                address.append(value.span())
            else:
                break
        if address and any(re.search(r"[,0-9]", s.raw) for s in address):
            found[f"{key}_address"].append(tuple(address))


def _title_id(line: list[Part], following: list[Part]) -> Span | None:
    for title in line:
        if not re.fullmatch(header.INVOICE_TITLE, title.text, re.I):
            continue
        for value in following:
            if value.words[0].y - title.words[0].y > 2.6 * title.words[0].height:
                continue
            right_gap = abs(title.words[-1].box[2] - value.words[-1].box[2])
            if min(abs(title.left - value.left), right_gap) > 0.035:
                continue
            match = re.fullmatch(
                r"([A-Za-z]+[-/]?\d[\w/-]*)(?: +/ +page +\d+ +of +\d+)?", value.text, re.I
            )
            if match:
                return value.span(0, match.end(1))
    return None


def _side_by_side(line: list[Part], found: Observations) -> None:
    """Handle remittance details sharing a baseline with right-hand totals."""
    for i, part in enumerate(line):
        right = line[i + 1] if i + 1 < len(line) else None
        if i and right and totals.AMOUNT.fullmatch(right.text):
            label = part.text.rstrip(":")
            for key, pattern in totals.LABELS.items():
                if re.fullmatch(pattern, label, re.I):
                    found[key].append((right.span(),))
                    if key == "tax" and (rate := re.search(r"\d+(?:\.\d+)?%", label)):
                        found["tax_rate"].append((part.span(rate.start(), rate.end()),))
                    break
        for key, pattern in _ORDER_LABELS.items():
            match = re.fullmatch(rf"(?:{pattern})(?: +(.+))?", part.text, re.I)
            if not match:
                continue
            if match[1]:
                span = part.span(match.start(1))
            elif right and not _SUMMARY.fullmatch(right.text):
                span = right.span()
            else:
                continue
            if (
                key in ("po_date", "delivery_date")
                and not re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", span.raw)
                and header.parse_date(span.raw, None) is None
            ):
                continue
            if key == "customer_account" and not any(
                re.match(r"(?:po date|delivery)\b", p.text, re.I) for p in line
            ):
                continue
            if key == "delivery_note" and not re.fullmatch(r"[\w/-]*\d[\w/-]*", span.raw):
                continue
            found[key].append((span,))
            break


_MONEY_END = re.compile(
    rf"(?: +| *: *)((?:[A-Z]{{3}} +)?{totals.NUMBER}(?: +[A-Z]{{3}})?)$", re.ASCII
)
_SUMMARY_CONTEXT = re.compile(r"^(?:sub ?total|tax|vat|grand total|total|payments?|paid)\b", re.I)


def _alternate_amount(
    line: list[Part], found: Observations, summary: bool, weak: set[Span]
) -> None:
    if len(line) > 2:
        return
    first = line[0]
    amount = line[-1]
    text = amount.text
    if not text or len(text) > 100 or not any(c.isdigit() for c in text):
        return
    if len(line) == 2:
        label = first.text.rstrip(" :")
        start = 0
    else:
        # Try the longest label first. VAT is a tax label, never a currency here.
        end = _MONEY_END.search(text)
        if not end:
            return
        start = end.start(1)
        if text[start : start + 4] in ("VAT ", "TAX "):
            start += 4
        label = text[:start].rstrip(" :")
    if not label or _SUMMARY.fullmatch(label):
        return
    match = labels.match_money(label, fuzzy=summary)
    if not match and summary and (guess := predict(label)) and guess.role == "payment":
        match = labels.Match("amount_paid", False)
    if not match:
        return
    value, code = totals.parse_amount(text[start:])
    if value is None or (not match.exact and not summary):
        return
    observation = amount.span(start)
    if not match.exact:
        weak.add(observation)
    found[match.key].append((observation,))
    if match.key == "amount_paid" and not match.exact:
        found["advance_label"].append((first.span(0, len(label)),))
    if code and (currency := re.search(r"\b[A-Z]{3}\b", text[start:])):
        found["currency"].append((amount.span(start + currency.start(), start + currency.end()),))


def discover(
    layout: list[list[Token]], consumed: set[int], weak: set[Span]
) -> tuple[Observations, list[Span]]:
    found: Observations = defaultdict(list)
    footers: list[Span] = []
    for source in ("native", "ocr"):
        # A second text layer must not get concatenated with the first one.
        lines = [
            _parts(words)
            for i, row in enumerate(layout)
            if i not in consumed and (words := [t for t in row if t.span.source == source])
        ]
        inferred: list[Span] = []
        school_header = False
        buyer_block = False
        last_summary = -1.0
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
                        inferred.append(name)
            following = lines[i + 1] if i + 1 < len(lines) else []
            after = lines[i + 2] if i + 2 < len(lines) else []
            if y < 0.35:
                _column_headers(line, found)
                _grid_values(line, following, found)
                _contacts(line, lines[i + 1 : i + 6], found)
                if number := _title_id(line, following):
                    found["invoice_id"].append((number,))
            _alternate_amount(line, found, 0 <= y - last_summary <= 0.18, weak)
            if _SUMMARY_CONTEXT.match(lead.text):
                last_summary = y
            _side_by_side(line, found)
            for key, spans in _pairs(line, following, after):
                if y < 0.30 and not buyer_block:
                    if key in _ISSUERS:
                        found["supplier"].append(spans)
                        school_header = key == "school_name"
                    if school_header and key in ("phone", "email"):
                        key = f"school_{key}"
                found[key].append(spans)
        # A logo can contain only a suffix of the full legal name below Supplier.
        for name in inferred:
            if not any(
                parts[0].raw.casefold().endswith(" " + name.raw.casefold())
                for parts in found.get("supplier", [])
            ):
                found["supplier"].append((name,))
    return found, footers
