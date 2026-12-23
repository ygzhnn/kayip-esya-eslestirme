import logging
import re
import threading
from functools import lru_cache

import numpy as np
from PIL import Image

from lostfound.config import get_settings
from lostfound.db.models import OTHER
from lostfound.embeddings.focus import close_ups, crop, cutout, find_item, turns
from lostfound.matching.colors import BASIC, color_questions
from lostfound.matching.scorer import Features

log = logging.getLogger(__name__)

# CLIP uzun metnin sonunu görmez (yaklaşık 40 kelime), uzun tarif üst üste binen parçalara bölünür
WINDOW, OVERLAP = 35, 15


def split_text(text: str) -> list[str]:
    words = text.split()
    starts = range(0, max(1, len(words) - OVERLAP), WINDOW - OVERLAP)
    return [" ".join(words[i : i + WINDOW]) for i in starts]


def phrases(text: str) -> list[str]:
    """Metnin nokta, virgül ya da "ve" ile ayrılan parçaları; tek kelime tek başına bir şey anlatmıyor."""
    parts = (part.strip() for part in re.split(r"[.,;:!?\n]| ve ", text))
    return [part for part in parts if len(part.split()) > 1] or [text]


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

    def extract(
        self, image: Image.Image | None, description: str = "", category: str = "", stored: bool = False
    ) -> Features:
        """stored: depodaki eşya, yazısı görevlinin notudur ve fotoğrafı tarif için de parçalanır.

        İlan ve arama fotoğrafı ise dört yöne çevrilir.
        """
        features = Features(description=description)
        with self.lock:
            if image is not None:
                self._read_photo(features, image, stored)
            if description.strip():
                parts = phrases(description)
                if stored:
                    features.clip_part = self.clip.encode_texts(parts)
                else:
                    self._read_wanted(features, describe(description, category), parts)
        return features

    def _read_wanted(self, features: Features, whole: list[str], parts: list[str]) -> None:
        asked = [text for question in color_questions(features.description) for text in question]
        vectors = self.clip.encode_texts([*whole, *parts, *asked])
        features.clip_txt, features.clip_part, rest = np.split(vectors, [len(whole), len(whole) + len(parts)])
        if asked:
            by_color = rest.reshape(-1, len(BASIC), rest.shape[-1])
            features.clip_color = by_color[:, 0] - by_color[:, 1:].mean(axis=1)

    def _read_photo(self, features: Features, image: Image.Image, stored: bool) -> None:
        focus = find_item(*self.dino.look(image))
        features.box = focus.box
        item, cut = crop(image, focus), cutout(image, focus)
        views = [item] if stored else turns(item)
        parts = [part for view in views for part in close_ups(view, 3)]
        for_text = [cut, *close_ups(cut, 5)] if stored else []
        # modeli her fotoğraf için ayrı ayrı çalıştırmak yavaş, hepsi tek seferde gider
        vectors = self.clip.encode_images([*views, *parts, *for_text])
        features.clip_img, features.clip_tile, rest = np.split(vectors, [len(views), len(views) + len(parts)])
        features.clip_cut = rest if stored else None
        features.dino = self.dino.encode_images([cut] if stored else turns(cut))
        result = self.ocr.read(image)
        features.ocr_text, features.ocr_confidence = result.text, result.confidence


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
