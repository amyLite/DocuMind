"""Scan the synthetic bank statement by default, or pass a local PDF, PNG or JPEG."""

import argparse
from pathlib import Path

from documind_extract import DocumentScanner, DocuMindError


def main() -> None:
    sample = Path(__file__).resolve().parents[1] / "tests/fixtures/synthetic/statement.pdf"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("document", nargs="?", type=Path, default=sample)
    parser.add_argument("--locale", choices=["en-US", "en-GB"])
    parser.add_argument("--ocr", choices=["rapidocr", "tesseract", "paddle"])
    parser.add_argument("--model-dir", type=Path)
    parser.add_argument("--rotation", type=int, choices=[0, 90, 180, 270])
    args = parser.parse_args()
    if not args.document.is_file():
        parser.error(
            "File not found. From the project root, use a path like examples/statement.pdf"
        )
    try:
        scanner = DocumentScanner(ocr=args.ocr, model_dir=args.model_dir)
        result = scanner.scan(
            args.document,
            document_type="bank_statement",
            locale=args.locale,
            rotation=args.rotation,
        )
    except DocuMindError as exc:
        parser.error(str(exc))
    print(result.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
