"""Single-use scanner process. stdin and stdout are private parent pipes."""

import logging
import sys

from documind_extract import (
    DocumentLimitError,
    DocumentScanner,
    EngineUnavailableError,
    InvalidDocumentError,
)


def main() -> int:
    logging.disable(logging.CRITICAL)
    scanner = DocumentScanner(ocr="rapidocr" if sys.argv[3] == "ocr" else None)
    try:
        result = scanner.scan(
            sys.stdin.buffer.read(), document_type=sys.argv[1], locale=sys.argv[2] or None
        )
    except DocumentLimitError:
        return 13
    except InvalidDocumentError:
        return 22
    except EngineUnavailableError:
        return 53
    sys.stdout.buffer.write(result.model_dump_json().encode())
    return 0


if __name__ == "__main__":
    sys.exit(main())
