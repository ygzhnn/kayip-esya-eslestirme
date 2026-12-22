import re
from functools import lru_cache

from rapidfuzz import fuzz

from lostfound.config import get_ocr_config

# Türkçe harfleri sadeleştir: FİKİR, fikir ve FIKIR aynı sayılsın
_FOLD = str.maketrans("çğıöşüÇĞIİÖŞÜâîû", "cgiosucgiiosuaiu")
# tarifte de eşyada da geçebilen, ayırt etmeyen kelimeler
_COMMON = {"ve", "ile", "bir", "bu", "da", "de", "icin", "cok", "var"}


@lru_cache(maxsize=4096)
def tokenize(text: str) -> tuple[str, ...]:
    """Noktalama ve Türkçe harf farkını atıp kelimelere böler (M.K. -> mk)."""
    text = text.translate(_FOLD).lower()
    text = re.sub(r"\b([a-z])\. ?(?=[a-z]\b)", r"\1", text)  # yalnızca baş harfler birleşsin
    return tuple(t for t in re.findall(r"[a-z0-9]+", text) if len(t) >= 2 and t not in _COMMON)


def text_similarity(first: str, second: str, enough: int = 2) -> float | None:
    """Ortak kelimelere göre 0-1 puan; enough kelime tutarsa tam puan. Karşılaştıracak yazı yoksa None."""
    short, long = sorted((tokenize(first), tokenize(second)), key=len)
    if not short:
        return None
    limit = get_ocr_config()["min_word_ratio"]
    best = [max(fuzz.ratio(a, b) for b in long) for a in short]
    return min(1.0, sum(r / 100 for r in best if r >= limit) / min(len(short), enough))
