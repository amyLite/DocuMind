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


def rapidocr_ready() -> bool:
    """Check the optional local engine and assets without loading a model."""
    from importlib.util import find_spec

    from .models import verify

    spec = find_spec("rapidocr")
    if not spec or not spec.origin or not find_spec("onnxruntime"):
        return False
    try:
        verify("rapidocr", Path(spec.origin).parent / "models")
    except (EngineUnavailableError, OSError):
        return False
    return True
