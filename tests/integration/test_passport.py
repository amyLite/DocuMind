import json
import socket
from datetime import date
from io import BytesIO
from pathlib import Path

import pytest
from pydantic import ValidationError
from reportlab.pdfgen.canvas import Canvas

from benchmarks.passport_samples import image_sample, passport
from documind_extract import (
    DocumentScanner,
    DocumentTypeDisabledError,
    DocumentTypeMismatchError,
    Edit,
    MultipleDocumentsError,
    ReviewSession,
    ScanResult,
    rapidocr_ready,
)
from documind_extract.cli import main
from documind_extract.ocr.base import Word
from documind_extract.validate.passport import validate_passport

ROOT = Path(__file__).parents[1] / "fixtures/synthetic"


def sample(title):
    buf = BytesIO()
    c = Canvas(buf)
    for i, line in enumerate(title.splitlines()):
        c.drawString(42, 780 - 25 * i, line)
    c.save()
    return buf.getvalue()


@pytest.mark.parametrize(
    "kinds", ["passport", [], ["unknown"], ["auto"], ["passport", "other"], 123]
)
def test_invalid_types(kinds):
    with pytest.raises(ValueError):
        DocumentScanner(allowed_document_types=kinds)


def test_restrictions_are_copied_and_checked_before_read():
    kinds = ["passport"]
    scanner = DocumentScanner(allowed_document_types=kinds)
    kinds.append("invoice")
    with pytest.raises(DocumentTypeDisabledError):
        scanner.scan("absent.pdf", document_type="invoice")
    with pytest.raises(DocumentTypeDisabledError):
        scanner.scan(ROOT / "clean.pdf")
    assert scanner.scan(passport()).document_type == "passport"
    with pytest.raises(DocumentTypeDisabledError):
        DocumentScanner(allowed_document_types=["invoice"]).scan(passport())


def test_routing_matrix_and_compatibility():
    docs = {
        "invoice": ROOT / "clean.pdf",
        "bank_statement": ROOT / "statement.pdf",
        "passport": passport(),
    }
    for kind, pdf in docs.items():
        for hint in (*docs, "auto"):
            if hint not in ("auto", kind):
                with pytest.raises(DocumentTypeMismatchError):
                    DocumentScanner().scan(pdf, document_type=hint)
            else:
                doc = DocumentScanner().scan(pdf, document_type=hint)
                assert doc.document_type == kind
                assert doc.schema_version == ("1.1" if kind == "passport" else "1.0")
                assert ScanResult.model_validate_json(doc.model_dump_json()) == doc
    assert DocumentScanner().scan(sample("Invoice\nPassport processing")).document_type == "invoice"


@pytest.mark.parametrize(
    "body",
    [
        "Notes",
        "VISA\nPassport number 111111\nSurname\nNationality",
        "Identity card\nPassport number\nDate of birth\nSurname",
        "INVOICE\nPassport\nNationality\nSurname",
    ],
)
def test_unknown_has_no_identity_fields(body):
    s = DocumentScanner(ai="auto").scan(sample(body))
    assert s.document_type == "unknown" and not s.fields and not s.checks and not s.line_items
    assert "local_ai" not in s.timings_ms


@pytest.mark.parametrize("more", [{"repeat": True}, {"duplicate": True}])
def test_multiple_identities(more):
    with pytest.raises(MultipleDocumentsError):
        DocumentScanner().scan(passport(**more))


@pytest.mark.parametrize("alternate", [True, False])
def test_native_passport_without_ocr_or_ai(alternate, monkeypatch):
    s = DocumentScanner(ocr="rapidocr", ai="auto")
    monkeypatch.setattr(s, "_engine", lambda n: pytest.fail("OCR"))
    r = s.scan(passport(alternate=alternate))
    assert not r.transactions and not r.line_items and r.coverage is None and not r.tables
    assert r.status == "review" and "local_ai" not in r.timings_ms
    assert all(c.outcome == "pass" for c in validate_passport(r.fields, today=date(2026, 12, 22)))
    assert r.fields["passport_number"].value == ("A76543210" if alternate else "0001234AB")
    assert r.fields["date_of_birth"].value == (
        date(1982, 3, 21) if alternate else date(1990, 5, 12)
    )
    assert r.fields["expiry_date"].value == (date(2031, 4, 1) if alternate else date(2032, 9, 5))
    assert r.fields["place_of_birth"].value == "COVE"
    assert r.fields["issuing_authority"].value == "TEST OFFICE"
    assert r.fields["mrz_passport_number"].bbox[2] < r.fields["mrz_line_2"].bbox[2]
    with pytest.raises(ValidationError):
        ScanResult.model_validate({**r.model_dump(), "schema_version": "1.0"})


