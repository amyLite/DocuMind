"""Local SDK entry point. Load an OCR runtime only when selectable text is insufficient."""

import logging
from collections.abc import Callable, Iterator
from dataclasses import replace
from importlib.metadata import version
from itertools import chain
from os import PathLike
from pathlib import Path
from time import perf_counter
from typing import Literal

from .errors import DocumentLimitError, EngineUnavailableError, InvalidDocumentError
from .extract.classify import statement_route
from .extract.invoice import PageLayouts, extract_invoice
from .extract.relations import link_tables
from .extract.statement import extract_statement
from .ingest.native import NativePage, native_pages, read_document
from .ingest.render import render
from .ocr import load_engine
from .ocr.base import OcrEngine
from .ocr.page import OcrPage, SearchPage
from .ocr.preprocess import prepare
from .ocr.retry import retry_amount
from .schemas import BoundingBox, Field, ScanResult, Table
from .validate.coverage import coverage
from .validate.invoice import validate_invoice
from .validate.statement import validate_statement

_PDFPLUMBER_VERSION = version("pdfplumber")
_MAX_RETRIES = 2
_RETRY_DEADLINE_SECONDS = 55
_OCR_THRESHOLD = 0.85


class DocumentScanner:
    """Scan local invoices and bank statements. OCR is opt-in and model initialization is lazy."""

    def __init__(
        self,
        *,
        offline: bool = True,
        ai: Literal["off", "auto"] = "off",
        max_pages: int = 10,
        max_bytes: int = 15_000_000,
        ocr: str | OcrEngine | None = None,
        model_dir: str | Path | None = None,
    ) -> None:
        if offline is not True:
            raise ValueError("Only offline processing is supported")
        if type(max_pages) is not int or not 1 <= max_pages <= 10:
            raise ValueError("max_pages must be between 1 and 10")
        if type(max_bytes) is not int or max_bytes <= 0:
            raise ValueError("max_bytes must be positive")
        if ai not in ("off", "auto"):
            raise ValueError("ai must be off or auto")
        self._ai = ai
        self.max_pages = max_pages
        self.max_bytes = max_bytes
        self._ocr = ocr
        self._model_dir = Path(model_dir) if model_dir else None

    def _engine(self, number: int) -> OcrEngine:
        if self._ocr is None:
            raise EngineUnavailableError(
                f"Page {number} needs OCR. Configure DocumentScanner(ocr='tesseract') "
                "or another installed offline engine."
            )
        if isinstance(self._ocr, str):
            self._ocr = load_engine(self._ocr, self._model_dir)
        return self._ocr

    def scan(
        self,
        source: str | PathLike[str] | bytes,
        *,
        document_type: Literal["auto", "invoice", "bank_statement"] = "auto",
        locale: str | None = None,
        rotation: int | None = None,
        _preview: Callable[[ScanResult], None] | None = None,
    ) -> ScanResult:
        """Rotation overrides automatic orientation in clockwise degrees on OCR pages."""
        if document_type not in ("auto", "invoice", "bank_statement"):
            raise InvalidDocumentError("Unsupported document type")
        if locale not in (None, "en-US", "en-GB"):
            raise ValueError("Supported date locales are en-US and en-GB")
        if rotation not in (None, 0, 90, 180, 270):
            raise ValueError("Rotation must be 0, 90, 180 or 270 degrees")
        started = perf_counter()
        data = read_document(source, self.max_bytes)
        is_pdf = data.startswith(b"%PDF-")
        loaded = perf_counter()
        times = {"read": (loaded - started) * 1000, "native": 0.0}
        engines = {"pdfplumber": _PDFPLUMBER_VERSION} if is_pdf else {}
        evidence: dict[int, tuple[float, dict[BoundingBox, float]]] = {}

        unreadable: set[int] = set()
        statement = document_type == "bank_statement"

        def recognize(number: int, native: NativePage | None = None) -> OcrPage:
            before = perf_counter()
            engine = self._engine(number)
            engines[engine.name] = engine.version
            initialized = perf_counter()
            region = native.body_region if native else None
            image = render(data, number, region)
            rendered = perf_counter()
            corrected, transform = prepare(image, engine, rotation)
            if region:
                transform = replace(transform, region=region)
            ready = perf_counter()
            try:
                words = engine.recognize(corrected)
            except EngineUnavailableError:
                # Preserve the other invoice pages if a later OCR pass fails.
                if number == 1 or statement:
                    raise
                words = []
            if not any(word.text.strip() for word in words):
                unreadable.add(number)
            page = OcrPage(number, words, transform, native)
            evidence[number] = (transform.angle, page.scores)
            for stage, elapsed in (
                ("engine_setup", initialized - before),
                ("render", rendered - initialized),
                ("preprocess", ready - rendered),
                ("ocr", perf_counter() - ready),
            ):
                times[stage] = times.get(stage, 0.0) + elapsed * 1000
            return page

        def routed_pages() -> Iterator[SearchPage]:
            if not is_pdf:
                yield recognize(1)
                return
            before = perf_counter()
            for page in native_pages(data, self.max_pages):
                times["native"] += (perf_counter() - before) * 1000
                if not page.text.strip() or (page.suspect and self._ocr is not None):
                    yield recognize(page.number)
                elif page.body_region and self._ocr is not None:
                    yield recognize(page.number, page)
                else:
                    yield page
                before = perf_counter()
            times["native"] += (perf_counter() - before) * 1000

        extracting = perf_counter()
        stream = routed_pages()
        first = next(stream)
        statement = statement_route(first.text, document_type)
        documents = chain([first], stream)
        warnings: tuple[str, ...] = ()
        items: tuple[dict[str, Field | None], ...] = ()
        transactions: tuple[dict[str, Field | None], ...] = ()
        tables: tuple[Table, ...] = ()
        assistant = None
        if not statement and self._ai == "auto":
            from .mapping import Assistant

            assistant = Assistant()
        if statement:
            pages, fields, transactions, warnings = extract_statement(documents, locale)
        else:
            # Keep the word maps only in opt-in mode. A verified column remap can
            # re-project rows without reading the PDF or invoking OCR a second time.
            layouts: PageLayouts | None = {} if assistant else None
            saved = list(documents) if assistant else []
            pages, fields, items, warnings, tables = extract_invoice(
                saved if assistant else documents, locale, times, layouts=layouts
            )
        extracted = perf_counter()
        times["extract"] = max(
            0.0,
            (extracted - extracting) * 1000
            - sum(value for key, value in times.items() if key != "read"),
        )
        proposal = None
        linked_tables: tuple[Table, ...] | None = None
        links = link_tables(())

        def snapshot() -> ScanResult:
            nonlocal linked_tables, links
            linking = perf_counter()
            if tables is not linked_tables:
                links = link_tables(tables)
                linked_tables = tables
            times["link"] = (perf_counter() - linking) * 1000
            result = ScanResult(
                document_type="bank_statement" if statement else "invoice",
                transactions=transactions,
                warnings=warnings,
                pages=pages,
                tables=tables,
                storage_proposal=proposal,
                coverage=None if statement else coverage(items, tables, checks, warnings, fields),
                links=links,
                fields=fields,
                line_items=items,
                checks=checks,
                review_reasons=reasons,
                engine_versions=engines,
                timings_ms=times,
            )
            result.timings_ms["total"] = (perf_counter() - started) * 1000
            return result

        if statement:
            checks, reasons = validate_statement(fields, transactions, warnings)
        else:
            for page_info in pages:
                if page_info.number in unreadable or (
                    page_info.method == "ocr" and not evidence[page_info.number][1]
                ):
                    warnings += (f"page_{page_info.number}_no_readable_text",)
            checks, reasons = validate_invoice(fields, items, tables, proposal, warnings)
            if assistant and not unreadable:
                from .interpret import propose

                clause = assistant.collect(fields, items, tables, checks)
                if _preview and assistant.questions:
                    _preview(snapshot())
                route = assistant.select()
                status = assistant.status
                if route == "column":
                    remapped = extract_invoice(saved, locale, {}, assistant.recover, layouts)
                    if assistant.verified:
                        pages, fields, items, warnings, tables = remapped
                elif route == "condition" and assistant.choice == "A":
                    assistant.verified = "condition"
                elif route == "tariff":
                    assistant.tariff(fields)
                elif route == "storage" and clause:
                    before_ai = perf_counter()
                    proposal, status = propose(clause)
                    assistant.elapsed = (perf_counter() - before_ai) * 1000
                if route:
                    times["local_ai"] = assistant.elapsed
                    if status in ("local_ai_verified", "local_ai_unverified"):
                        engines["llama_cpp"] = "Qwen2.5-1.5B-Instruct-Q4_K_M"
                    if assistant.verified:
                        status = "local_ai_mapped_" + assistant.verified
                    if not proposal:
                        warnings += (status,)
                    logging.getLogger(__name__).info(
                        "local_ai route=%s outcome=%s elapsed_ms=%.1f",
                        route,
                        status,
                        assistant.elapsed,
                    )
                    if assistant.verified or proposal:
                        checks, reasons = validate_invoice(
                            fields, items, tables, proposal, warnings
                        )
                elif assistant.rejected:
                    warnings += ("local_ai_unverified",)
        times["validate"] = max(0.0, (perf_counter() - extracted) * 1000 - times.get("local_ai", 0))
        if evidence and not statement:
            retries = 0
            seen: set[tuple[int, BoundingBox]] = set()
            targets = [
                (key, fields, key)
                for key in ("total", "subtotal", "tax", "balance_due", "amount_paid")
            ]
            targets.extend((f"item_{i}_amount", row, "amount") for i, row in enumerate(items, 1))
            for key, container, name in targets:
                field = container.get(name)
                if not field or field.source != "ocr" or field.candidates:
                    continue
                angle, scores = evidence[field.page]
                if field.value is not None and scores.get(field.bbox, 1.0) >= _OCR_THRESHOLD:
                    continue
                if (field.page, field.bbox) in seen:
                    continue
                seen.add((field.page, field.bbox))
                if retries >= _MAX_RETRIES or perf_counter() - started >= _RETRY_DEADLINE_SECONDS:
                    warnings += (f"ocr_{key}_retry_budget",)
                    continue
                retries += 1
                before = perf_counter()
                try:
                    container[name], check = retry_amount(
                        data, field, self._engine(field.page), angle, key
                    )
                except DocumentLimitError:
                    warnings += (f"ocr_{key}_retry_size",)
                    continue
                except EngineUnavailableError:
                    warnings += (f"ocr_{key}_retry_unavailable",)
                    continue
                finally:
                    times["retry"] = times.get("retry", 0.0) + (perf_counter() - before) * 1000
                checks += (check,)
                if check.outcome != "pass":
                    reasons += (f"ocr_{key}_unresolved",)
        return snapshot()
