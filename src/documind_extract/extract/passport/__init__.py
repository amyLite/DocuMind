"""One identity page, independent visible and machine-readable observations."""

import re
from collections.abc import Callable
from time import perf_counter

from ...errors import DocumentLimitError, EngineUnavailableError, MultipleDocumentsError
from ...ingest.geometry import rows
from ...ingest.render import render
from ...ocr.base import OcrEngine
from ...ocr.page import OcrPage, SearchPage
from ...ocr.preprocess import Transform, rotate
from ...schemas import Field, Span
from ..layout import Line, cell, text
from .mrz import isolated_country_error, lower_line, normalized, parse, upper_line
from .visual import DATES, LABELS, has_label, unlabelled_dates, visible


def _lines(lines: list[Line]) -> dict[int, Span]:
    found: dict[int, Span] = {}
    for line in lines:
        body = text(line)
        raw = normalized(body)
        if sum(upper_line(normalized(t.span.raw)) for t in line) > 1:
            raise MultipleDocumentsError("Submit one passport identity page")
        if not 16 <= len(raw) <= 64:
            continue
        if lower_line(raw):
            n = 2
        elif upper_line(raw):
            n = 1
        elif has_label(body):
            # OCR often merges a caption and its value into a single word.
            # Removing spaces from "Passport No A1234567" resembles a damaged
            # lower line, but it is independent visible evidence.
            continue
        elif (
            len(raw) >= 28
            and sum(c.isdigit() for c in raw) >= 5
            and re.match(r"[A-Z0-9<]{11,14}[0-9O<I]{5,7}", raw)
        ):
            n = 2
        elif len(raw) == 44 and re.fullmatch(
            r"[A-Z0-9<]{9}[0-9<].{3}[0-9<]{7}[MF<][0-9]{7}.{16}", raw
        ):
            # A passport number can start with P. Preserve a damaged country
            # code as observed rather than claiming a second name line.
            n = 2
        elif (
            raw.startswith("P")
            and ("<" in raw or "«" in raw)
            and not any(c.isdigit() for c in raw[:5])
        ):
            n = 1
        else:
            continue
        span = cell(line)
        if not span:
            continue
        if n in found:
            raise MultipleDocumentsError("Multiple passport readings. Submit one identity page.")
        found[n] = span
    return found


def _country_crop(page: OcrPage, lines: dict[int, Span], printed: dict[str, Field]) -> Span | None:
    # Fixed-width TD3 character positions, only when the complete line was
    # recognized as one OCR box and an independent printed code is available.
    if 1 not in lines or 2 not in lines or not upper_line(normalized(lines[1].raw)):
        return None
    line = lines[2]
    code = printed.get("nationality")
    if (
        line.source != "ocr"
        or not isolated_country_error(normalized(line.raw))
        or not code
        or not code.value
        or not re.fullmatch("[A-Za-z]{3}", code.raw)
    ):
        return None
    for row in page.rows:
        if len(row) == 1 and row[0].text == line.raw:
            left, top, right, bottom = row[0].box
            step = (right - left) / 44
            box = page.transform.inverse((left + 9.9 * step, top, left + 13.1 * step, bottom))
            if box[0] < box[2] and box[1] < box[3]:
                return line.model_copy(update={"bbox": box})
    return None


def _retry(
    page: OcrPage, data: bytes, engine: OcrEngine, lines: dict[int, Span]
) -> dict[int, Span]:
    # The region is specified in the original preview coordinates, even after rotation.
    boxes = [s.bbox for s in lines.values() if s.source == "ocr"]
    if boxes:
        x, y, r, b = map(list, zip(*boxes, strict=True))
        wide = max(r) - min(x) > max(b) - min(y)
        dx, dy = (0.04, 0.095) if wide else (0.095, 0.04)
        region = (
            max(0.0, min(x) - dx),
            max(0.0, min(y) - dy),
            min(1.0, max(r) + dx),
            min(1.0, max(b) + dy),
        )
    else:
        w, h = page.transform.processed
        region = page.transform.inverse((0, h * 0.70, w, h))
    if (region[2] - region[0]) * (region[3] - region[1]) > 0.5:
        return {}
    crop = render(data, 1, region, dpi=400)
    upright = rotate(crop, page.transform.angle)
    transform = Transform(crop.size, upright.size, page.transform.angle, region)
    again = OcrPage(1, engine.recognize(upright), transform)
    return _lines(list(rows(again.table_words())))


