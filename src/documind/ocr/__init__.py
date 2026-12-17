"""OCR runtimes load only when a page needs one."""

from importlib.metadata import PackageNotFoundError
from pathlib import Path

from ..errors import EngineUnavailableError
from .base import OcrEngine


def load_engine(name: str, directory: Path | None = None) -> OcrEngine:
    try:
        if name == "tesseract":
            from .adapters.tesseract import Tesseract

            return Tesseract(directory)
        if name in ("rapidocr", "paddle"):
            from .adapters.rapid import Rapid

            return Rapid(name, directory)
    except (ImportError, PackageNotFoundError, OSError):
        extra = "ocr" if name == "rapidocr" else name
        raise EngineUnavailableError(
            f"Install the {name} runtime with pip install '.[{extra}]' and verify model assets"
        ) from None
    raise ValueError(f"Unknown OCR engine: {name}")
