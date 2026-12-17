"""Scan the synthetic invoice by default, or pass a path to a local PDF."""

import argparse
from pathlib import Path

from documind import DocumentScanner, DocuMindError


def main() -> None:
    sample = Path(__file__).resolve().parents[1] / "tests/fixtures/synthetic/clean.pdf"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", nargs="?", type=Path, default=sample)
    parser.add_argument("--locale", choices=["en-US", "en-GB"])
    args = parser.parse_args()
    if not args.pdf.is_file():
        parser.error("PDF not found. From the project root, use a path like examples/invoice.pdf")
    try:
        result = DocumentScanner().scan(args.pdf, document_type="invoice", locale=args.locale)
    except DocuMindError as exc:
        parser.error(str(exc))
    print(result.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
