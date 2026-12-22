"""Fictional layout probes. No real passport images or identity values."""

from datetime import date
from io import BytesIO

import pytest
from reportlab.pdfgen.canvas import Canvas

from benchmarks.passport_samples import image_sample
from documind_extract import DocumentScanner, ReviewSession
from documind_extract.extract.passport.visual import printed_date
from documind_extract.ocr.base import Word

FIRST = "P<UTORIVER<<NORA<MAE".ljust(44, "<")
SECOND = "0001234AB5UTO9005123F3209055<<<<<<<<<<<<<<02"


def page(*lines):
    out = BytesIO()
    canvas = Canvas(out, pagesize=(650, 450), invariant=True)
    for n, line in enumerate(lines):
        canvas.drawString(15, 425 - n * 24, line)
    canvas.save()
    return out.getvalue()


@pytest.mark.parametrize(
    "title,labels",
    [
        (
            "REISEPASS",
            ("Familienname", "Vornamen", "Geburtsdatum", "Gültig bis", "Staatsangehörigkeit"),
        ),
        ("PASSEPORT", ("Nom", "Prénoms", "Date de naissance", "Date d'expiration", "Nationalité")),
        (
            "PASAPORTE",
            ("Apellidos", "Nombre", "Fecha de nacimiento", "Fecha de caducidad", "Nacionalidad"),
        ),
        (
            "PASSPORT",
            ("Etternavn / Surname", "Fornavn", "Fødselsdato", "Utløpsdato", "Nasjonalitet"),
        ),
        (
            "PASAPORTE",
            (
                "Apelyido",
                "Mga Pangalan",
                "Petsa ng kapanganakan",
                "Date of expiry",
                "Pagkamamamayan",
            ),
        ),
        (
            "PASSPORT",
            (
                "(1) Nom / Surname",
                "(2) Given names / Prénoms",
                "Date of birth / Date de naissance",
                "Valid until",
                "Nationality / Nationalité",
            ),
        ),
    ],
)
def test_visible_layouts_without_mrz(title, labels):
    values = ("RIVER", "NORA MAE", "12 MAI / MAY 1990", "05.09.2032", "EXAMPLE")
    r = DocumentScanner().scan(
        page(title, *(f"{k}: {v}" for k, v in zip(labels, values, strict=True)))
    )
    assert r.document_type == "passport" and r.status == "review"
    expected = {
        "surname": "RIVER",
        "given_names": "NORA MAE",
        "date_of_birth": date(1990, 5, 12),
        "expiry_date": date(2032, 9, 5),
        "nationality": "EXAMPLE",
    }
    for key, value in expected.items():
        assert r.fields[key] and r.fields[key].value == value, key
        assert r.fields[key].source == "native"


@pytest.mark.parametrize(
    "lines,expected",
    [
        (
            (
                "Names: NORA MAE RIVER",
                "Nationality: EXAMPLE Emirates ID Number: 123456",
                "Date of Birth: 12/05/1990 Sex: F",
                "Passport No. 0001234AB",
            ),
            {
                "full_name": "NORA MAE RIVER",
                "passport_number": "0001234AB",
                "nationality": "EXAMPLE",
                "sex": "F",
            },
        ),
        (
            (
                "Passport Number: 0001234AB",
                "Surname: RIVER",
                "Father / Husband Name: RAY GREEN",
                "Nationality: EXAMPLE",
                "Date of Expiry: 05 SEP 2032 Tracking Number: 000999",
            ),
            {
                "parent_or_spouse_name": "RAY GREEN",
                "surname": "RIVER",
                "expiry_date": date(2032, 9, 5),
            },
        ),
        (
            (
                "Country Code: UTO Passport Number: 0001234AB",
                "Given Name: NORA",
                "Nationality: EXAMPLE Personal No. 991122",
                "Date of Birth: 12 MAY 1990 Previous Passport No. XX000000",
                "Date of Expiry: 05 SEP 2032 Holder's Signature",
            ),
            {
                "passport_number": "0001234AB",
                "nationality": "EXAMPLE",
                "date_of_birth": date(1990, 5, 12),
                "expiry_date": date(2032, 9, 5),
            },
        ),
        (
            (
                "Full Name: NORA RIVER",
                "Date of Birth: 12 MAY 1990",
                "Nationality: EXAMPLE Sex: F",
                "Place of Birth: COVE",
                "Date of Issue: 05 SEP 2022 Date of Expiry: 05 SEP 2032",
            ),
            {
                "full_name": "NORA RIVER",
                "place_of_birth": "COVE",
                "issue_date": date(2022, 9, 5),
                "expiry_date": date(2032, 9, 5),
            },
        ),
    ],
)
def test_neighboring_columns_stay_separate(lines, expected):
    r = DocumentScanner().scan(page("PASSPORT", *lines))
    assert r.document_type == "passport"
    for k, v in expected.items():
        assert r.fields[k] and r.fields[k].value == v, k
    assert r.fields.get("surname") is None or "full_name" not in expected
    assert ReviewSession(r).review([]).checks == r.checks


