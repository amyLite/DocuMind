"""End-to-end clean, contradictory and unsupported documents."""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from benchmarks.layout_samples import consolidated, grid
from benchmarks.layouts import EXAMPLES, FINDINGS
from documind_extract import DocumentScanner, Edit, ScanResult, review_document


@pytest.mark.parametrize("right", [False, True])
def test_consolidated_schedules(right):
    r = DocumentScanner().scan(consolidated(right=right))
    assert len(r.tables) == 6 and len(r.links) == 6
    assert [t.role for t in r.tables[:2]] == ["summary", "reference"]
    assert r.tables[1].rows[0][1].raw == "321-55501001"
    assert r.line_items[5]["air_waybill"].raw == "32155501001"
    link = next(link for link in r.links if link.source.table == 4 and link.source.row == 1)
    assert link.target.table == 1 and link.target.row == 0
    assert r.fields["invoice_id"].value == "AB-00031" and r.fields["currency"].value == "AED"
    assert r.fields["amount_paid"].raw == "-1000.00" and r.fields["amount_paid"].value == 1000
    assert r.coverage.checked_rows == r.coverage.charge_rows == 8 and not r.coverage.gaps
    assert {
        c.id: (c.calculation.expected, c.calculation.difference) for c in r.checks if c.calculation
    } == FINDINGS
    assert all(c.outcome != "unknown" for c in r.checks)
    assert r.status == "review"
    copy = ScanResult.model_validate_json(r.model_dump_json())
    assert copy == r and review_document(copy, []).checks == r.checks
    assert review_document(copy, []).coverage == r.coverage
    updated = review_document(r, [Edit(field="handling", row=2, value="100.00")])
    assert next(c for c in updated.checks if c.id == "item_3_handling").outcome == "pass"
    assert (
        next(c for c in updated.checks if c.id == "item_3_components").calculation.expected
        == "155.00"
    )
    assert r.line_items[2]["handling"].value == 115
    fixed = DocumentScanner().scan(consolidated(right=right, clean=True))
    assert all(c.outcome == "pass" for c in fixed.checks)
    assert not fixed.coverage.gaps and fixed.fields["balance_due"].value == 5000


def test_summary_and_advance_follow_reviewed_amounts():
    result = DocumentScanner().scan(consolidated(clean=True))
    edited = review_document(
        result,
        [
            Edit(field="page_3_subtotal", value="5601.00"),
            Edit(field="amount_paid", value="1001.00"),
        ],
    )
    failures = {c.id: c.calculation.expected for c in edited.checks if c.calculation}
    assert failures == {
        "page_3_subtotal": "5600.00",
        "schedule_20_amount": "5601.00",
        "advance_receipt": "1000.00",
        "payment_balance": "4999.00",
    }


@pytest.mark.parametrize(
    "options,rule",
    [
        (dict(ambiguous=True), "item_1_freight_terms"),
        (dict(other_currency=True), "item_3_handling"),
        (dict(missing_cap=True), "item_4_storage"),
    ],
)
def test_missing_or_ambiguous_evidence_abstains(options, rule):
    r = DocumentScanner().scan(consolidated(**options))
    check = next(c for c in r.checks if c.id == rule)
    assert check.outcome == "unknown" and check.calculation is None
    assert r.coverage.gaps and r.coverage.unresolved_checks > 0
    if options.get("ambiguous"):
        assert not r.links
    if options.get("other_currency"):
        assert not any(c.id.startswith("item_") and c.outcome == "fail" for c in r.checks)


@pytest.mark.parametrize("example", EXAMPLES)
def test_generic_table_preserves_unnormalized_evidence(example):
    headings, rows = EXAMPLES[example]
    result = DocumentScanner().scan(grid(headings, rows))
    (table,) = result.tables
    assert tuple(h.raw for h in table.headers) == headings
    assert tuple(tuple(c.raw for c in row) for row in table.rows) == rows
    assert all(c.page == 1 and c.source == "native" for row in table.rows for c in row)
    if example == "unknown":
        assert result.coverage.unclassified_tables == 1 and result.coverage.gaps
        assert not result.line_items
    else:
        assert len(result.line_items) == 2
        assert sum(row["amount"].value for row in result.line_items) == Decimal("120")
    assert not any(c.outcome == "fail" for c in result.checks)