def test_review_preserves_observations_and_expiry_boundary():
    doc = DocumentScanner().scan(passport(number="0001234AC"))
    session = ReviewSession(doc)

    def outcomes(checks):
        return {c.id: c.outcome for c in checks}

    assert outcomes(doc.checks)["compare_passport_number"] == "fail"
    edits = [Edit(field="passport_number", value="0001234AB")]
    updated = session.review(edits)
    assert outcomes(updated.checks)["compare_passport_number"] == "pass"
    assert updated.corrections[0].before == "0001234AC"
    assert session.review([]).checks == doc.checks
    assert (
        outcomes(validate_passport(doc.fields, today=date(2032, 9, 5)))["passport_not_expired"]
        == "pass"
    )
    assert (
        outcomes(validate_passport(doc.fields, today=date(2032, 9, 6)))["passport_not_expired"]
        == "fail"
    )
    for bad in (Edit(field="mrz_line_1", value="fake"), Edit(field="issue_date", value="2000")):
        with pytest.raises(ValueError):
            session.review([bad])


def test_missing_visible_dates_and_cli(tmp_path, capsys):
    pdf = tmp_path / "sample.pdf"
    pdf.write_bytes(passport(visual=False))
    assert main(["scan", str(pdf), "--type", "passport"]) == 0
    s = json.loads(capsys.readouterr().out)
    assert s["fields"]["date_of_birth"]["value"] is None
    assert s["fields"]["passport_number"]["value"] == "0001234AB"
    assert s["fields"]["issue_date"] is None
    assert (
        next(c for c in s["checks"] if c["id"] == "compare_passport_number")["outcome"] == "unknown"
    )


def test_one_bounded_retry_and_source_mapping():
    class Engine:
        name = "stub"
        version = "1"
        calls = 0

        def recognize(self, image, *, single_line=False):
            self.calls += 1
            w, h = image.size
            upper = Word("P<UTORIVER<<NORA<MAE".ljust(44, "<"), (0, h * 0.81, w, h * 0.85), 1)
            if self.calls == 1:
                return [upper]
            assert h < 820
            return [
                Word("0001234AB5UTO9005123F3209055<<<<<<<<<<<<<<02", (0, h * 0.7, w, h * 0.9), 1)
            ]

    engine = Engine()
    s = DocumentScanner(ocr=engine).scan(image_sample(), rotation=0)
    assert engine.calls == 2 and s.fields["passport_number"].bbox[1] > 0.8
    assert "mrz_recovered_on_retry" in s.warnings


@pytest.mark.skipif(not rapidocr_ready(), reason="Optional OCR engine absent")
def test_offline_passport_ocr(monkeypatch):
    monkeypatch.setattr(socket.socket, "connect", lambda *args: pytest.fail("Unexpected network"))
    s = DocumentScanner(ocr="rapidocr").scan(image_sample())
    assert s.document_type == "passport"
    assert s.fields["date_of_birth"].value == date(1990, 5, 12)
    assert s.fields["passport_number"].value == "0001234AB"
    assert s.fields["mrz_line_2"].source == "ocr"
    assert next(c for c in s.checks if c.id == "mrz_passport_number").outcome == "pass"


def test_extended_identifier_keeps_disjoint_evidence():
    lower = "AB1234567<UTO9005123F3209055" + "8904".ljust(14, "<") + "<0"
    doc = DocumentScanner().scan(passport(lower=lower, visual=False))
    number = doc.fields["passport_number"]
    assert number.value == "AB1234567890" and number.raw == "AB1234567"
    assert number.additional_spans[0].raw == "890"
    assert number.bbox[2] < number.additional_spans[0].bbox[0]


