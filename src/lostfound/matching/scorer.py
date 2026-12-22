from dataclasses import dataclass

import numpy as np

from lostfound.config import get_scoring_config
from lostfound.ocr.postprocess import text_similarity


@dataclass
class Features:
    """Bir kaydın karşılaştırmada kullanılan bilgileri."""

    clip_img: np.ndarray | None = None
    clip_txt: np.ndarray | None = None  # ilanda tarif, eşyada görevlinin yazısı; uzunsa her parça bir satır
    dino: np.ndarray | None = None
    ocr_text: str = ""
    ocr_confidence: float = 0.0
    description: str = ""


def _cosine(a: np.ndarray | None, b: np.ndarray | None) -> float | None:
    """Birim vektörlerin benzerliği; yazı parçalıysa en iyi parça sayılır."""
    return None if a is None or b is None else float(np.max(a @ np.atleast_2d(b).T))


def _ocr_signal(lost: Features, found: Features) -> float | None:
    photo = text_similarity(found.ocr_text, lost.ocr_text)
    # tarifte yazıdan bahsedilmemesi eşya farklı demek değil, sadece eşleşme sayılır
    described = text_similarity(found.ocr_text, lost.description, enough=1) or None
    values = [v for v in (photo, described) if v is not None]
    return max(values) if values else None


def compare(lost: Features, found: Features) -> dict[str, float | None]:
    """Ham benzerlikler; hesaplanamayan sinyal None olur."""
    return {
        "dino": _cosine(lost.dino, found.dino),
        "clip_img": _cosine(lost.clip_img, found.clip_img),
        "clip_txt": _cosine(lost.clip_txt, found.clip_img),
        "note": _cosine(lost.clip_txt, found.clip_txt),
        "ocr": _ocr_signal(lost, found),
    }


def combine(signals: dict[str, float | None]) -> tuple[float, dict[str, float]]:
    """Sinyalleri tek skorda toplar; eksik sinyalin ağırlığı diğerlerine dağılır."""
    cfg = get_scoring_config()
    scaled = {}
    for name, value in signals.items():
        if value is not None:
            low, high = cfg["ranges"][name]
            scaled[name] = min(max((value - low) / (high - low), 0.0), 1.0)
    note = scaled.pop("note", None)
    if note is not None:
        # görevlinin yazısı tarife daha çok benziyorsa puanı yükseltir, ilgisiz bir not düşürmez
        photo = scaled.get("clip_txt", note)
        scaled["clip_txt"] = max(photo, (photo + note) / 2)
    total = sum(cfg["weights"][n] for n in scaled)
    if not total:
        return 0.0, {}
    score = sum(cfg["weights"][n] * v for n, v in scaled.items()) / total
    return score, scaled


def score_pair(lost: Features, found: Features) -> tuple[float, dict[str, float]]:
    return combine(compare(lost, found))
