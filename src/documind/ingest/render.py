"""Bounded raster input and PDFium rendering. Never allocate a full high-DPI retry page."""

import math
from io import BytesIO
from threading import Lock

import pypdfium2 as pdfium  # type: ignore[import-untyped]
from PIL import Image, ImageOps

from ..errors import DocumentLimitError, InvalidDocumentError
from ..schemas import Coordinates

MAX_PIXELS = 16_000_000
_PDFIUM = Lock()


def check_size(width: int, height: int) -> None:
    if min(width, height) <= 0:
        raise InvalidDocumentError("Invalid page dimensions")
    if width * height > MAX_PIXELS:
        raise DocumentLimitError("Image exceeds the 16 megapixel limit")


def render(
    data: bytes, number: int, crop: Coordinates | None = None, *, dpi: int = 200
) -> Image.Image:
    """Read a 200 dpi page or a padded 400 dpi region in original page coordinates."""
    x0, y0, x1, y1 = crop or (0.0, 0.0, 1.0, 1.0)
    if not data.startswith(b"%PDF-"):
        try:
            with Image.open(BytesIO(data), formats=("PNG", "JPEG")) as source:
                check_size(*source.size)
                if getattr(source, "n_frames", 1) != 1:
                    raise InvalidDocumentError("Multi-frame images are unsupported")
                image = ImageOps.exif_transpose(source).convert("RGB")
                if crop:
                    w, h = image.size
                    image = image.crop((x0 * w, y0 * h, x1 * w, y1 * h))
                    size = (image.width * 2, image.height * 2)
                    check_size(*size)
                    image = image.resize(size, Image.Resampling.LANCZOS)
                return image
        except Image.DecompressionBombError:
            raise DocumentLimitError("Image exceeds the pixel limit") from None
        except (OSError, ValueError, SyntaxError):
            raise InvalidDocumentError("Cannot decode PNG or JPEG") from None

    scale = dpi / 72
    with _PDFIUM:
        try:
            with pdfium.PdfDocument(data) as doc:
                page = doc[number - 1]
                width, height = page.get_size()
                check_size(
                    math.ceil(width * (x1 - x0) * scale), math.ceil(height * (y1 - y0) * scale)
                )
                margins = (x0 * width, (1 - y1) * height, (1 - x1) * width, y0 * height)
                bitmap = page.render(scale=scale, crop=margins)
                try:
                    raster: Image.Image = bitmap.to_pil().convert("RGB")
                    return raster
                finally:
                    bitmap.close()
        except (pdfium.PdfiumError, ValueError, IndexError, OverflowError):
            raise InvalidDocumentError("Could not render PDF page") from None
