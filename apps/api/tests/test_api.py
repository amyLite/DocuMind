"""HTTP contract, stateless edits and private worker lifecycle."""

import asyncio
import os
import time
from io import BytesIO
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image
from reportlab.pdfgen.canvas import Canvas

from apps.api import main, workers
from documind_extract import DocumentScanner, ScanResult


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(workers, "ROOT", tmp_path / "jobs")
    with TestClient(main.app, base_url="http://127.0.0.1:8000") as client:
        yield client
    assert list(workers.ROOT.iterdir()) == []


def send(client, data, **options):
    return client.post("/v1/scan", files={"file": ("../../private.pdf", data)}, data=options)


def test_health_origin_and_privacy(client):
    response = client.get("/health/live")
    assert response.json() == {"status": "ok"} and response.headers["cache-control"] == "no-store"
    ready = client.get("/health/ready")
    assert (
        ready.json()["native"] and ready.headers["x-request-id"] != response.headers["x-request-id"]
    )
    assert str(main.ROOT) not in ready.text
    for header in (
        {"Host": "untrusted.example"},
        {"Origin": "https://untrusted.example"},
        {"Origin": "http://127.0.0.1:9876"},
        {"Sec-Fetch-Site": "cross-site"},
    ):
        response = client.get("/health/live", headers=header)
        assert response.status_code == 403 and "access-control-allow-origin" not in response.headers
    assert client.get("/demo/anything").status_code == 404


@pytest.mark.parametrize("name", ["paid", "binding", "conflict"])
def test_sdk_and_http_agree(client, name):
    src = client.get("/demo/" + name).content
    expected = DocumentScanner().scan(src, locale="en-GB")
    response = send(client, src, document_type="invoice", locale="en-GB")
    assert response.status_code == 200
    actual = ScanResult.model_validate_json(response.content)
    assert actual.model_dump(exclude={"timings_ms"}) == expected.model_dump(exclude={"timings_ms"})
    assert "private.pdf" not in response.text


def test_no_document_or_error_reflection(client):
    assert send(client, b"secret-text").status_code == 415
    assert send(client, b"%PDF- broken").status_code == 422
    assert send(client, b"%PDF-123", locale="abc").status_code == 422
    data = BytesIO()
    pdf = Canvas(data, encrypt="example")
    pdf.drawString(25, 25, "Invoice")
    pdf.save()
    assert send(client, data.getvalue()).status_code == 422
    assert client.post("/v1/scan", files=[("file", b"a"), ("file", b"b")]).status_code == 422
    bad = client.post("/v1/validate", json={"result": "sensitive text", "edits": []})
    assert bad.status_code == 422 and "sensitive" not in bad.text


def test_incompatible_worker_result_is_private_and_actionable(client, monkeypatch):
    class OlderResult:
        @staticmethod
        def model_validate_json(output):
            return ScanResult.model_validate_json(b'{"new_field":"sensitive text"}')

    monkeypatch.setattr(workers, "ScanResult", OlderResult)
    response = send(client, client.get("/demo/paid").content)
    assert response.status_code == 503
    assert "Restart" in response.json()["detail"]
    assert "sensitive text" not in response.text


def test_limits(client, monkeypatch):
    monkeypatch.setattr(main, "MAX_REVIEW", 100)
    assert client.post("/v1/validate", json={"a": "0" * 110}).status_code == 413
    data = BytesIO()
    pdf = Canvas(data)
    for _ in range(11):
        pdf.drawString(25, 25, "Invoice")
        pdf.showPage()
    pdf.save()
    assert send(client, data.getvalue()).status_code == 413
    monkeypatch.setattr(main, "MAX_BYTES", 32)
    for size in (33, 69000):
        assert send(client, b"x" * size).status_code == 413
    monkeypatch.setattr(workers, "TIMEOUT", 0.001)
    assert send(client, b"%PDF-").status_code == 504
    monkeypatch.setattr(workers, "TIMEOUT", 60)
    monkeypatch.setattr(workers, "MAX_RSS", 1)
    assert send(client, b"%PDF-").status_code == 413


