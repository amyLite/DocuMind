from decimal import Decimal
from pathlib import Path

import pytest

from documind import DocumentScanner, Edit, review_invoice

SAMPLES = Path(__file__).parents[1] / "fixtures/synthetic"


def test_edit_line_then_restore_keeps_original_evidence():
    original = DocumentScanner().scan(SAMPLES / "binding.pdf")
    raw = original.model_dump_json()
    result = review_invoice(original, [Edit(field="amount", row=0, value="-10.00")])
    assert result.line_items[0]["amount"] == "-10.00"
    assert "items_sum_mismatch" in result.review_reasons
    assert result.corrections[0].before == "25.00"
    assert original.model_dump_json() == raw
    assert original.line_items[0]["amount"].value == Decimal("25")
    assert "items_sum_mismatch" not in review_invoice(original, []).review_reasons


def test_fill_missing_without_fabricating_boxes():
    result = DocumentScanner().scan(SAMPLES / "clean.pdf")
    result.fields["total"] = None
    edit = Edit(field="total", value="252.00")
    reviewed = review_invoice(result, [edit])
    assert reviewed.checks[0].outcome == "pass"
    assert reviewed.corrections[0].before is None and result.fields["total"] is None
    assert reviewed.status == "review" and "uncalibrated_policy" in reviewed.review_reasons
    with pytest.raises(ValueError):
        review_invoice(result, [edit, edit])
