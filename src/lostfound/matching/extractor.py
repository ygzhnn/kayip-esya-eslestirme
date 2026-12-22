import logging
import threading
from functools import lru_cache

from PIL import Image

from lostfound.config import get_settings
from lostfound.db.models import OTHER
from lostfound.matching.scorer import Features

log = logging.getLogger(__name__)

# CLIP uzun metnin sonunu görmez (yaklaşık 40 kelime), uzun tarif üst üste binen parçalara bölünür
WINDOW, OVERLAP = 35, 15


def split_text(text: str) -> list[str]:
    words = text.split()
    starts = range(0, max(1, len(words) - OVERLAP), WINDOW - OVERLAP)
    return [" ".join(words[i : i + WINDOW]) for i in starts]


def describe(text: str, category: str = "") -> list[str]:
    """CLIP'e verilecek metinler; kategori eklenince kısa tarif de doğru türdeki eşyayı buluyor."""
    kind = "" if category in ("", OTHER) else f", {category.lower()}"
    return [part + kind for part in split_text(text)]


class Extractor:
    """Fotoğraf ve yazıdan karşılaştırma bilgilerini çıkarır."""

    def __init__(self):
        # ağır kütüphaneler yalnızca model gerektiğinde yüklensin
        from lostfound.embeddings.clip_encoder import ClipEncoder
        from lostfound.embeddings.dino_encoder import DinoEncoder
        from lostfound.ocr.reader import OcrReader

        self.clip, self.dino, self.ocr = ClipEncoder(), DinoEncoder(), OcrReader()
        self.lock = threading.Lock()

    def extract(self, image: Image.Image | None, description: str = "", category: str = "") -> Features:
        features = Features(description=description)
        with self.lock:
            if image is not None:
                features.clip_img = self.clip.encode_images([image])[0]
                features.dino = self.dino.encode_images([image])[0]
                result = self.ocr.read(image)
                features.ocr_text, features.ocr_confidence = result.text, result.confidence
            if description.strip():
                features.clip_txt = self.clip.encode_texts(describe(description, category))
        return features


_load_lock = threading.Lock()


@lru_cache
def _build() -> Extractor:
    log.info("Modeller yükleniyor")
    return Extractor()


def get_extractor() -> Extractor:
    with _load_lock:  # iki istek modeli iki kez yüklemesin
        return _build()


def is_ready() -> bool:
    return _build.cache_info().currsize > 0


def can_extract() -> bool:
    """Modeller açılışta yükleniyorsa istek bitmesini beklemesin; yüklenmiyorsa ilk kullanımda yüklenir."""
    return is_ready() or not get_settings().load_models
