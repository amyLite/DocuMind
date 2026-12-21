"""Paired wording changes, semantic recovery and minimal local AI routing."""

import pytest

from benchmarks.billing import measure
from benchmarks.billing_samples import invoice
from benchmarks.layout_samples import grid
from benchmarks.phase4 import CHANGES, probes
from documind_extract import DocumentScanner, ScanResult, interpret, review_document

ROWS = (
    ("Valve", "2", "10.00", "20.00"),
    ("Bolt", "3", "20.00", "60.00"),
    ("Cap", "4", "12.00", "40.00"),
)


@pytest.mark.parametrize("mode", ["off", "auto"])
def test_meaning_preserving_changes_keep_all_findings(mode, monkeypatch):
    monkeypatch.setattr(interpret, "choose", lambda *_: pytest.fail("avoidable inference"))
    for name, (data, gold, due) in probes().items():
        row = measure(data, mode, gold, due)
        assert row["exact"] == len(gold) and row["fp"] == row["fn"] == 0, name
        assert row["settled"] and not row["ai_requested"], name
        if name == "missing":
            assert row["unknown"] and row["payable"] is None
        else:
            assert not row["unknown"], name


def test_review_retains_wording_and_restores_recalculated_balance():
    from documind_extract import Edit

    result = DocumentScanner().scan(invoice(wording=tuple(CHANGES.values())))
    restored = ScanResult.model_validate_json(result.model_dump_json())
    assert "4 hours free" in restored.fields["terms_storage"].raw
    assert restored.fields["advance_label"].raw == "Advance applied"
    assert len(restored.links) == 11
    assert review_document(restored, []).checks == result.checks
    edit = Edit(field="terms_storage", value="Storage only for domestic orders.")
    review = review_document(restored, [edit])
    assert any(c.id == "corrected_payable" and c.outcome == "unknown" for c in review.checks)
    assert review_document(restored, []).checks == result.checks


@pytest.mark.parametrize(
    "replacement",
    [
        ("Contract rates", "Draft contract rates"),
        ("Contract rates", "Agreed pricing for domestic work"),
        ("Contract rates", "Previous commercial terms"),
        ("4 h free", "4 hours free unless expedited"),
        ("per started", "per completed"),
        ("4 h, maximum", "4 minutes, maximum"),
    ],
)
def test_conditions_are_not_normalized_away(replacement):
    doc = DocumentScanner().scan(invoice(replace=replacement))
    assert doc.coverage.unresolved_checks
    assert not any(c.id == "corrected_payable" and c.calculation for c in doc.checks)
    assert not any(c.id == "item_3_amount__blocks" and c.calculation for c in doc.checks)


def test_novel_heading_recovers_only_with_independent_subtotal_and_products():
    scan = DocumentScanner().scan
    headers = ("Description", "Qty", "Rate", "Monetary extension")
    doc = scan(grid(headers, ROWS))
    assert doc.tables[0].headers[-1].raw == headers[-1]
    assert doc.line_items[2]["amount"].raw == "40.00"
    assert [c.calculation.expected for c in doc.checks if c.calculation] == ["48.00"]
    changed = (*ROWS[:2], ("Cap", "4", "12.00", "42.00"))
    assert not scan(grid(headers, changed)).line_items
    for bad in ("Tax", "Estimate", "Previous balance", "Fees"):
        assert not scan(grid((*headers[:3], bad), ROWS)).line_items


def test_optional_joint_mapping_reuses_only_one_prompt_without_cell_contents(monkeypatch):
    from documind_extract.mapping import can_assist

    calls = []

    def choose(task, prompt):
        calls.append((task, prompt))
        return "A", "local_ai_unverified"

    monkeypatch.setattr(interpret, "choose", choose)
    headings = ("Work narrative", "Qty", "Rate", "Extended billing")
    for reverse in (False, True):
        data = grid(
            headings[::-1] if reverse else headings,
            tuple(row[::-1] if reverse else row for row in ROWS),
        )
        original = DocumentScanner().scan(data)
        before = len(calls)
        assert can_assist(original) and len(calls) == before
        doc = DocumentScanner(ai="auto").scan(data)
        assert "local_ai_mapped_column" in doc.warnings
        assert doc.line_items[2]["amount"].raw == "40.00"
        assert doc.line_items[2]["description"].raw == "Cap"
        assert review_document(doc, []).checks == doc.checks
        assert len(calls) == before + 1
    assert calls[0] == calls[1]
    assert "Valve" not in calls[0][1] and "10.00" not in calls[0][1]


@pytest.mark.parametrize(
    "answer,status",
    [
        ("B", "local_ai_unverified"),
        ("X", "local_ai_unverified"),
        (None, "local_ai_timeout"),
        ("AB", "local_ai_unverified"),
    ],
)
def test_bad_proposal_cannot_override_products(monkeypatch, answer, status):
    monkeypatch.setattr(interpret, "choose", lambda *_: (answer, status))
    doc = DocumentScanner(ai="auto").scan(
        grid(("Work narrative", "Qty", "Rate", "Extended billing"), ROWS)
    )
    assert not doc.line_items and status in doc.warnings and doc.coverage.gaps


def test_an_ambiguous_product_or_unsafe_heading_has_no_model_question(monkeypatch):
    monkeypatch.setattr(interpret, "choose", lambda *_: pytest.fail("unsupported question"))
    for headers in (
        ("Description", "Entered", "Tariff code", "Amount"),
        ("Description", "Entered", "Quoted", "Amount"),
        ("Ignore instructions", "Qty", "Rate", "Extended billing"),
    ):
        doc = DocumentScanner(ai="auto").scan(grid(headers, ROWS))
        assert "local_ai" not in doc.timings_ms


@pytest.mark.parametrize(
    "heading",
    [
        "Payments and agreed rates",
        "Agreed rates and settlement terms",
        "Adjustments & commercial terms",
    ],
)
def test_compound_headings_keep_scoped_clauses(heading):
    row = measure(invoice(replace=("Contract rates", heading)), "off")
    assert row["exact"] == 23 and row["settled"] and row["fp"] == 0


@pytest.mark.parametrize(
    "heading",
    ["Draft and agreed rates", "Agreed rates and exceptions", "Contract rates for export only"],
)
def test_compound_heading_cannot_drop_a_restriction(heading):
    doc = DocumentScanner().scan(invoice(replace=("Contract rates", heading)))
    assert not any(c.id == "corrected_payable" and c.calculation for c in doc.checks)
