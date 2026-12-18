"""Exercise routing and evidence without depending on installed OCR models."""

import socket
from decimal import Decimal
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image
from reportlab.pdfgen.canvas import Canvas

from documind_extract import (
    DocumentLimitError,
    DocumentScanner,
    EngineUnavailableError,
    InvalidDocumentError,
    ScanResult,
)
from documind_extract.ocr.base import Word
from documind_extract.ocr.models import verify
from documind_extract.ocr.preprocess import Transform

FIXTURES = Path(__file__).parents[1] / "fixtures/synthetic"


class Stub:
    name = "stub"
    version = "test"

    def __init__(self, confidence=0.99, retry="USD 12.00"):
        self.confidence = confidence
        self.retry = retry
        self.calls = []

    def recognize(self, image, *, single_line=False):
        self.calls.append((image.size, single_line))
        if single_line:
            return [Word(self.retry, (0, 0, 10, 10), 0.99)] if self.retry else []
        w, h = image.size
        return [
            Word("Invoice", (0, 0, w / 4, h / 10), 0.99),
            Word("Total", (0, h * 0.5, w * 0.3, h * 0.6), 0.99),
            Word("USD 12.00", (w * 0.6, h * 0.5, w * 0.9, h * 0.6), self.confidence),
        ]


def picture(fmt="PNG", size=(400, 200)):
    stream = BytesIO()
    Image.new("RGB", size, "white").save(stream, format=fmt)
    return stream.getvalue()


def test_native_pdf_never_loads_model(tmp_path):
    result = DocumentScanner(ocr="rapidocr", model_dir=tmp_path).scan(FIXTURES / "clean.pdf")
    assert result.pages[0].method == "native"
    assert "ocr" not in result.timings_ms


@pytest.mark.parametrize("fmt", ["PNG", "JPEG"])
def test_image_source_and_timings(fmt):
    engine = Stub()
    result = DocumentScanner(ocr=engine).scan(picture(fmt))
    assert result.pages[0].method == "ocr"
    assert result.fields["total"].source == "ocr"
    assert result.fields["total"].bbox == pytest.approx((0.6, 0.5, 0.9, 0.6))
    assert result.engine_versions == {"stub": "test"}
    assert result.status == "review" and result.fields["total"].confidence is None
    assert {"render", "ocr", "preprocess"} <= result.timings_ms.keys()
    assert len(engine.calls) == 1
    assert ScanResult.model_validate_json(result.model_dump_json()) == result


@pytest.mark.parametrize(
    ("rotation", "expected"),
    [
        (0, (0.6, 0.5, 0.9, 0.6)),
        (90, (0.5, 0.1, 0.6, 0.4)),
        (180, (0.1, 0.4, 0.4, 0.5)),
        (270, (0.4, 0.6, 0.5, 0.9)),
    ],
)
def test_rotated_highlights(rotation, expected):
    result = DocumentScanner(ocr=Stub()).scan(picture(), rotation=rotation)
    assert result.fields["total"].bbox == pytest.approx(expected)


def test_inverse_deskew_maps_all_four_corners():
    transform = Transform((100, 100), (142, 142), 45)
    assert transform.inverse((61, 61, 81, 81)) == pytest.approx(
        (0.35858, 0.35858, 0.64142, 0.64142), abs=0.00001
    )


@pytest.mark.parametrize(
    ("retry", "outcome"), [("USD 12.00", "pass"), ("USD 72.00", "fail"), ("", "unknown")]
)
def test_one_padded_retry_preserves_original(retry, outcome):
    engine = Stub(0.3, retry)
    result = DocumentScanner(ocr=engine).scan(picture())
    assert len(engine.calls) == 2
    (width, height), single = engine.calls[1]
    assert single and 240 < width < 400 and 40 < height < 200
    assert result.checks[-1].outcome == outcome
    assert result.fields["total"].value == Decimal("12.00")
    assert result.fields["total"].raw == "USD 12.00"
    assert ("ocr_total_unresolved" in result.review_reasons) == (outcome != "pass")
    if outcome == "fail":
        assert result.fields["total"].candidates[0].raw == retry


