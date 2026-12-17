"""The preview cannot silently drift to new data or promote an uncalibrated group."""

import json
from dataclasses import replace
from decimal import Decimal

import pytest

from benchmarks import frozen
from benchmarks.metrics import summarize
from benchmarks.release import ACCOUNT, Sample, measure, statement_score, statements
from documind_extract import DocumentScanner


def test_evaluation_lock_rejects_drift(tmp_path, monkeypatch):
    cases = frozen.verify()
    assert len(frozen.inputs(cases)) == 30
    lock = json.loads(frozen.LOCK.read_text())
    lock["files"]["benchmarks/rows.csv"] = "0" * 64
    alternate = tmp_path / "altered.json"
    alternate.write_text(json.dumps(lock))
    monkeypatch.setattr(frozen, "LOCK", alternate)
    with pytest.raises(ValueError, match="Frozen evaluation inputs changed"):
        frozen.verify()


def test_every_frozen_document_requires_review():
    scanner = DocumentScanner()
    invoices = [Sample(c.id, c.path.read_bytes(), c.pages, c) for c in frozen.verify()]
    for sample in invoices + statements():
        score, timing = measure(scanner, sample)
        assert timing["review_verified"], sample.name
        assert score.status == "review"


def test_statement_scoring_counts_repeated_rows_signs_and_failures():
    sample = statements()[0]
    result = DocumentScanner().scan(sample.data)
    baseline = statement_score(sample.name, result, "review", None)
    assert baseline.correct_rows == 3
    first, *others = result.transactions
    changed = {**first, "amount": first["amount"].model_copy(update={"value": Decimal("62.75")})}
    altered = result.model_copy(update={"transactions": (changed, *others)})
    wrong = statement_score(sample.name, altered, "review", None)
    assert wrong.correct_rows == wrong.amounts == wrong.signs == 2
    missing = statement_score(sample.name, None, "failed", "RuntimeError")
    summary = summarize([baseline, missing], ACCOUNT)
    assert summary["all_fields"]["accuracy"] == 0.5
    assert summary["rows"]["recall"] == 0.5
    assert summary["accepted_error_rate"] is None
    assert summary["outcomes"]["failed"] == 1
    assert (
        summarize(
            [replace(wrong, status="accepted", fields=dict.fromkeys(ACCOUNT, False))], ACCOUNT
        )["accepted_errors"]
        == 1
    )


def test_release_rejects_accidental_acceptance_or_lost_mismatch(monkeypatch):
    scanner = DocumentScanner()
    gap = statements()[-1]
    result = scanner.scan(gap.data)
    for updates in ({"status": "accepted"}, {"review_reasons": ("uncalibrated_policy",)}):
        monkeypatch.setattr(
            scanner,
            "scan",
            lambda *args, changes=updates, **kwargs: result.model_copy(update=changes),
        )
        _, timing = measure(scanner, gap)
        assert not timing["review_verified"]
