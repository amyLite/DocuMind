"""Run with python -I in a clean environment containing only the installed core."""

import json
import platform
import subprocess
import sys
from decimal import Decimal
from importlib.metadata import version
from importlib.util import find_spec
from pathlib import Path


def offline(event, args):
    if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto"}:
        raise RuntimeError("Unexpected network access from the installed SDK")


sys.addaudithook(offline)
import documind_extract  # noqa: E402
from documind_extract import DocumentScanner, Edit, ScanResult, review_document  # noqa: E402
from documind_extract.extract.passport.mrz import parse  # noqa: E402

fixtures = Path(__file__).resolve().parent / "fixtures/synthetic"
assert Path(documind_extract.__file__).resolve().is_relative_to(Path(sys.prefix).resolve())
cli = Path(sys.executable).with_name("documind")
assert subprocess.check_output([cli, "--version"], text=True).strip() == (
    "documind " + version("documind-extract")
)
for module in (
    "documind",
    "fastapi",
    "uvicorn",
    "rapidocr",
    "onnxruntime",
    "paddle",
    "pytesseract",
    "pytest",
    "reportlab",
    "llama_cpp",
):
    assert find_spec(module) is None, module
assert ScanResult.model_json_schema(mode="serialization")
assert DocumentScanner(allowed_document_types=["passport"]).allowed_document_types == {"passport"}
assert all(
    check.outcome == "pass"
    for check in parse(
        "P<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<<<<<<<<<",
        "L898902C36UTO7408122F1204159ZE184226B<<<<<10",
    ).checks
)
manifest = Path(documind_extract.__file__).parent / "ocr/manifest.json"
assert json.loads(manifest.read_bytes())["rapidocr"]["files"]
scanner = DocumentScanner()
invoice = scanner.scan(fixtures / "conflict.pdf")
for command in ([cli], [sys.executable, "-I", "-m", "documind_extract"]):
    output = subprocess.check_output([*command, "scan", fixtures / "conflict.pdf"], cwd=sys.prefix)
    parsed = ScanResult.model_validate_json(output)
    assert parsed.checks == invoice.checks and parsed.fields == invoice.fields
assert invoice.status == "review" and "invoice_sum_mismatch" in invoice.review_reasons
assert invoice.fields["total"].value == Decimal("1850.00")
assert invoice.checks[0].calculation.expected == "1050.00"
assert review_document(invoice, [Edit(field="total", value="1050.00")]).checks[0].outcome == "pass"
statement = scanner.scan(fixtures / "statement_reverse.pdf")
assert statement.status == "review" and statement.document_type == "bank_statement"
assert all(c.outcome == "pass" for c in statement.checks)
assert [t["amount"].value for t in statement.transactions] == [
    Decimal("25"),
    Decimal("-25.50"),
    Decimal("-100"),
]
assert "123456789012" not in statement.model_dump_json()
assert ScanResult.model_validate_json(statement.model_dump_json()) == statement
gap = scanner.scan(fixtures / "statement_gap.pdf")
assert gap.status == "review" and "closing_balance_mismatch" in gap.review_reasons
print(
    platform.system(),
    platform.machine(),
    platform.python_version(),
    "documind-extract",
    version("documind-extract"),
    "offline smoke passed",
)
