"""Independent synthetic OCR observations for invoice recovery and tariff validation."""

from decimal import Decimal
from io import BytesIO

import pytest
from PIL import Image
from reportlab.pdfgen.canvas import Canvas

from documind_extract import (
    DocumentScanner,
    EngineUnavailableError,
    InvalidDocumentError,
    interpret,
    review_document,
)
from documind_extract.ocr.base import Word


def pdf(count=1):
    stream = BytesIO()
    canvas = Canvas(stream, pagesize=(360, 480))
    for _ in range(count):
        canvas.drawInlineImage(Image.new("RGB", (20, 20), "white"), 0, 0, 360, 480)
        canvas.showPage()
    canvas.save()
    return stream.getvalue()


class Readings:
    name = "fixture"
    version = "1"

    def __init__(self, *pages):
        self.pages = iter(pages)

    def recognize(self, image, *, single_line=False):
        page = next(self.pages)
        if page is None:
            raise EngineUnavailableError("fixture unavailable")
        words = []
        for i, (positions, cells) in enumerate(page):
            for x, value in zip(positions, cells, strict=True):
                width = min(970 - x, max(30, 7 * len(value)))
                words.append(Word(value, (x, 50 + i * 42, x + width, 66 + i * 42), 0.99))
        return words


def charges(*, heading="Net USD", wrong=False):
    cols = [40, 80, 155, 375, 565, 615, 750, 866]
    facts = [40, 160, 370, 525, 700, 850]
    return [
        ([40, 700], ["Fictional Courier", "EXPRESS FREIGHT INVOICE"]),
        ([40, 690], ["Orbit Ltd", "AA-750 / Page 1"]),
        (
            [40, 300, 580, 810],
            ["Account / Bill to", "Purchase order", "Issue date", "Net 10 / Due"],
        ),
        ([40, 300, 580, 810], ["Example LLC", "P-07", "2025-08-01", "2025-08-11"]),
        ([40, 720], ["01 XYZ / ZZZ City", "Master AWB 222-3000 4050"]),
        (
            facts,
            ["Pieces", "Each L × W × H (cm)", "Gross kg", "Volume kg", "Billed kg", "Days held"],
        ),
        (facts, ["2", "60×50×50", "83", "100", "110", "3"]),
        (cols, ["Ln", "Code", "Service", "AWB reference", "Unit", "Qty", "Rate", heading]),
        (cols, ["11", "AIR", "Air freight", "22230004050", "kg", "110", "4.00", "440.00"]),
        (cols, ["12", "WRH", "Storage", "222-3000-4050", "day", "3", "5.00", "15.00"]),
        (
            cols,
            [
                "13",
                "ETC",
                "Packing",
                "222-30004050",
                "pc",
                "4",
                "3.00",
                "13.00" if wrong else "12.00",
            ],
        ),
        ([40, 866], ["Shipment subtotal / ZZZ", "468.00" if wrong else "467.00"]),
    ]


def summary(storage_label="Storage", po="P-07", extra=""):
    return [
        ([40], ["Currency USD"]),
        ([40, 245, 450, 650, 870], ["Sheet", "Route", "Master AWB", "Departure", "Net USD"]),
        ([40, 245, 450, 650, 870], ["01", "XYZ / ZZZ", "222-3000 4050", "2025-08-01", "467.00"]),
        ([40, 500, 870], ["Payment notes", "Subtotal", "467.00"]),
        ([40, 500, 870], ["Reference QA", "Contract rebate (fixed)", "-7.00"]),
        ([500, 870], ["Tax", "0.00"]),
        ([40, 500, 870], ["Statement period", "Invoice total", "460.00"]),
        ([500, 870], ["Deposit received", "-50.00"]),
        ([500, 870], ["Balance due", "410.00"]),
        ([40], [f"Agreed tariff / {po} / Schedule A"]),
        (
            [40, 210],
            [
                "01 Weight",
                "Volume kg = pieces × length × width × height in cm / 3,000. "
                "Use the higher of gross and volume.",
            ],
        ),
        ([40, 210], ["02 Rounding", "Round up to the nearest 20 kg for all kg services."]),
        (
            [40, 210],
            [
                "03 Carriage",
                "Below 100 kg use USD 4.00/kg. "
                "At or above 100 kg use USD 3.00/kg on the full weight.",
            ],
        ),
        (
            [40, 210],
            [
                "04 " + storage_label,
                "First day free per shipment. Each additional day costs USD 5.00." + extra,
            ],
        ),
        (
            [40, 210],
            [
                "05 Settlement",
                "Deduct the fixed USD 7.00 rebate and the USD 50.00 deposit once each.",
            ],
        ),
    ]


