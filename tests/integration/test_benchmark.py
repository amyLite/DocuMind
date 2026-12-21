import json
from collections import Counter
from dataclasses import replace
from decimal import Decimal

import pdfplumber
import pytest

from benchmarks.manifest import load_manifest
from benchmarks.metrics import score, summarize
from benchmarks.run import benchmark, percentiles
from documind_extract import DocumentScanner, Field, InvalidDocumentError


def test_corpus_integrity() -> None:
    cases = load_manifest()
    assert len(cases) == len({case.id for case in cases}) == 20
    assert sorted(Counter(case.layout for case in cases).values()) == [2] * 10
    assert Counter(case.split for case in cases) == {"development": 12, "calibration": 4, "test": 4}
    assert sum(len(case.rows) for case in cases) == 28
    assert {case.quality for case in cases} == {"clean", "faint", "skewed"}
    for case in cases:
        with pdfplumber.open(case.path) as pdf:
            assert len(pdf.pages) == case.pages
            # Allow the skewed samples' columns to differ by up to eight points vertically.
            text = " ".join(page.extract_text(y_tolerance=10) for page in pdf.pages).replace(
                ",", ""
            )
            # Verify printed content independently of the SDK, including repeated rows.
            for key in ("invoice_id", "supplier", "total", "currency", "subtotal", "tax"):
                assert case.fields[key] in text
            for description, amount in case.rows:
                pos = text.index(description)
                text = text[pos + len(description) :]
                pos = text.index(str(amount))
                text = text[pos + len(str(amount)) :]


def test_wrong_annotation_lowers_score() -> None:
    case = next(c for c in load_manifest() if c.id == "clean")
    result = DocumentScanner().scan(case.path)
    altered = replace(case, fields={**case.fields, "total": "252.01"})
    baseline = summarize([score(case, result)])
    degraded = summarize([score(altered, result)])
    assert baseline["critical_fields"]["accuracy"] == 1
    assert degraded["critical_fields"]["accuracy"] == 0.8
    assert degraded["all_fields"]["accuracy"] < baseline["all_fields"]["accuracy"]
    assert degraded["by_field"]["total"]["correct"] == 0


def test_report_counts_documents_once_and_times_every_pass() -> None:
    cases = load_manifest()
    report = benchmark(cases, passes=2)
    json.dumps(report, allow_nan=False)
    assert report["summary"]["documents"] == 20
    assert report["summary"]["critical_fields"]["expected"] == 100
    assert report["summary"]["outcomes"]["review"] == 20
    assert report["summary"]["accepted_error_rate"] is None
    assert report["inconsistent_cases"] == []
    assert report["latency_ms"]["document"]["count"] == 40
    assert len(report["measurements"]) == 40
    for sample in report["measurements"]:
        stages = sample["stages_ms"]
        assert set(stages) == {
            "read",
            "native",
            "layout",
            "match",
            "extract",
            "validate",
            "link",
            "total",
        }
        assert min(stages.values()) >= 0
        assert sum(v for k, v in stages.items() if k != "total") <= stages["total"] + 1e-6
    assert percentiles([2, 9, 1, 8]) == {"count": 4, "p50": 2, "p95": 9}
    assert percentiles([])["p95"] is None


@pytest.mark.parametrize(
    ("exception", "outcome"), [(InvalidDocumentError, "rejected"), (RuntimeError, "failed")]
)
def test_bad_scans_stay_in_denominator(monkeypatch, exception, outcome) -> None:
    def broken(*args, **kwargs):
        raise exception("sensitive details")

    monkeypatch.setattr(DocumentScanner, "scan", broken)
    report = benchmark(load_manifest()[:1], passes=1)
    assert report["summary"]["outcomes"][outcome] == 1
    assert report["summary"]["critical_fields"] == {"expected": 5, "correct": 0, "accuracy": 0}
    assert "sensitive details" not in json.dumps(report)


def test_row_scoring_preserves_position_duplicates_and_signs() -> None:
    case = next(c for c in load_manifest() if c.id == "proofs")
    result = DocumentScanner().scan(case.path)
    evidence = dict(page=1, bbox=(0.1, 0.2, 0.4, 0.3), source="native")
    row = {
        "description": Field(raw="Proof", value="Proof", **evidence),
        "amount": Field(kind="money", raw="10.00", value=Decimal("10.00"), **evidence),
    }
    negative = {
        **row,
        "amount": Field(kind="money", raw="-10.00", value=Decimal("-10.00"), **evidence),
    }

    def metrics(*rows):
        actual = result.model_copy(update={"line_items": rows})
        return summarize([score(case, actual)])["rows"]

    assert metrics()["precision"] is None
    assert metrics()["recall"] == 0
    assert metrics(row)["recall"] == 0.5
    assert metrics(row, row)["whole_table"]["accuracy"] == 1
    assert metrics(row, row, row)["precision"] == pytest.approx(2 / 3)
    assert metrics(row, row, row)["whole_table"]["accuracy"] == 0
    assert metrics(row, negative)["amount"]["accuracy"] == 0.5
    assert metrics(row, negative)["sign"]["accuracy"] == 0.5
    case = replace(case, rows=(("Proof", Decimal("-10.00")), ("Proof", Decimal("10.00"))))
    assert metrics(row, negative)["correct"] == 0
    assert metrics(negative, row)["correct"] == 2
