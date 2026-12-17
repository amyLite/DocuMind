"""Local OCR adapters return boxes in pixels of the supplied image."""

from dataclasses import dataclass
from typing import Protocol

from PIL import Image

from ..schemas import Coordinates


@dataclass(frozen=True)
class Word:
    text: str
    box: Coordinates
    score: float


class OcrEngine(Protocol):
    name: str
    version: str

    def recognize(self, image: Image.Image, *, single_line: bool = False) -> list[Word]: ...
