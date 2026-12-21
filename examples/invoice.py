"""Scan the synthetic invoice by default, or pass a local PDF, PNG or JPEG."""

import argparse
from pathlib import Path

from documind_extract import DocumentScanner, DocuMindError


def main() -> None:
    sample = Path(__file__).resolve().parents[1] / "tests/fixtures/synthetic/clean.pdf"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("document", nargs="?", type=Path, default=sample)
    parser.add_argument(
        "--ai",
        choices=("off", "auto"),
        default="off",
        help="Use installed local Qwen for unclear table columns and billing terms.",
    )
    parser.add_argument("--locale", choices=["en-US", "en-GB"])
    parser.add_argument("--ocr", choices=["rapidocr", "tesseract", "paddle"])
    parser.add_argument("--model-dir", type=Path)
    parser.add_argument("--rotation", type=int, choices=[0, 90, 180, 270])
    args = parser.parse_args()
    if not args.document.is_file():
        parser.error("File not found. From the project root, use a path like examples/invoice.pdf")
    try:
        scanner = DocumentScanner(ai=args.ai, ocr=args.ocr, model_dir=args.model_dir)
        result = scanner.scan(
            args.document, document_type="invoice", locale=args.locale, rotation=args.rotation
        )
    except DocuMindError as exc:
        parser.error(str(exc))
    print(result.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