def test_nationality_retry_uses_only_the_code_preserving_original_text():
    class Engine:
        name = "stub"
        version = "1"
        calls = 0

        def recognize(self, image, *, single_line=False):
            self.calls += 1
            if single_line:
                assert image.width < 230
                return [Word("UTO", (0, 0, 30, 10), 1)]
            return [
                Word("Nationality: UTO", (50, 100, 220, 120), 1),
                Word("P<UTORIVER<<NORA<MAE".ljust(44, "<"), (40, 680, 1080, 710), 1),
                Word("0001234AB5UT09005123F3209055<<<<<<<<<<<<<<02", (40, 730, 1080, 760), 1),
            ]

    engine = Engine()
    s = DocumentScanner(ocr=engine).scan(image_sample(), rotation=0)
    assert engine.calls == 2
    assert s.fields["mrz_line_2"].raw[10:13] == "UT0"
    assert s.fields["mrz_nationality_retry"].raw == "UTO"
    assert "mrz_nationality_recovered" in s.warnings
    edited = ReviewSession(s).review([Edit(field="nationality", value="USA")])
    assert next(c for c in edited.checks if c.id == "compare_nationality").outcome == "fail"
    assert next(c for c in edited.checks if c.id == "mrz_format").outcome == "pass"


@pytest.mark.parametrize("mode", ["auto", "passport"])
def test_merged_ocr_labels_do_not_look_like_multiple_identity_pages(mode):
    class Engine:
        name = "stub"
        version = "1"

        def recognize(self, image, *, single_line=False):
            lines = [
                "PASSPORT",
                "Passport No A1234567",
                "Date of birth 12051990",
                "Passport Number A1234567 Nationality UTO",
                "P<UTOEXAMPLE<<SAM".ljust(44, "<"),
                "0001234AB5UTO9005123F3209055<<<<<<<<<<<<<<02",
            ]
            return [
                Word(line, (20, y * 64, 1100, y * 64 + 28), 0.99) for y, line in enumerate(lines, 1)
            ]

    doc = DocumentScanner(ocr=Engine()).scan(image_sample(), document_type=mode, rotation=0)
    assert doc.document_type == "passport"
    assert doc.fields["passport_number"].value == "A1234567"
    assert doc.fields["mrz_passport_number"].value == "0001234AB"
    assert next(c for c in doc.checks if c.id == "compare_passport_number").outcome == "fail"


def test_two_distinct_machine_readable_lines_still_require_separate_pages():
    data = sample(
        "PASSPORT\n"
        "P<UTORIVER<<NORA<MAE<<<<<<<<<<<<<<<<<<<<<<<<\n"
        "0001234AB5UTO9005123F3209055<<<<<<<<<<<<<<02\n"
        "A765432104UTO8203210M3104013<<<<<<<<<<<<<<06"
    )
    with pytest.raises(MultipleDocumentsError):
        DocumentScanner().scan(data)


BACK = "Passport No. 0001234AB\nFather / Guardian\nAddress\nFICTIONAL STREET"


@pytest.mark.parametrize("mode", ["auto", "passport"])
def test_matching_supplement_preserves_identity_and_records_back(mode):
    scanner = DocumentScanner(allowed_document_types=["passport"])
    result = scanner.scan(passport(extra_pages=(BACK,)), document_type=mode)
    single = scanner.scan(passport())
    assert [p.number for p in result.pages] == [1, 2]
    assert all(result.fields[k] == value for k, value in single.fields.items())
    assert result.fields["address"].value == "FICTIONAL STREET"
    assert result.fields["address"].page == 2
    assert result.fields["father_or_guardian_name"] is None
    assert result.fields["back_passport_number"].value == "0001234AB"
    assert ScanResult.model_validate_json(result.model_dump_json()) == result
    assert next(c for c in result.checks if c.id == "passport_number_both_pages").outcome == "pass"
    with pytest.raises(ValidationError):
        ScanResult.model_validate({**result.model_dump(), "pages": single.pages})
    with pytest.raises(ValueError):
        ReviewSession(single).review([Edit(field="address", value="NEW ADDRESS")])