def test_worker_saturation_and_missing_engine(client, monkeypatch):
    lock = main.app.state.slot
    asyncio.run(lock.acquire())
    try:
        assert send(client, b"%PDF-").status_code == 429
    finally:
        lock.release()
    monkeypatch.setattr(main.app.state, "ocr", False)
    assert send(client, (main.SAMPLES / "rotated.png").read_bytes()).status_code == 503


def test_ocr_image_limit_and_parity(client):
    if not main.app.state.ocr:
        pytest.skip("Requires optional RapidOCR")
    data = BytesIO()
    Image.new("1", (4001, 4000)).save(data, format="PNG")
    assert send(client, data.getvalue()).status_code == 413
    src = (main.SAMPLES / "rotated.png").read_bytes()
    result = send(client, src).json()
    assert result["pages"][0]["method"] == "ocr"
    assert result["fields"]["total"]["value"] == "252.00"


def test_disconnection_and_abandoned_directory_cleanup(client):
    old = workers.ROOT / "job-old"
    old.mkdir()
    (old / "temporary").write_text("discard")
    when = time.time() - 100
    os.utime(old, (when, when))
    workers.prepare()
    assert not old.exists()
    request = AsyncMock()
    request.app.state.kinds = {"invoice"}
    request.is_disconnected.return_value = True
    with pytest.raises(HTTPException) as exc:
        asyncio.run(workers.scan(request, b"%PDF-", "invoice", "", False))
    assert exc.value.status_code == 499


def test_validate_never_trusts_previous_checks_or_edits(client):
    original = send(client, client.get("/demo/conflict").content).json()
    original["checks"] = [{"id": "invoice_sum", "outcome": "pass"}]

    def validate(*edits):
        return client.post("/v1/validate", json={"result": original, "edits": edits})

    failed = validate().json()["checks"][0]
    assert failed["outcome"] == "fail"
    assert failed["calculation"]["expected"] == "1050.00"
    failed["calculation"]["expected"] = "9999.00"
    original["checks"] = [failed]
    assert validate().json()["checks"][0]["calculation"]["expected"] == "1050.00"
    result = validate({"field": "total", "value": "1050.00"}).json()
    assert result["status"] == "review" and result["checks"][0]["outcome"] == "pass"
    assert result["corrections"][0]["before"] == "1850.00"
    assert "invoice_sum_mismatch" not in result["review_reasons"]
    for edit in (
        {"field": "total", "value": "1,50"},
        {"field": "total", "value": "NaN"},
        {"field": "issue_date", "value": "2026-16-01"},
        {"field": "bogus", "value": "1"},
        {"field": "amount", "row": 13, "value": "1"},
    ):
        assert validate(edit).status_code == 422
    assert validate(*[{"field": "total", "value": "1"}] * 257).status_code == 422
    original["fields"]["total"]["value"] = "1E+900000"
    assert validate().status_code == 422


@pytest.mark.parametrize("mode", ["auto", "bank_statement"])
def test_statement_review(client, mode):
    source = client.get("/demo/statement").content
    response = send(client, source, document_type=mode)
    assert response.status_code == 200
    original = response.json()
    assert "123456789012" not in response.text
    assert original["document_type"] == "bank_statement"
    expected = DocumentScanner().scan(source)
    assert original["transactions"] == expected.model_dump(mode="json")["transactions"]
    edits = [{"field": "amount", "row": 1, "value": "-60.00"}]
    reviewed = client.post("/v1/validate", json={"result": original, "edits": edits}).json()
    assert reviewed["transactions"][1]["amount"] == "-60.00"
    assert reviewed["corrections"][0]["before"] == "-62.75"
    assert "transaction_2_balance_mismatch" in reviewed["review_reasons"]
    assert "closing_balance_mismatch" in reviewed["review_reasons"]
    assert not reviewed["line_items"]
    assert send(client, source, document_type="invoice").status_code == 422