def scan(*pages, ai="off"):
    return DocumentScanner(ocr=Readings(*pages), ai=ai).scan(pdf(len(pages)))


def failures(result):
    return {c.id: c.calculation.expected for c in result.checks if c.calculation}


def test_scanned_grids_currency_and_exact_threshold(monkeypatch):
    monkeypatch.setattr(interpret, "choose", lambda *a: pytest.fail("known layout routed to AI"))
    result = scan(charges(), summary(), ai="auto")
    assert [t.role for t in result.tables] == ["reference", "charges", "summary"]
    assert len(result.line_items) == 3
    assert result.line_items[0]["amount"].raw == "440.00"
    assert result.line_items[1]["unit"].raw == "day"
    assert result.line_items[1]["quantity"].raw == "3"
    assert result.fields["supplier"].value == "Orbit Ltd"
    assert result.fields["amount_paid"].value == Decimal("50.00")
    assert result.fields["balance_due"].page == 2
    assert failures(result) == {
        "item_1_chargeable_weight": "300.00",
        "item_2_storage_charge": "10.00",
    }
    assert review_document(result, []).checks == result.checks


def test_unverified_rate_and_exception_stay_unknown():
    for last in (summary(po="P-77"), summary(extra=" Except imports.")):
        result = scan(charges(), last)
        assert any(c.id == "item_2_billing_terms" and c.outcome == "unknown" for c in result.checks)
        assert not any(k.startswith("item_2_") for k in failures(result))


def test_mismatched_freight_unit_leaves_contract_check_open():
    page = charges()
    page[8][1][4] = "lb"
    result = scan(page, summary())
    assert any(c.id == "item_1_billing_terms" and c.outcome == "unknown" for c in result.checks)
    assert "item_1_chargeable_weight" not in failures(result)


def test_alternate_title_needs_billing_evidence():
    with pytest.raises(InvalidDocumentError):
        scan([([40], ["Letter about an invoice"]), ([40], ["Thank you"])])
    result = scan([([40], ["Studio work invoice"]), ([40], ["Bill to: Sample"])])
    assert result.status == "review" and result.coverage.gaps


def test_partial_ocr_preserves_readable_source():
    result = scan(charges(), None)
    assert len(result.pages) == 2 and len(result.line_items) == 3
    assert "page_2_no_readable_text" in result.warnings
    assert "incomplete_ocr" in result.review_reasons
    assert result.coverage.gaps
    assert result.checks == review_document(result, []).checks


def test_model_maps_headers_without_overwriting_source_or_wrong_amount(monkeypatch):
    requests = []

    def choose(task, prompt):
        requests.append((task, prompt))
        return "A", "local_ai_unverified"

    monkeypatch.setattr(interpret, "choose", choose)
    page = charges(heading="Extended billing", wrong=True)
    result = scan(page, summary(), ai="auto")
    assert len(requests) == 1 and "Extended billing" in requests[0][1]
    assert "Orbit" not in requests[0][1] and "440.00" not in requests[0][1]
    assert result.tables[1].headers[-1].raw == "Extended billing"
    assert result.line_items[2]["amount"].raw == "13.00"
    assert failures(result)["item_3_amount"] == "12.00"
    assert "local_ai_mapped_column" in result.warnings