def test_invalid_link_or_cell_source_rejected():
    result = DocumentScanner().scan(consolidated())
    for update in ("outside", "ragged", "source"):
        data = result.model_dump(mode="json")
        if update == "outside":
            data["links"][0]["target"]["row"] = 1000
        elif update == "ragged":
            data["tables"][0]["rows"][0].pop()
        else:
            data["tables"][0]["headers"][0]["source"] = "ocr"
        import json

        with pytest.raises(ValidationError):
            ScanResult.model_validate_json(json.dumps(data))


def test_unrecognized_restriction_cannot_authorize_a_charge():
    scan = DocumentScanner().scan(consolidated())
    for scope in (
        "Schedule to PO-77 / Applies to all chilled shipments / Amounts in AED",
        "Schedule to PO-77 / Applies to all shipments / Amounts in AED except weekends",
        "Schedule to PO-78 / Applies to all shipments / Amounts in AED",
    ):
        review = review_document(scan, [Edit(field="rate_scope", value=scope)])
        check = next(c for c in review.checks if c.id == "item_3_handling")
        assert check.outcome == "unknown" and check.calculation is None and review.coverage.gaps


def test_fixed_rule_limit_is_shared_across_rows():
    scan = DocumentScanner().scan(consolidated(clean=True))
    # Add another occurrence of the same service after its four hours have been used.
    repeated = scan.model_copy(update={"line_items": (*scan.line_items, scan.line_items[4])})
    review = review_document(repeated, [])
    check = next(c for c in review.checks if c.id == "item_8_billable_limit")
    assert check.calculation.expected == "0.00"


def test_local_experiment_never_overrides_known_terms_or_uses_a_document():
    from benchmarks.interpret import CASES, evaluate

    calls = []

    def abstain(phrase):
        calls.append(phrase)
        return "D"

    assert evaluate(abstain)["false_assignments"] == 0
    assert len(calls) == 9 and set(calls) <= set(s for s, _ in CASES)


def test_partial_summary_cannot_suggest_an_invoice_total():
    scan = DocumentScanner().scan(consolidated())
    summary = scan.tables[0]
    partial = summary.model_copy(update={"rows": summary.rows[:-1]})
    incomplete = scan.model_copy(
        update={
            "tables": (partial, *scan.tables[1:]),
            "fields": {k: v for k, v in scan.fields.items() if k != "schedule_50_amount"},
        }
    )
    review = review_document(incomplete, [])
    check = next(c for c in review.checks if c.id == "invoice_sum")
    assert check.outcome == "unknown" and check.calculation is None and review.coverage.gaps


def test_scanned_consolidated_invoice():
    pytest.importorskip("rapidocr")
    pytest.importorskip("onnxruntime")
    from io import BytesIO

    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen.canvas import Canvas

    from documind_extract.ingest.render import render

    data = consolidated()
    out = BytesIO()
    pdf = Canvas(out, pagesize=(800, 820), invariant=True)
    for page in range(1, 7):
        pdf.drawImage(ImageReader(render(data, page)), 0, 0, width=800, height=820)
        pdf.showPage()
    pdf.save()
    scan = DocumentScanner(ocr="rapidocr").scan(out.getvalue())
    assert len(scan.tables[0].rows) == 4 and not scan.coverage.gaps
    assert all(p.method == "ocr" for p in scan.pages)
    assert {
        c.id: (c.calculation.expected, c.calculation.difference)
        for c in scan.checks
        if c.calculation
    } == FINDINGS


@pytest.mark.parametrize("invoice", ["clean", "conflict", "paid", "sample", "delivery", "stools"])
def test_metadata_pairs_do_not_turn_into_unclassified_tables(invoice):
    from pathlib import Path

    path = Path(__file__).parents[1] / "fixtures" / "synthetic" / f"{invoice}.pdf"
    result = DocumentScanner().scan(path)
    assert not result.coverage.unclassified_tables
    assert all(table.role == "charges" for table in result.tables)
