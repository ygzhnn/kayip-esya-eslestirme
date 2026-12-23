from dataclasses import dataclass

import numpy as np

from lostfound.config import get_scoring_config
from lostfound.ocr.postprocess import text_similarity


@dataclass
class Features:
    """Bir kaydın karşılaştırmada kullanılan bilgileri; vektörler satır satır durur.

    İlan ve arama fotoğrafında her satır (clip_tile'da her dokuz satır) bir yön, eşyada fotoğraf tek yöndür.
    """

    clip_img: np.ndarray | None = None  # eşyanın bütünü
    clip_tile: np.ndarray | None = None  # yakın planlar
    clip_cut: np.ndarray | None = None  # yalnız depodaki eşyada, zeminsiz: ilk satır bütünü, kalanı yakın planlar
    dino: np.ndarray | None = None  # biçim ve doku
    clip_txt: np.ndarray | None = None  # yalnız ilanda: tarif, uzunsa her parça bir satır
    clip_part: np.ndarray | None = None  # ilanda tarifin, eşyada görevlinin notunun kısa parçaları
    clip_color: np.ndarray | None = None  # yalnız ilanda: tarifteki her rengin öteki renklerden farkı
    ocr_text: str = ""
    ocr_confidence: float = 0.0
    description: str = ""
    box: tuple[float, float, float, float] | None = None  # eşyanın fotoğraftaki yeri; kaydedilmez


def _closest(a: np.ndarray | None, b: np.ndarray | None) -> float | None:
    """Birim vektörlerden en çok benzeyen iki satırın benzerliği."""
    return None if a is None or b is None else float((a @ b.T).max())


def _tile_signal(lost: Features, found: Features) -> float | None:
    """Her yakın plan karşıdaki en benzeriyle eşlenir; küçük farklar bütüne bakınca kayboluyor."""
    if lost.clip_tile is None or found.clip_tile is None:
        return None
    sims = (lost.clip_tile @ found.clip_tile.T).reshape(-1, len(found.clip_tile), len(found.clip_tile))
    both_ways = (sims.max(axis=2).mean(axis=1) + sims.max(axis=1).mean(axis=1)) / 2
    return float(both_ways.max())


def _color_signal(lost: Features, found: Features) -> float | None:
    """Tarifteki renk eşyanın bir yerinde öteki renklerden önde mi; birden çoksa en uymayanı sayılır."""
    if lost.clip_color is None or found.clip_cut is None:
        return None
    return float((lost.clip_color @ found.clip_cut.T).max(axis=1).min())


def _text_signal(lost: Features, found: Features) -> float | None:
    """Tarif eşyanın bütününe ve en çok uyduğu yakın plana bakar; ayrıntı iki kat sayılır."""
    if lost.clip_txt is None or found.clip_cut is None:
        return None
    sims = lost.clip_txt @ found.clip_cut.T
    return float(((sims[:, 0] + 2 * sims[:, 1:].max(axis=1)) / 3).max())


def _ocr_signal(lost: Features, found: Features) -> float | None:
    photo = text_similarity(found.ocr_text, lost.ocr_text)
    # tarifte yazıdan bahsedilmemesi eşya farklı demek değil, sadece eşleşme sayılır
    described = text_similarity(found.ocr_text, lost.description, enough=1) or None
    values = [v for v in (photo, described) if v is not None]
    return max(values) if values else None


def compare(lost: Features, found: Features) -> dict[str, float | None]:
    """Ham benzerlikler; hesaplanamayan sinyal None olur."""
    return {
        "clip_tile": _tile_signal(lost, found),
        "clip_img": _closest(lost.clip_img, found.clip_img),
        "dino": _closest(lost.dino, found.dino),
        "color": _color_signal(lost, found),
        "clip_txt": _text_signal(lost, found),
        "note": _closest(lost.clip_part, found.clip_part),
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
    if note:
        # notta tarifteki bir ayrıntı varsa ("içinde öğrenci kartı") puan yükselir, ilgisiz not düşürmez
        scaled["clip_txt"] = min(scaled.get("clip_txt", 0.0) + cfg["note_bonus"] * note, 1.0)
    total = sum(cfg["weights"].get(n, 0.0) for n in scaled)
    if not total:
        return 0.0, {}
    score = sum(cfg["weights"].get(n, 0.0) * v for n, v in scaled.items()) / total
    # "yeşil ipi var" denen çantanın ipi maviyse puan düşer, renk uyuyorsa değişmez
    score -= cfg["color_penalty"] * (1 - scaled.get("color", 1.0))
    return max(score, 0.0), scaled


def score_pair(lost: Features, found: Features) -> tuple[float, dict[str, float]]:
    return combine(compare(lost, found))
