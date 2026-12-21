from decimal import Decimal

from benchmarks.billing import score
from benchmarks.billing_gold import ISSUES


def test_one_to_one_scoring():
    assert len(ISSUES) == 23
    assert sum(x.printed > x.expected for x in ISSUES) == 17
    assert score(ISSUES, ISSUES[:-1])["fn"] == 1
    assert score(ISSUES, (*ISSUES, ISSUES[0]))["fp"] == 1
    assert score(ISSUES, (*ISSUES[:-1], ISSUES[-1]._replace(expected=Decimal(0))))["exact"] == 22


def test_fields_links_and_collisions():
    from benchmarks.billing_samples import invoice
    from documind_extract import DocumentScanner, ScanResult

    for alt in (False, True):
        s = DocumentScanner().scan(invoice(alternate=alt))
        assert len(s.links) == 11
        assert all(s.tables[link.target.table].role == "reference" for link in s.links)
        assert len(s.line_items) == 16
        for key, value in dict(
            invoice_id="QA-830",
            currency="USD",
            issue_date="2026-02-17",
            due_date="2026-03-17",
            subtotal="822.00",
            total="822.00",
            services_carried="345.00",
            amount_paid="20.00",
            balance_due="804.00",
        ).items():
            assert str(s.fields[key].value) == value
        assert ScanResult.model_validate_json(s.model_dump_json()) == s
        assert all(r["screening"].kind == "money" for r in s.line_items if "screening" in r)
    conflict = DocumentScanner().scan(invoice(collision=True))
    assert len(conflict.links) == 4
    assert not DocumentScanner().scan(invoice(omit="register")).links


def test_settlement_and_independent_truth():
    from benchmarks.billing import measure
    from benchmarks.billing_samples import invoice

    for data in (invoice(), invoice(alternate=True)):
        result = measure(data, "off")
        assert result["tp"] == result["exact"] == 23 and result["fp"] == result["fn"] == 0
        assert result["payable"] == "700.00" and not result["unknown"]
    clean = measure(invoice(clean=True), "off", ())
    assert not clean["fp"] and clean["settled"]
    missing = measure(invoice(missing=True), "off", (ISSUES[-3], ISSUES[-1]), None)
    assert missing["tp"] == 2 and missing["fp"] == 0 and missing["unknown"] and missing["settled"]


def test_draft_reset_recomputes_dependents_without_altering_original():
    from benchmarks.billing_samples import invoice
    from documind_extract import DocumentScanner, ScanResult
    from documind_extract.review import Edit, review_document

    original = DocumentScanner().scan(invoice())
    loaded = ScanResult.model_validate_json(original.model_dump_json())
    review = review_document(loaded, [Edit(row=0, field="freight", value="220.00")])
    assert original == loaded and review_document(loaded, []).checks == original.checks
    corrections = {c.id: c.calculation for c in review.checks if c.calculation}
    assert "item_1_freight__tier" not in corrections
    assert corrections["item_1_amount__sum"].expected == "329.00"
    assert corrections["corrected_payable"].difference == "-104.00"
    assert corrections["balance_due__balance"].difference == "-2.00"
    for opts in (dict(omit="services"), dict(omit="journal"), dict(omit="matrix")):
        s = DocumentScanner().scan(invoice(**opts))
        assert any(c.id == "corrected_payable" and c.outcome == "unknown" for c in s.checks)


def test_dated_clause_with_unambiguous_locale_and_conditional_continuation():
    from io import BytesIO

    from reportlab.pdfgen.canvas import Canvas

    from documind_extract import DocumentScanner
    from documind_extract.validate import numbered

    def native(qualifier):
        pdf = BytesIO()
        canvas = Canvas(pdf, pagesize=(900, 800), invariant=True)
        for i, line in enumerate(
            (
                "Invoice number: SH-882",
                "Supplier: Example Rentals",
                "Issue date: 04/05/2025",
                "Currency: USD",
                "Invoice total: 50.00",
            )
        ):
            canvas.drawString(40, 740 - i * 45, line)
        canvas.showPage()
        for i, line in enumerate(
            (
                "Contract rates",
                "Effective 04/01/2025 through 04/30/2025 / All rates in USD",
                "1. Handling",
                "Charge 6 per accepted piece.",
                "2. Advance",
                "Receipt P-19 confirms 20.00 paid on 04/02/2025. Apply the full amount to SH-882.",
                qualifier,
            )
        ):
            canvas.drawString(40, 745 - i * 46, line)
        canvas.save()
        return pdf.getvalue()

    s = DocumentScanner().scan(native(""))
    assert s.fields["issue_date"].value.isoformat() == "2025-04-05"
    assert numbered.active(s.fields, "USD")
    assert numbered.rates(s.fields)["handling"] == "6 per accepted piece"
    assert numbered.advance(s.fields) == Decimal(20)
    assert not numbered.advance(
        DocumentScanner().scan(native("Unless the deposit was refunded.")).fields
    )
    assert not numbered.active(DocumentScanner().scan(native(""), locale="en-GB").fields, "USD")
