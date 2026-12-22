"""Explicit local model paths prevent RapidOCR's automatic asset downloads."""

from importlib.metadata import version
from pathlib import Path
from typing import Any

from PIL import Image

from ...errors import EngineUnavailableError
from ..base import Word
from ..models import verify


class Rapid:
    def __init__(self, name: str, directory: Path | None = None) -> None:
        import rapidocr
        from rapidocr import EngineType, LangRec, ModelType, OCRVersion, RapidOCR

        self.name = name
        runtime = "paddlepaddle" if name == "paddle" else "onnxruntime"
        self.version = f"rapidocr {version('rapidocr')} / {runtime} {version(runtime)}"
        params: dict[str, Any] = {
            "Global.use_cls": False,
            "Global.log_level": "error",
            "EngineConfig.onnxruntime.intra_op_num_threads": 2,
            "EngineConfig.onnxruntime.inter_op_num_threads": 1,
            "EngineConfig.paddle.cpu_math_library_num_threads": 2,
            "Det.limit_type": "max",
            "Det.limit_side_len": 1280,
        }
        if name == "paddle":
            directory = directory or Path("models/paddle")
            verify(name, directory)
            for stage in ("Det", "Rec"):
                params[f"{stage}.engine_type"] = EngineType.PADDLE
                params[f"{stage}.model_type"] = ModelType.MOBILE
                params[f"{stage}.ocr_version"] = OCRVersion.PPOCRV5
                params[f"{stage}.model_dir"] = str(directory / stage.lower())
            params["Rec.lang_type"] = LangRec.EN
            params["Rec.rec_keys_path"] = str(directory / "rec/ppocrv5_en_dict.txt")
        else:
            import onnxruntime

            onnxruntime.disable_telemetry_events()
            directory = directory or Path(rapidocr.__file__).parent / "models"
            verify(name, directory)
            params["Cls.model_path"] = str(directory / "ch_ppocr_mobile_v2.0_cls_mobile.onnx")
            for stage in ("Det", "Rec"):
                params[f"{stage}.model_path"] = str(
                    directory / f"PP-OCRv6_{stage.lower()}_small.onnx"
                )
        self.engine = RapidOCR(params=params)

    def orientation(self, image: Image.Image) -> int:
        """Vote on orientation using long text strips and the bundled ONNX classifier."""
        if self.name != "rapidocr":
            return 0
        import cv2
        import numpy as np

        small = image.convert("L")
        small.thumbnail((1200, 1200))
        mask = cv2.adaptiveThreshold(
            np.asarray(small), 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 31, 12
        )
        joined = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((8, 8), np.uint8))
        contours = cv2.findContours(joined, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
        regions = [cv2.boundingRect(c) for c in contours]
        strips = [
            (x, y, w, h)
            for x, y, w, h in regions
            if 45 < max(w, h) < 400 and 7 <= min(w, h) < max(w, h) / 2.5
        ]
        vertical = sum(h > w for _, _, w, h in strips) > len(strips) / 2
        votes = []
        inspected = 0
        for x, y, w, h in sorted(strips, key=lambda b: -max(b[2:])):
            if (h > w) != vertical:
                continue
            patch = small.crop((x, y, x + w, y + h)).convert("RGB")
            if vertical:
                patch = patch.transpose(Image.Transpose.ROTATE_270)
            inspected += 1
            try:
                out: Any = self.engine(patch, use_det=False, use_rec=False, use_cls=True)
            except Exception as exc:
                raise EngineUnavailableError("RapidOCR orientation classifier failed") from exc
            # Decorative strips on ID pages often produce weak upside-down
            # votes. Require stronger evidence to overturn the default.
            if out.cls_res and out.cls_res[0][1] >= 0.93:
                votes.append(out.cls_res[0][0] == "180")
            if len(votes) >= 5 or inspected >= 8:
                break
        return (90 if vertical else 0) + (180 if sum(votes) > len(votes) / 2 else 0)

    def recognize(self, image: Image.Image, *, single_line: bool = False) -> list[Word]:
        try:
            output: Any = self.engine(image, use_det=not single_line, use_cls=False, use_rec=True)
        except Exception as exc:
            raise EngineUnavailableError(
                f"{self.name} inference failed: {type(exc).__name__}"
            ) from None
        words = []
        for i, text in enumerate(output.txts or ()):
            if not text.strip():
                continue
            if single_line:
                box = (0.0, 0.0, float(image.width), float(image.height))
            else:
                points = output.boxes[i]
                left, top = points.min(axis=0)
                right, bottom = points.max(axis=0)
                box = (float(left), float(top), float(right), float(bottom))
            words.append(Word(text.strip(), box, float(output.scores[i])))
        return words
