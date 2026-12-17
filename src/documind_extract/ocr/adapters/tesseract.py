"""Use an installed Tesseract via stdin/stdout, without temporary image files."""

import re
import shutil
import subprocess
from io import BytesIO
from pathlib import Path

from PIL import Image

from ...errors import EngineUnavailableError
from ..base import Word
from ..models import verify


class Tesseract:
    name = "tesseract"

    def __init__(self, directory: Path | None = None) -> None:
        binary = shutil.which("tesseract")
        if not binary:
            raise EngineUnavailableError("Install Tesseract 5 with eng and osd traineddata")
        self.binary = binary
        self.version = self._run(["--version"]).splitlines()[0]
        if not self.version.startswith("tesseract 5."):
            raise EngineUnavailableError("Tesseract 5 is required")
        if directory is None and Path("models/tesseract").is_dir():
            directory = Path("models/tesseract")
        if directory is None:
            match = re.search(r'"([^"]+)"', self._run(["--list-langs"]))
            if not match:
                raise EngineUnavailableError("Specify a local Tesseract tessdata directory")
            directory = Path(match[1])
        verify(self.name, directory)
        self.directory = directory

    def _run(self, args: list[str], data: bytes = b"", *, optional: bool = False) -> str:
        try:
            proc = subprocess.run([self.binary, *args], input=data, capture_output=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            raise EngineUnavailableError("Tesseract failed to start or timed out") from None
        if proc.returncode:
            if optional:
                return ""
            raise EngineUnavailableError("Local Tesseract recognition failed")
        return proc.stdout.decode("utf-8", errors="replace")

    def _image(self, image: Image.Image, args: list[str], *, optional: bool = False) -> str:
        data = BytesIO()
        image.save(data, format="PNG", compress_level=1)
        return self._run(
            ["stdin", "stdout", "--tessdata-dir", str(self.directory), *args],
            data.getvalue(),
            optional=optional,
        )

    def orientation(self, image: Image.Image) -> int:
        output = self._image(
            image, ["--psm", "0", "-l", "osd", "-c", "min_characters_to_try=25"], optional=True
        )
        match = re.search(r"Rotate: (0|90|180|270)\b", output)
        return int(match[1]) if match else 0

    def recognize(self, image: Image.Image, *, single_line: bool = False) -> list[Word]:
        output = self._image(
            image,
            ["-l", "eng", "--psm", "7" if single_line else "6", "-c", "tessedit_create_tsv=1"],
        )
        words = []
        for line in output.splitlines()[1:]:
            parts = line.split("\t", 11)
            if len(parts) != 12 or parts[0] != "5" or not parts[11].strip():
                continue
            x, y, w, h = map(int, parts[6:10])
            words.append(Word(parts[11].strip(), (x, y, x + w, y + h), float(parts[10]) / 100))
        return words