def extract_passport(
    page: SearchPage,
    data: bytes,
    engine: Callable[[int], OcrEngine],
    started: float,
    timings: dict[str, float],
) -> tuple[dict[str, Field | None], tuple[str, ...]]:
    layout = list(rows(page.table_words()))
    lines = _lines(layout)
    printed = visible(layout)
    if any(printed.get(k) and printed[k].candidates for k in ("passport_number", "date_of_birth")):
        raise MultipleDocumentsError("Conflicting identities. Submit one passport page.")
    warnings = []
    alternatives: dict[int, Span] = {}
    reread: Span | None = None
    formats = {1: upper_line, 2: lower_line}
    if isinstance(page, OcrPage) and any(
        n not in lines or not test(normalized(lines[n].raw)) for n, test in formats.items()
    ):
        before = perf_counter()
        if before - started < 2:
            try:
                if patch := _country_crop(page, lines, printed):
                    crop = rotate(render(data, 1, patch.bbox, dpi=400), page.transform.angle)
                    words = engine(1).recognize(crop, single_line=True)
                    if len(words) == 1 and words[0].text.strip():
                        reread = patch.model_copy(update={"raw": words[0].text.strip()})
                    retry = {}
                else:
                    retry = _retry(page, data, engine(1), lines)
                for n, span in retry.items():
                    original = lines.get(n)
                    if original and span.raw != original.raw:
                        alternatives[n] = span
                    if formats[n](normalized(span.raw)) and (
                        not original or not formats[n](normalized(original.raw))
                    ):
                        if original:
                            alternatives[n] = original
                        lines[n] = span
                        warnings.append("mrz_recovered_on_retry")
            except (DocumentLimitError, EngineUnavailableError):
                warnings.append("mrz_retry_unavailable")
            timings["mrz_retry"] = (perf_counter() - before) * 1000
        else:
            warnings.append("mrz_retry_budget")
    fields: dict[str, Field | None] = {k: printed.get(k) for k in LABELS}
    for n, span in lines.items():
        fields[f"mrz_line_{n}"] = Field(
            **span.model_dump(),
            value=normalized(span.raw),
            candidates=(alternatives[n],) if n in alternatives else (),
        )
    if reread:
        fields["mrz_nationality_retry"] = Field(**reread.model_dump(), value=normalized(reread.raw))
    read = parse(
        lines[1].raw if 1 in lines else "",
        lines[2].raw if 2 in lines else "",
        reread=reread.raw if reread else "",
        printed=printed["nationality"].raw if reread else "",
    )
    # Never infer a century from the MRZ. A complete printed date can supply
    # it when a damaged caption prevents ordinary visual extraction.
    if 2 in lines and any(fields[key] is None for key in ("date_of_birth", "expiry_date")):
        second = normalized(lines[2].raw)
        checks = {check.id: check.outcome for check in read.checks}
        if checks.get("mrz_composite") == "pass" and second[13:19] != second[21:27]:
            dates = unlabelled_dates(layout, printed)
            for key in ("date_of_birth", "expiry_date"):
                if key not in read.parts or fields[key] or checks.get("mrz_" + key) != "pass":
                    continue
                part = read.parts[key]
                matches = dates.get(second[part.start : part.end], [])
                if len(matches) == 1:
                    fields[key] = fields["mrz_linked_" + key] = matches[0]
                    warnings.append("passport_date_linked_by_mrz")
    for key, part in read.parts.items():
        line = lines[part.line]
        region = (
            reread
            if key == "nationality" and reread
            else _evidence(page, line, part.start, part.end)
        )
        more = (_evidence(page, line, *part.continuation),) if part.continuation else ()
        field = Field(
            **region.model_dump(),
            kind="date" if key in DATES else "text",
            value=part.value,
            additional_spans=more,
        )
        fields["mrz_" + key] = field
        if fields[key] is None:
            fields[key] = field
    if any(
        (primary := fields[k]) is None or primary.value is None
        for k in ("passport_number", "surname", "date_of_birth", "expiry_date")
    ):
        warnings.append("passport_missing_core_fields")
    return fields, tuple(dict.fromkeys((*read.warnings, *warnings)))


def _evidence(page: SearchPage, line: Span, start: int, end: int) -> Span:
    raw = normalized(line.raw)[start:end]
    region = line.model_copy(update={"raw": raw})
    if line.source == "native" and len(line.raw) == 44:
        pattern = (
            "^"
            + re.escape(line.raw[:start])
            + "("
            + re.escape(raw)
            + ")"
            + re.escape(line.raw[end:])
            + "$"
        )
        return next(page.find(pattern), region)
    return region