def test_approximate_label_sdk_cli_http_parity(client, tmp_path, capsys):
    import json

    from documind_extract.cli import main as cli

    stream = BytesIO()
    pdf = Canvas(stream)
    for i, text in enumerate(["Invoice", "Currency: AED", "Tax 0.00", "Invoice totai 40.00"]):
        pdf.drawString(35, 720 - i * 25, text)
    pdf.save()
    data = stream.getvalue()
    path = tmp_path / "test.pdf"
    path.write_bytes(data)
    assert cli(["scan", str(path)]) == 0
    command = json.loads(capsys.readouterr().out)
    sdk = DocumentScanner().scan(data).model_dump(mode="json")
    http = send(client, data).json()
    assert "approximate_total_label" in sdk["warnings"]
    for result in (command, sdk, http):
        result.pop("timings_ms")
    assert http == sdk == command


def test_consolidated_coverage_recalculated_from_evidence(client):
    from benchmarks.layout_samples import consolidated
    from benchmarks.layouts import FINDINGS

    scan = send(client, consolidated()).json()
    assert scan["coverage"]["checked_rows"] == 8
    assert len(scan["tables"]) == 6
    assert {c["id"] for c in scan["checks"] if c["outcome"] == "fail"} == set(FINDINGS)
    scan["checks"] = []
    scan["coverage"]["checked_rows"] = 0
    response = client.post("/v1/validate", json={"result": scan, "edits": []})
    assert response.status_code == 200
    result = response.json()
    assert result["coverage"]["checked_rows"] == 8
    assert {c["id"] for c in result["checks"] if c["outcome"] == "fail"} == set(FINDINGS)


def test_ai_opt_in_stays_idle_for_supported_shipments(client):
    from benchmarks.shipment_samples import shipment_invoice

    data = shipment_invoice()
    assert send(client, data, ai="remote").status_code == 422
    response = send(client, data, ai="auto", document_type="invoice", locale="en-US")
    assert response.status_code == 200
    result = ScanResult.model_validate_json(response.content)
    assert "local_ai" not in result.timings_ms
    assert [c.id for c in result.checks if c.outcome == "fail"] == ["item_2_storage_charge"]


def test_billing_evidence_survives_stateless_review(client):
    from benchmarks.billing_samples import invoice

    result = send(client, invoice()).json()
    assert len(result["links"]) == 11
    response = client.post(
        "/v1/validate",
        json={"result": result, "edits": [{"row": 0, "field": "freight", "value": "220.00"}]},
    )
    assert response.status_code == 200
    calculations = {c["id"]: c["calculation"] for c in response.json()["checks"]}
    assert calculations["corrected_payable"]["expected"] == "700.00"
    assert calculations["item_1_amount__sum"]["expected"] == "329.00"


def test_ai_preview_only_reports_actionable_questions(client):
    from benchmarks.layout_samples import grid

    data = grid(
        ("Work narrative", "Qty", "Rate", "Extended billing"),
        (("Valve", "2", "10.00", "20.00"), ("Bolt", "5", "20.00", "100.00")),
    )
    for pdf, flag in ((data, "1"), (client.get("/demo/conflict").content, "0")):
        response = client.post(
            "/v1/scan", files={"file": ("example.pdf", pdf)}, headers={"X-DocuMind-AI-Preview": "1"}
        )
        assert response.status_code == 200
        assert response.headers["X-DocuMind-AI-Eligible"] == flag
        assert "local_ai" not in response.json()["timings_ms"]