def test_unsafe_mapping_does_not_make_new_amounts(monkeypatch):
    monkeypatch.setattr(interpret, "choose", lambda *a: ("A", "local_ai_unverified"))
    page = charges(heading="Other sums")
    page[8][1][-1] = "6.00"
    page[9][1][-1] = "7.00"
    result = scan(page, summary(), ai="auto")
    assert not result.line_items and result.fields["total"].value == 460
    assert result.tables[1].headers[-1].raw == "Other sums"
    assert "local_ai_unverified" in result.warnings and result.coverage.gaps


def test_tariff_classifier_rechecks_entire_clause(monkeypatch):
    monkeypatch.setattr(interpret, "choose", lambda *a: ("E", "local_ai_unverified"))
    result = scan(charges(), summary(storage_label="Warehousing"), ai="auto")
    assert "local_ai_mapped_tariff" in result.warnings
    assert failures(result)["item_2_storage_charge"] == "10.00"
    unsafe = scan(
        charges(), summary(storage_label="Warehousing", extra=" Only if insured."), ai="auto"
    )
    assert not any(k.startswith("item_2_") for k in failures(unsafe))
    assert "local_ai_unverified" in unsafe.warnings


def test_split_service_ocr_cells_keep_amount_and_text():
    page = charges()
    # A large gap between two words can split one description into two cells.
    xs, cells = page[8]
    page[8] = ([*xs[:3], 213, *xs[3:]], [*cells[:2], "Air", "freight", *cells[3:]])
    result = scan(page, summary())
    assert len(result.line_items) == 3
    assert result.line_items[0]["description"].raw == "Air freight"
    assert result.line_items[0]["amount"].value == 440


def test_conflicting_sheet_and_waybill_never_produce_a_carry_correction():
    last = summary()
    last[2][1][2] = "222-3000 9999"
    last[2][1][4] = "477.00"
    result = scan(charges(), last)
    check = next(c for c in result.checks if c.id == "summary_01_amount")
    assert check.outcome == "unknown" and check.calculation is None


def test_duplicate_amount_candidates_do_not_resolve_by_arithmetic(monkeypatch):
    monkeypatch.setattr(interpret, "choose", lambda *a: ("A", "local_ai_unverified"))
    page = charges(heading="Extended billing")
    for i in range(7, 11):
        xs, cells = page[i]
        page[i] = (
            [*xs[:7], 805, *xs[7:]],
            [*cells[:7], "Value" if i == 7 else cells[-1], cells[-1]],
        )
    result = scan(page, summary(), ai="auto")
    assert "local_ai_mapped_column" not in result.warnings
    assert not result.line_items


def test_preview_reuses_ocr_and_layout_and_never_infers_during_review(monkeypatch):
    from documind_extract.extract import invoice

    calls = []
    layouts = []
    previews = []
    original = invoice.discover_tables

    def collect(*args):
        layouts.append(1)
        return original(*args)

    def choose(task, prompt):
        assert previews and "local_ai" not in previews[0].timings_ms
        calls.append(task)
        return "A", "local_ai_unverified"

    monkeypatch.setattr(invoice, "discover_tables", collect)
    monkeypatch.setattr(interpret, "choose", choose)
    engine = Readings(charges(heading="Extended billing", wrong=True), summary())
    reads = []
    recognize = engine.recognize

    def track(image, *, single_line=False):
        reads.append(single_line)
        return recognize(image, single_line=single_line)

    monkeypatch.setattr(engine, "recognize", track)
    doc = DocumentScanner(ocr=engine, ai="auto").scan(pdf(2), _preview=previews.append)
    assert failures(doc)["item_3_amount"] == "12.00" and len(previews) == 1
    assert review_document(doc, []).checks == doc.checks
    assert reads == [False, False] and calls == ["column"] and len(layouts) == 2