def test_damaged_lower_line_starting_with_p_does_not_count_as_another_person():
    second = "P" + SECOND[1:10] + "?" + SECOND[11:]
    r = DocumentScanner().scan(page("PASSPORT", FIRST, second))
    assert r.fields["mrz_line_2"].raw == second
    assert r.fields["passport_number"] is None
    assert next(c for c in r.checks if c.id == "mrz_format").outcome == "fail"


def test_unlabelled_full_dates_need_unique_checked_support_and_cannot_self_confirm():
    r = DocumentScanner().scan(page("PASSPORT", "12.05.1990", "05.09.2032", FIRST, SECOND))
    assert r.fields["date_of_birth"].value == date(1990, 5, 12)
    assert r.fields["expiry_date"].value == date(2032, 9, 5)
    assert "passport_date_linked_by_mrz" in r.warnings
    assert next(c for c in r.checks if c.id == "compare_date_of_birth").outcome == "unknown"
    assert ReviewSession(r).review([]).checks == r.checks
    for dates, second in [
        (("12.05.1990", "12.05.1890"), SECOND),
        (("12.05.1990",), SECOND[:-1] + "0"),
        (("12 MAY 90",), SECOND),
    ]:
        doc = DocumentScanner().scan(page("PASSPORT", *dates, FIRST, second))
        assert doc.fields["date_of_birth"].value is None
    disputed = DocumentScanner().scan(
        page("PASSPORT", "Date of birth: 13 MAY 1990", "12.05.1990", FIRST, SECOND)
    )
    assert disputed.fields["date_of_birth"].value == date(1990, 5, 13)
    assert next(c for c in disputed.checks if c.id == "compare_date_of_birth").outcome == "fail"


def test_translated_caption_is_only_one_identity_signal():
    s = DocumentScanner()
    for title in ["PASSPORT", "PASAPORTE"]:
        assert s.scan(page(title, "Surname / Apellidos / Nom")).document_type == "unknown"
    assert (
        s.scan(page("INVOICE", "Passport processing", "Amount due: 100")).document_type == "invoice"
    )


def test_misaligned_date_columns_and_middle_name():
    class Engine:
        name = "stub"
        version = "1"

        def recognize(self, image, *, single_line=False):
            return [
                Word("PASSPORT", (10, 5, 250, 30), 1),
                Word("Surname: RIVER", (10, 52, 300, 80), 1),
                Word("Middle name: FROST", (10, 100, 340, 130), 1),
                Word("Date of issue", (500, 200, 760, 222), 1),
                Word("Date of expiry", (870, 200, 1090, 222), 1),
                Word("05/09/2022", (490, 230, 655, 253), 1),
                Word("05/09/2032", (745, 230, 910, 253), 1),
                Word(FIRST, (30, 650, 1100, 690), 1),
                Word(SECOND, (30, 710, 1100, 750), 1),
            ]

    result = DocumentScanner(ocr=Engine()).scan(image_sample(), rotation=0)
    assert result.fields["issue_date"].value == date(2022, 9, 5)
    assert result.fields["expiry_date"].value == date(2032, 9, 5)
    assert result.fields["middle_name"].value == "FROST"


@pytest.mark.parametrize(
    "raw", ["12 MAI/JUN 1990", "12 MAYHEM 1990", "12 MAY/MAI 90", "31 FÉVR 2024"]
)
def test_ambiguous_month_and_century(raw):
    assert printed_date(raw) is None


@pytest.mark.parametrize(
    "nationality,birth,number,raw",
    [
        ("الجنسية", "تاريخ الميلاد", "رقم الجواز", "١٢/٠٥/١٩٩٠"),
        ("قومیت", "تاریخ پیدائش", "پاسپورٹ نمبر", "۱۲/۰۵/۱۹۹۰"),
        ("জাতীয়তা", "জন্ম তারিখ", "পাসপোর্ট নম্বর", "১২/০৫/১৯৯০"),
    ],
)
def test_bilingual_text_layer_preserves_raw_digits(nationality, birth, number, raw):
    # Test the caption reader independently of OCR script coverage.
    from documind_extract.extract.classify import passport_evidence
    from documind_extract.extract.passport.visual import visible
    from documind_extract.ingest.geometry import Token
    from documind_extract.schemas import Span

    captions = [
        f"Nationality / {nationality}: EXAMPLE",
        f"{birth}: {raw}",
        f"{number} / Passport Number: A1234567",
    ]
    assert passport_evidence("PASSPORT\n" + "\n".join(captions))
    layout = []
    for i, caption in enumerate(captions):
        box = (0.1, 0.1 * i, 0.7, 0.1 * i + 0.05)
        layout.append([Token(Span(raw=caption, page=1, bbox=box, source="native"), box)])
    values = visible(layout)
    assert values["date_of_birth"].raw == raw
    assert values["date_of_birth"].value == date(1990, 5, 12)
    assert values["passport_number"].value == "A1234567"
    assert values["nationality"].value == "EXAMPLE"
