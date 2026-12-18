"""Re-read an uncertain amount. A retry never rewrites the original evidence."""

from ..extract.invoice.totals import parse_amount
from ..ingest.render import render
from ..schemas import Check, Field, Span
from .base import OcrEngine
from .preprocess import enhance_faint, rotate


def retry_amount(
    data: bytes, total: Field, engine: OcrEngine, angle: float, key: str
) -> tuple[Field, Check]:
    left, top, right, bottom = total.bbox
    padding = 0.012
    region = (
        max(0.0, left - padding),
        max(0.0, top - padding),
        min(1.0, right + padding),
        min(1.0, bottom + padding),
    )
    crop = rotate(render(data, total.page, region, dpi=400), angle)
    words = engine.recognize(enhance_faint(crop), single_line=True)
    raw = " ".join(w.text for w in sorted(words, key=lambda w: w.box[0])).strip()
    amount, code = parse_amount(raw, total.currency)
    if not raw:
        return total, Check(id=f"ocr_{key}_retry", outcome="unknown")
    if amount is not None and amount == total.value and (not code or code == total.currency):
        return total, Check(id=f"ocr_{key}_retry", outcome="pass")
    if raw != total.raw:
        alternative = Span(raw=raw, page=total.page, bbox=region, source="ocr")
        total = total.model_copy(update={"candidates": (*total.candidates, alternative)})
    return total, Check(id=f"ocr_{key}_retry", outcome="fail" if amount is not None else "unknown")
