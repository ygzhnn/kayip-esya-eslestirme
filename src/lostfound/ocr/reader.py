import logging
from dataclasses import dataclass

import easyocr
import numpy as np
from PIL import Image

from lostfound.embeddings.common import pick_device

log = logging.getLogger(__name__)


@dataclass
class OcrResult:
    text: str
    confidence: float


class OcrReader:
    """Eşya üzerindeki yazıları okur."""

    def __init__(self, languages: tuple[str, ...] = ("tr", "en"), min_confidence: float = 0.4):
        self.min_confidence = min_confidence
        self.reader = easyocr.Reader(list(languages), gpu=pick_device() == "cuda", verbose=False)
        log.info("EasyOCR yüklendi: %s", ",".join(languages))

    def read(self, image: Image.Image) -> OcrResult:
        # eşya yan ya da ters durabilir
        found = self.reader.readtext(np.array(image)[:, :, ::-1], rotation_info=[90, 180, 270])
        kept = [(text, float(conf)) for _, text, conf in found if conf >= self.min_confidence]
        if not kept:
            return OcrResult("", 0.0)
        return OcrResult(" ".join(t for t, _ in kept), sum(c for _, c in kept) / len(kept))