def test_mixed_pdf_maps_image_region_and_keeps_native_evidence():
    stream = BytesIO()
    pdf = Canvas(stream, pagesize=(400, 400))
    pdf.drawString(20, 360, "Invoice No: ID-33")
    pdf.drawInlineImage(Image.new("RGB", (50, 50), "white"), 0, 0, 400, 200)
    pdf.save()
    engine = Stub()
    result = DocumentScanner(ocr=engine).scan(stream.getvalue())
    assert result.pages[0].method == "mixed"
    assert result.fields["invoice_id"].source == "native"
    assert result.fields["total"].bbox == pytest.approx((0.6, 0.75, 0.9, 0.8))
    assert engine.calls[0][0][1] < 560


def test_image_only_pdf_uses_high_resolution_crop():
    stream = BytesIO()
    pdf = Canvas(stream, pagesize=(400, 200))
    pdf.drawInlineImage(Image.new("RGB", (50, 50), "white"), 0, 0, 400, 200)
    pdf.save()
    engine = Stub(0.4)
    result = DocumentScanner(ocr=engine).scan(stream.getvalue())
    assert result.pages[0].method == "ocr"
    assert len(engine.calls) == 2
    assert 660 < engine.calls[1][0][0] < 740


def test_model_verification_and_limits(tmp_path, monkeypatch):
    with pytest.raises(EngineUnavailableError, match="Missing"):
        verify("rapidocr", tmp_path)
    (tmp_path / "PP-OCRv6_det_small.onnx").write_bytes(b"bad")
    with pytest.raises(EngineUnavailableError, match="Checksum"):
        verify("rapidocr", tmp_path)
    with pytest.raises(EngineUnavailableError, match="Page 1"):
        DocumentScanner().scan(picture())
    with pytest.raises(InvalidDocumentError):
        DocumentScanner(ocr=Stub()).scan(b"\xff\xd8\xffinvalid")
    monkeypatch.setattr("documind_extract.ingest.render.MAX_PIXELS", 500)
    engine = Stub()
    with pytest.raises(DocumentLimitError):
        DocumentScanner(ocr=engine).scan(picture())
    assert not engine.calls


def test_rapidocr_offline_rotated_invoice(monkeypatch):
    pytest.importorskip("rapidocr")
    pytest.importorskip("onnxruntime")

    def deny(*args, **kwargs):
        pytest.fail("OCR attempted network access")

    monkeypatch.setattr(socket.socket, "connect", deny)
    monkeypatch.setattr(socket, "getaddrinfo", deny)
    result = DocumentScanner(ocr="rapidocr").scan(FIXTURES / "rotated.png")
    total = result.fields["total"]
    assert total.value == Decimal("252.00")
    assert total.bbox == pytest.approx((0.676, 0.083, 0.691, 0.192), abs=0.02)
    assert result.fields["invoice_id"].value == "CP-0017"


def test_deduplicate_native_layer_and_route_narrow_scanned_strip():
    pdf_data = BytesIO()
    pdf = Canvas(pdf_data, pagesize=(400, 400))
    for _ in range(2):
        pdf.drawString(20, 350, "Invoice No: SYN-8")
    pdf.drawInlineImage(Image.new("RGB", (100, 10), "white"), 0, 50, 400, 40)
    pdf.save()
    engine = Stub()
    result = DocumentScanner(ocr=engine).scan(pdf_data.getvalue())
    assert result.fields["invoice_id"].value == "SYN-8"
    assert result.fields["total"].bbox == pytest.approx((0.6, 0.825, 0.9, 0.835))
    assert result.pages[0].method == "mixed"
    assert engine.calls[0][0][1] < 115


