import logging
from dataclasses import dataclass

import cv2
import easyocr
import numpy as np
from easyocr.utils import get_image_list
from PIL import Image
from torch import channels_last, nn
from torch.nn.utils.fusion import fuse_conv_bn_eval

from lostfound.config import get_ocr_config
from lostfound.embeddings.common import pick_device
from lostfound.ocr.postprocess import tokenize

log = logging.getLogger(__name__)


@dataclass
class OcrResult:
    text: str
    confidence: float


def _speed_up(detector: nn.Module) -> None:
    """Sonucu değiştirmeden hızlandırır: conv ile batchnorm birleşir, kanallar sona alınır."""
    for block in [m for m in detector.modules() if isinstance(m, nn.Sequential)]:
        for i in range(len(block) - 1):
            if isinstance(block[i], nn.Conv2d) and isinstance(block[i + 1], nn.BatchNorm2d):
                block[i], block[i + 1] = fuse_conv_bn_eval(block[i], block[i + 1]), nn.Identity()
    detector.to(memory_format=channels_last)


class OcrReader:
    """Eşya üzerindeki yazıları okur."""

    def __init__(self, languages: tuple[str, ...] = ("tr", "en")):
        self.cfg = get_ocr_config()
        self.reader = easyocr.Reader(list(languages), gpu=pick_device() == "cuda", verbose=False)
        _speed_up(self.reader.detector)
        log.info("EasyOCR yüklendi: %s", ",".join(languages))

    def read(self, image: Image.Image) -> OcrResult:
        rgb = np.array(image)
        boxes, tilted = self.reader.detect(rgb, canvas_size=self.cfg["scan_size"])
        crops = get_image_list(boxes[0], tilted[0], cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY))[0]
        crops.sort(key=lambda c: np.ptp(np.array(c[0]), axis=0).prod(), reverse=True)
        words: dict[str, float] = {}
        for _, crop in crops[: self.cfg["max_boxes"]]:
            words |= self._read_box(crop)
        if not words:
            return OcrResult("", 0.0)
        return OcrResult(" ".join(words), sum(words.values()) / len(words))

    def _read_box(self, crop: np.ndarray) -> dict[str, float]:
        """Yazıyı dört yönde okur; NOVA tersten VAON da okunabildiği için emin olunan her okuma kalır."""
        words = {}
        for turns in range(4):
            _, text, conf = self.reader.recognize(np.ascontiguousarray(np.rot90(crop, turns)))[0]
            limit = self.cfg["min_confidence_turned" if turns else "min_confidence"]
            if conf >= limit and tokenize(text):
                words[text] = float(conf)
        return words
