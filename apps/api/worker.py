"""Single-use scanner process. stdin and stdout are private parent pipes."""

import logging
import os
import sys

from documind_extract import (
    DocumentLimitError,
    DocumentScanner,
    DocumentTypeDisabledError,
    DocumentTypeMismatchError,
    EngineUnavailableError,
    InvalidDocumentError,
    MultipleDocumentsError,
)


def main() -> int:
    logging.disable(logging.CRITICAL)
    stream = sys.argv[4:] == ["stream"]

    def preview(scan):
        sys.stdout.buffer.write(scan.model_dump_json().encode() + b"\n")
        sys.stdout.buffer.flush()

    kinds = os.environ.get("DOCUMIND_DOCUMENT_TYPES")
    scanner = DocumentScanner(
        allowed_document_types=kinds.split(",") if kinds is not None else None,
        ai="auto" if stream else sys.argv[4] if len(sys.argv) > 4 else "off",
        ocr="rapidocr" if sys.argv[3] == "ocr" else None,
    )
    try:
        result = scanner.scan(
            sys.stdin.buffer.read(),
            document_type=sys.argv[1],
            locale=sys.argv[2] or None,
            _preview=preview if stream else None,
        )
    except DocumentLimitError:
        return 13
    except DocumentTypeMismatchError:
        return 23
    except DocumentTypeDisabledError:
        return 24
    except MultipleDocumentsError:
        return 25
    except InvalidDocumentError:
        return 22
    except EngineUnavailableError:
        return 53
    # An already-running server can still invoke the previous worker interface.
    exclude = {"storage_proposal"} if len(sys.argv) == 4 else set()
    sys.stdout.buffer.write(result.model_dump_json(exclude=exclude).encode())
    return 0


if __name__ == "__main__":
    sys.exit(main())