@pytest.mark.parametrize(
    "options",
    [
        {"extra_pages": (BACK.replace("0001234AB", "A76543210"),)},
        {"extra_pages": (BACK.replace("0001234AB", "0001234AB9"),)},
        {"extra_pages": ("Previous " + BACK,)},
        {"extra_pages": (BACK.replace("Passport No. ", "Old Passport No.\n"),)},
        {"extra_pages": ("Passport No. 0001234AB",)},
        {"extra_pages": ("File No. 0001234AB\nGuardian\nAddress\nFICTIONAL STREET",)},
        {"extra_pages": (BACK, BACK)},
        {"extra_pages": (BACK + "\nDate of birth",)},
        {"extra_pages": (BACK + "\nINVOICE",)},
        {"extra_pages": (BACK + "\nVISA",)},
        {"extra_pages": (BACK + "\nA765432104UTO8203210M3104013<<<<<<<<<<<<<<06",)},
        {"extra_pages": (BACK,), "number": "0001234AC"},
        {"extra_pages": (BACK,), "lower": "0001234AB6UTO9005123F3209055<<<<<<<<<<<<<<02"},
    ],
)
def test_unconfirmed_extra_page_rejected(options):
    with pytest.raises(MultipleDocumentsError):
        DocumentScanner().scan(passport(**options))


def test_bilingual_date_captions_and_misread_issue_label():
    class Engine:
        name = "stub"
        version = "1"

        def recognize(self, image, *, single_line=False):
            return [
                Word("PASSPORT", (15, 20, 210, 40), 1),
                Word("/ Date of birth", (15, 70, 200, 95), 1),
                Word("X /Sex", (300, 70, 380, 95), 1),
                Word("12/05/1990", (15, 100, 185, 125), 1),
                Word("F", (305, 100, 330, 125), 1),
                Word("X/Date of lssue", (15, 150, 200, 175), 1),
                Word("05/09/2022", (15, 180, 190, 205), 1),
                Word("P<UTORIVER<<NORA<MAE".ljust(44, "<"), (40, 680, 1080, 710), 1),
                Word("0001234AB5UTO9005123F3209055<<<<<<<<<<<<<<02", (40, 730, 1080, 760), 1),
            ]

    result = DocumentScanner(ocr=Engine()).scan(image_sample(), rotation=0)
    assert result.fields["date_of_birth"].value == date(1990, 5, 12)
    assert result.fields["issue_date"].value == date(2022, 9, 5)
    assert result.fields["sex"].value == "F"


def test_family_history_and_multiline_address_with_review():
    reverse = (
        "Name of Father / Legal Guardian    0001234AB\nRAY RIVER\n"
        "Name of Mother: JUNE LANE\nName of Spouse\nSKY GREEN\n"
        "Permanent address: 15 SAMPLE WAY\nWEST HARBOUR\nPIN: 001234, COVE\n"
        "Old Passport No. Date and Place of Issue\nZ1234567 12/01/2012 TEST TOWN\n"
        "File No.\nF0071234"
    )
    r = DocumentScanner().scan(passport(extra_pages=(reverse,)))
    expected = {
        "father_or_guardian_name": "RAY RIVER",
        "mother_name": "JUNE LANE",
        "spouse_name": "SKY GREEN",
        "file_number": "F0071234",
        "postal_code": "001234",
        "address": "15 SAMPLE WAY\nWEST HARBOUR\nPIN: 001234, COVE",
        "previous_passport_number": "Z1234567",
        "previous_issue_date": date(2012, 1, 12),
        "previous_place_of_issue": "TEST TOWN",
    }
    for key, value in expected.items():
        assert r.fields[key].value == value, key
        assert r.fields[key].page == 2
    address = r.fields["address"]
    assert [s.raw for s in address.additional_spans] == ["WEST HARBOUR", "PIN: 001234, COVE"]
    review = ReviewSession(r)
    changed = review.review(
        [
            Edit(field="back_passport_number", value="0001234AC"),
            Edit(field="previous_issue_date", value="2025-01-01"),
            Edit(field="address", value="FICTIONAL ROAD\nCOVE"),
        ]
    )
    results = {c.id: c.outcome for c in changed.checks}
    assert results["passport_number_both_pages"] == "fail"
    assert results["previous_issue_before_current"] == "fail"
    assert changed.fields["address"] == "FICTIONAL ROAD\nCOVE"
    assert review.review([]).checks == r.checks
    assert review.review([]).fields["address"] == expected["address"]
    assert address.raw == "15 SAMPLE WAY"
    with pytest.raises(ValidationError):
        ScanResult.model_validate(
            {**r.model_dump(), "fields": {**r.fields, "address": r.fields["surname"]}}
        )


