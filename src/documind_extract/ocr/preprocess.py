"""Keep inverse geometry for rotated and deskewed images."""

import math
from dataclasses import dataclass

from PIL import Image, ImageOps

from ..schemas import Coordinates
from .base import OcrEngine


def skew_angle(image: Image.Image) -> float:
    """Use long, nearly horizontal text baselines only when they agree."""
    try:
        import cv2
        import numpy as np
    except ImportError:
        return 0.0
    small = image.convert("L")
    small.thumbnail((1200, 1200))
    mask = cv2.threshold(np.asarray(small), 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1]
    joined = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((2, 12), np.uint8))
    contours = cv2.findContours(joined, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
    angles = []
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        if w < 60 or w < h * 3 or h < 6 or w > small.width * 0.8:
            continue
        angle = (cv2.minAreaRect(contour)[2] + 45) % 90 - 45
        if abs(angle) <= 7:
            angles.append(angle)
    if len(angles) < 4:
        return 0.0
    median = float(np.median(angles))
    if abs(median) < 0.5 or sum(abs(a - median) < 0.6 for a in angles) < len(angles) * 0.6:
        return 0.0
    return median


@dataclass(frozen=True)
class Transform:
    original: tuple[int, int]
    processed: tuple[int, int]
    angle: float
    region: Coordinates = (0.0, 0.0, 1.0, 1.0)

    def inverse(self, box: Coordinates) -> Coordinates:
        """Map the four corners back to the original, then normalize and clip."""
        w, h = self.original
        pw, ph = self.processed
        angle = math.radians(self.angle)
        cos, sin = math.cos(angle), math.sin(angle)
        points = [
            (
                (cos * (x - pw / 2) - sin * (y - ph / 2)) / w + 0.5,
                (sin * (x - pw / 2) + cos * (y - ph / 2)) / h + 0.5,
            )
            for x in (box[0], box[2])
            for y in (box[1], box[3])
        ]
        xs, ys = zip(*points, strict=True)
        x, y, right, bottom = self.region
        return (
            x + (right - x) * max(0, min(xs)),
            y + (bottom - y) * max(0, min(ys)),
            x + (right - x) * min(1, max(xs)),
            y + (bottom - y) * min(1, max(ys)),
        )


def rotate(image: Image.Image, angle: float) -> Image.Image:
    if not angle:
        return image
    # Conservative upper bound before Pillow expands the canvas.
    from ..ingest.render import check_size

    rad = math.radians(angle)
    c, s = abs(math.cos(rad)), abs(math.sin(rad))
    w, h = image.size
    if angle % 90:
        check_size(math.ceil(w * c + h * s) + 2, math.ceil(w * s + h * c) + 2)
    return image.rotate(angle, expand=True, resample=Image.Resampling.BICUBIC, fillcolor="white")


def enhance_faint(image: Image.Image) -> Image.Image:
    """Restore faint monochrome print without thresholding signs or smoothing digits."""
    gray = image.convert("L")
    low, high = gray.getextrema()
    if isinstance(low, tuple) or isinstance(high, tuple):
        return image
    if low >= 150 and 5 <= high - low < 75:
        return ImageOps.autocontrast(gray).convert("RGB")
    return image


def prepare(
    image: Image.Image, engine: OcrEngine, rotation: int | None
) -> tuple[Image.Image, Transform]:
    image = enhance_faint(image)
    if rotation is None:
        detect = getattr(engine, "orientation", None)
        rotation = detect(image) if detect else 0
    upright = rotate(image, -rotation)
    angle = skew_angle(upright)
    corrected = rotate(upright, angle)
    return corrected, Transform(image.size, corrected.size, angle - rotation)
