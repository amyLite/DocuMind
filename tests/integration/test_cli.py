"""Exercise the terminal API with SDK dependencies only."""

import json
from pathlib import Path

import pytest

from documind_extract.cli import main

SAMPLES = Path(__file__).parents[1] / "fixtures" / "synthetic"


@pytest.mark.parametrize(
    ("file", "kind"), [("conflict.pdf", "invoice"), ("statement.pdf", "bank_statement")]
)
def test_cli_json(file, kind, capsys):
    assert main(["scan", str(SAMPLES / file), "--type", kind, "--locale", "en-US"]) == 0
    captured = capsys.readouterr()
    result = json.loads(captured.out)
    assert result["status"] == "review" and result["document_type"] == kind
    assert not captured.err
    if kind == "invoice":
        assert "invoice_sum_mismatch" in result["review_reasons"]


def test_cli_no_partial_json_on_failure(tmp_path, capsys):
    assert main(["scan", str(tmp_path / "missing.pdf")]) == 1
    captured = capsys.readouterr()
    assert not captured.out and "Could not read" in captured.err
    with pytest.raises(SystemExit) as failure:
        main(["scan", "document.pdf", "--rotation", "90"])
    assert failure.value.code == 2
    assert "require --ocr" in capsys.readouterr().err
