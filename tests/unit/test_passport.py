"""Fixed TD3 vectors. ICAO 9303 parts 3 and 4 (8th edition, consolidated PDFs)."""

import pytest

from documind_extract.extract.passport.mrz import parse

FIRST = "P<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<<<<<<<<<"
SECOND = "L898902C36UTO7408122F1204159ZE184226B<<<<<10"


def results(reading):
    return {c.id: c.outcome for c in reading.checks}


def test_published_example_and_positions():
    reading = parse(FIRST, SECOND)
    assert not reading.warnings
    assert set(results(reading).values()) == {"pass"}
    assert reading.parts["given_names"].value == "ANNA MARIA"
    assert reading.parts["surname"].value == "ERIKSSON"
    assert reading.parts["passport_number"].value == "L898902C3"
    assert reading.parts["date_of_birth"].value is None
    for key, expected in (
        ("surname", "ERIKSSON"),
        ("given_names", "ANNA<MARIA"),
        ("date_of_birth", "740812"),
        ("expiry_date", "120415"),
    ):
        part = reading.parts[key]
        assert (FIRST, SECOND)[part.line - 1][part.start : part.end] == expected


@pytest.mark.parametrize(
    "index,check",
    [
        (9, "passport_number"),
        (19, "date_of_birth"),
        (27, "expiry_date"),
        (42, "optional"),
        (43, "composite"),
    ],
)
def test_corrupted_digits(index, check):
    row = SECOND[:index] + str((int(SECOND[index]) + 1) % 10) + SECOND[index + 1 :]
    checks = results(parse(FIRST, row))
    assert checks["mrz_" + check] == "fail" and checks["mrz_composite"] == "fail"


def test_incomplete_and_unsupported_lines():
    for missing in ("", SECOND[:-1], "1" * 45, "C" * 30):
        reading = parse(FIRST, missing)
        assert "passport_number" not in reading.parts
        assert results(reading)["mrz_composite"] == "unknown"
    assert not parse("V" + FIRST[1:], "").parts
    assert (
        results(parse(FIRST, SECOND[:13] + "990230" + SECOND[19:]))["calendar_date_of_birth"]
        == "fail"
    )
    assert (
        results(parse(FIRST, SECOND[:13] + "99<<<<" + SECOND[19:]))["calendar_date_of_birth"]
        == "unknown"
    )


def test_single_name_truncation_extended_and_optional_number():
    reading = parse(
        "P<UTOLANE".ljust(44, "<"), "AB1234567<" + SECOND[10:28] + "8904".ljust(14, "<") + "<0"
    )
    assert reading.parts["passport_number"].value == "AB1234567890"
    assert results(reading)["mrz_passport_number"] == "pass"
    assert "given_names" not in reading.parts
    assert "mrz_name_may_be_truncated" in parse(FIRST[:-1] + "A", SECOND).warnings
    assert "mrz_optional" not in results(parse(FIRST, SECOND[:28] + "<" * 15 + "0"))


def test_uncertain_country_does_not_change_number_or_earn_full_format_credit():
    reading = parse(FIRST, SECOND.replace("UTO", "UT0"))
    assert "nationality" not in reading.parts
    assert results(reading)["mrz_format"] == "fail"
    assert results(reading)["mrz_passport_number"] == "pass"
    assert results(reading)["mrz_composite"] == "pass"


def test_nationality_retry_needs_independent_corroboration():
    line = SECOND.replace("UTO", "UT0")
    for printed in ("", "USA"):
        disputed = parse(FIRST, line, reread="UTO", printed=printed)
        assert results(disputed)["mrz_format"] == "fail" and "nationality" not in disputed.parts
    agreed = parse(FIRST, line, reread="UTO", printed="UTO")
    assert agreed.parts["nationality"].value == "UTO"
    assert "mrz_nationality_recovered" in agreed.warnings
    assert results(agreed)["mrz_format"] == "pass"
    assert (
        results(parse(FIRST, line[:-1] + "5", reread="UTO", printed="UTO"))["mrz_composite"]
        == "fail"
    )