def test_two_scanned_pages_reuse_ocr_and_keep_printed_nationality_separate():
    class Engine:
        name = "stub"
        version = "1"
        calls = 0

        def recognize(self, image, *, single_line=False):
            self.calls += 1
            if self.calls == 1:
                return [
                    Word("PASSPORT", (15, 20, 210, 40), 1),
                    Word("X / Nationality", (200, 70, 380, 95), 1),
                    Word("Y . Passport No.", (550, 70, 800, 95), 1),
                    Word("/EXAMPLE", (205, 100, 370, 125), 1),
                    Word("0001234AB", (550, 100, 760, 125), 1),
                    Word("Place of Issue", (200, 150, 380, 175), 1),
                    Word("COVE", (200, 180, 360, 205), 1),
                    Word("P<UTORIVER<<NORA<MAE".ljust(44, "<"), (40, 680, 1080, 710), 1),
                    Word("0001234AB5UTO9005123F3209055<<<<<<<<<<<<<<02", (40, 730, 1080, 760), 1),
                ]
            return [
                Word("X / Name of Father / Legal Guardian", (20, 70, 480, 95), 1),
                Word("0001234AB", (600, 70, 790, 95), 1),
                Word("RAY RIVER", (20, 100, 210, 125), 1),
                Word("/ Address", (20, 150, 180, 175), 1),
                Word("11 SAMPLE WAY", (20, 180, 230, 205), 1),
                Word("PIN:006789, COVE", (20, 215, 290, 240), 1),
                Word("Old Passport No. Date and Place of Issue", (20, 250, 600, 275), 1),
                Word("File No.", (20, 300, 290, 325), 1),
                Word("F1234567", (20, 335, 290, 360), 1),
            ]

    # Two image-only pages ensure both passes go through the same engine.
    buf = BytesIO()
    canvas = Canvas(buf, pagesize=(600, 410))
    for _ in range(2):
        canvas.rect(10, 10, 20, 20)
        canvas.showPage()
    canvas.save()
    engine = Engine()
    doc = DocumentScanner(ocr=engine).scan(buf.getvalue(), rotation=0)
    assert engine.calls == 2
    assert doc.fields["nationality"].raw == "/EXAMPLE"
    assert doc.fields["nationality"].value == "EXAMPLE"
    assert doc.fields["mrz_nationality"].value == "UTO"
    assert doc.fields["place_of_issue"].value == "COVE"
    assert doc.fields["father_or_guardian_name"].value == "RAY RIVER"
    assert doc.fields["previous_passport_number"] is None
    assert doc.fields["file_number"].value == "F1234567"
    assert doc.fields["postal_code"].value == "006789"
    assert doc.fields["address"].additional_spans[0].source == "ocr"
    assert doc.fields["address"].additional_spans[0].page == 2


def test_nationality_inline_with_next_label_in_one_ocr_box():
    from documind_extract.extract.passport.visual import visible
    from documind_extract.ingest.geometry import Token
    from documind_extract.schemas import Span

    box = (0.1, 0.1, 0.9, 0.2)
    token = Token(
        Span(raw="Nationality EXAMPLE Passport No. 0001234AB", page=1, bbox=box, source="ocr"), box
    )
    assert visible([[token]])["nationality"].value == "EXAMPLE"
