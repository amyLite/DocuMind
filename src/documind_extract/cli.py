"""Command-line interface to the local SDK."""

import argparse
import sys
from collections.abc import Sequence
from importlib.metadata import version
from pathlib import Path

from .errors import DocuMindError
from .scanner import DocumentScanner
from .schemas import DOCUMENT_TYPES


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="documind",
        description="Read invoices, bank statements and passport identity pages locally.",
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {version('documind-extract')}"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    scan = commands.add_parser("scan", help="Read a PDF, PNG or JPEG and print a JSON result.")
    scan.add_argument("document", type=Path)
    scan.add_argument("--type", choices=("auto", *DOCUMENT_TYPES), default="auto")
    scan.add_argument(
        "--ai",
        choices=("off", "auto"),
        default="off",
        help="Use installed local Qwen for unclear table columns and billing terms.",
    )
    scan.add_argument("--locale", choices=("en-US", "en-GB"), help="Resolve ambiguous dates.")
    scan.add_argument(
        "--ocr", choices=("rapidocr", "tesseract", "paddle"), help="Offline OCR engine."
    )
    scan.add_argument("--model-dir", type=Path, help="Directory containing verified OCR assets.")
    scan.add_argument(
        "--rotation", type=int, choices=(0, 90, 180, 270), help="Clockwise OCR rotation."
    )
    args = parser.parse_args(argv)
    if not args.ocr and (args.model_dir or args.rotation is not None):
        scan.error("--model-dir and --rotation require --ocr")
    try:
        result = DocumentScanner(ai=args.ai, ocr=args.ocr, model_dir=args.model_dir).scan(
            args.document, document_type=args.type, locale=args.locale, rotation=args.rotation
        )
    except DocuMindError as exc:
        print(f"documind: {exc}", file=sys.stderr)
        return 1
    print(result.model_dump_json(indent=2))
    return 0