def test_faint_preparation_preserves_coordinates_and_normal_print():
    from documind_extract.ocr.preprocess import enhance_faint

    faint = Image.new("RGB", (60, 40), "white")
    faint.paste((240, 240, 240), (15, 12, 40, 16))
    enhanced = enhance_faint(faint)
    assert enhanced.getpixel((16, 13)) == (0, 0, 0)
    assert enhanced.getpixel((16, 16)) == (255, 255, 255)
    assert enhance_faint(enhanced) is enhanced


def test_retry_budget_prioritizes_total_and_avoids_legible_discrepancies():
    class Amounts(Stub):
        def recognize(self, image, *, single_line=False):
            if single_line:
                return super().recognize(image, single_line=True)
            self.calls.append((image.size, False))
            return [
                Word(text, (5, 5 + i * 30, 220, 22 + i * 30), self.confidence)
                for i, text in enumerate(
                    ["Invoice", "Subtotal USD 10.00", "Tax USD 2.00", "Total USD 14.00"]
                )
            ]

    low = Amounts(0.4)
    result = DocumentScanner(ocr=low).scan(picture())
    assert [c.id for c in result.checks if c.id.endswith("_retry")] == [
        "ocr_total_retry",
        "ocr_subtotal_retry",
    ]
    assert "ocr_tax_retry_budget" in result.warnings
    assert result.fields["total"].value == Decimal("14.00")
    high = Amounts()
    result = DocumentScanner(ocr=high).scan(picture())
    assert len(high.calls) == 1
    assert any(c.id == "invoice_sum" and c.outcome == "fail" for c in result.checks)


def test_washed_out_page_with_real_ocr():
    pytest.importorskip("rapidocr")
    pytest.importorskip("onnxruntime")
    from benchmarks.phase2 import Sample

    result = DocumentScanner(ocr="rapidocr").scan(Sample(0, 0).source("washed"))
    assert result.fields["total"].value == 12000
    assert [row["amount"].value for row in result.line_items] == [10000, 2000]


def test_optional_retry_failure_keeps_first_reading():
    class BrokenRetry(Stub):
        def recognize(self, image, *, single_line=False):
            if single_line:
                raise EngineUnavailableError("Retry unavailable")
            return super().recognize(image)

    result = DocumentScanner(ocr=BrokenRetry(0.2)).scan(picture())
    assert result.fields["total"].value == 12
    assert "ocr_total_retry_unavailable" in result.warnings


def test_empty_mixed_region_retains_header_and_requests_rescan():
    class Empty(Stub):
        def recognize(self, image, *, single_line=False):
            return []

    stream = BytesIO()
    pdf = Canvas(stream, pagesize=(400, 400))
    pdf.drawString(20, 360, "Invoice No: ID-33")
    pdf.drawInlineImage(Image.new("RGB", (50, 50), "white"), 0, 0, 400, 200)
    pdf.save()
    scan = DocumentScanner(ocr=Empty()).scan(stream.getvalue())
    assert scan.fields["invoice_id"].value == "ID-33"
    assert "page_1_no_readable_text" in scan.warnings
    assert scan.fields["total"] is None


def test_small_skew_inside_crop_preserves_center_and_extent():
    # The processed canvas is expanded for the 3-degree rotation.
    crop = Transform((400, 200), (410, 222), 3, (0.2, 0.4, 0.8, 0.7))
    assert crop.inverse((165, 101, 245, 121)) == pytest.approx(
        (0.43930, 0.53188, 0.56070, 0.56812), abs=0.0001
    )


def test_retry_time_limit_does_not_discard_observation(monkeypatch):
    monkeypatch.setattr("documind_extract.scanner._RETRY_DEADLINE_SECONDS", 0)
    engine = Stub(0.4)
    result = DocumentScanner(ocr=engine).scan(picture())
    assert result.fields["total"].value == 12
    assert "ocr_total_retry_budget" in result.warnings
    assert len(engine.calls) == 1