def test_opt_in_stream_preserves_json_and_preliminary_results(client, monkeypatch):
    import json

    from benchmarks.unseen_samples import invoice

    # Exercise the actual isolation boundary with deterministic model timing.
    # A machine with missing or cold weights must run the same contract test.
    start = asyncio.create_subprocess_exec
    delay = 0

    async def worker(python, isolated, script, *args, **kwargs):
        setup = (
            "import sys, runpy, time; from documind_extract import interpret; "
            f"interpret.choose=lambda *_: time.sleep({delay}) or ('A','local_ai_unverified'); "
            "sys.argv=sys.argv[1:]; runpy.run_path(sys.argv[0],run_name='__main__')"
        )
        return await start(python, isolated, "-c", setup, script, *args, **kwargs)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", worker)

    def stream(pdf):
        response = client.post(
            "/v1/scan",
            files={"file": ("invoice.pdf", pdf)},
            data={"ai": "auto"},
            headers={"Accept": "application/x-ndjson"},
        )
        assert response.headers["content-type"].startswith("application/x-ndjson")
        return [json.loads(line) for line in response.iter_lines()]

    doc = invoice("consulting")
    events = stream(doc)
    assert [e["phase"] for e in events] == ["done"]
    assert events[0]["scan"]["checks"] == send(client, doc, ai="auto").json()["checks"]
    events = stream(invoice("printing", heading=("Line extension", "Job", "Per copy", "Copies")))
    assert [e["phase"] for e in events] == ["pending", "done"]
    assert not events[0]["scan"]["line_items"] and "local_ai" in events[1]["scan"]["timings_ms"]
    assert len(events[1]["scan"]["line_items"]) == 3
    assert stream(b"%PDF- broken")[0]["phase"] == "error"
    delay = 2
    monkeypatch.setattr(workers, "INTERACTIVE_SECONDS", 0.05)
    events = stream(invoice("printing", heading=("Line extension", "Job", "Per copy", "Copies")))
    assert [e["phase"] for e in events] == ["pending", "timeout"]
    assert events[0]["scan"]["coverage"]["gaps"]
    assert stream(doc)[0]["phase"] == "done"


def test_passport_review_and_private_failures(client):
    from benchmarks.passport_samples import passport

    data = passport(number="0001234AC")
    assert "passport" in client.get("/health/ready").json()["document_types"]
    for mode in ("auto", "passport"):
        response = send(client, data, document_type=mode, ai="auto")
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        result = response.json()
        assert result["document_type"] == "passport"
        assert "local_ai" not in result["timings_ms"]
        assert (
            next(c for c in result["checks"] if c["id"] == "compare_passport_number")["outcome"]
            == "fail"
        )
        corrected = client.post(
            "/v1/validate",
            json={"result": result, "edits": [{"field": "passport_number", "value": "0001234AB"}]},
        )
        assert corrected.status_code == 200
        assert (
            next(c for c in corrected.json()["checks"] if c["id"] == "compare_passport_number")[
                "outcome"
            ]
            == "pass"
        )
        bad = client.post(
            "/v1/validate",
            json={"result": result, "edits": [{"field": "mrz_line_1", "value": "PRIVATE"}]},
        )
        assert bad.status_code == 422 and "PRIVATE" not in bad.text and "0001234" not in bad.text
    wrong = send(client, data, document_type="invoice")
    assert wrong.status_code == 422 and "conflicts" in wrong.text and "0001234" not in wrong.text
    assert send(client, passport(repeat=True)).status_code == 422


def test_server_enforces_allowed_types_in_worker(tmp_path, monkeypatch):
    from benchmarks.passport_samples import passport

    monkeypatch.setattr(workers, "ROOT", tmp_path / "workers")
    monkeypatch.setenv("DOCUMIND_DOCUMENT_TYPES", "passport")
    with TestClient(main.app, base_url="http://127.0.0.1:8000") as restricted:
        assert restricted.get("/health/ready").json()["document_types"] == ["passport"]
        invoice = (main.SAMPLES / "clean.pdf").read_bytes()
        assert restricted.get("/demo/statement").status_code == 404
        for kind in ("invoice", "auto"):
            error = send(restricted, invoice, document_type=kind)
            assert error.status_code == 422 and "disabled" in error.text
        assert send(restricted, passport()).json()["document_type"] == "passport"
        invoice_result = DocumentScanner().scan(invoice)
        assert (
            restricted.post(
                "/v1/validate", json={"result": invoice_result.model_dump(mode="json"), "edits": []}
            ).status_code
            == 422
        )
    assert not list(workers.ROOT.iterdir())
