import re

from rapidfuzz import fuzz

# Türkçe harfleri sadeleştir: FİKİR, fikir ve FIKIR aynı sayılsın
_FOLD = str.maketrans("çğıöşüÇĞIİÖŞÜâîû", "cgiosucgiiosuaiu")
MIN_RATIO = 80


def tokenize(text: str) -> list[str]:
    """Noktalama ve Türkçe harf farkını atıp kelimelere böler (M.K. -> mk)."""
    text = text.translate(_FOLD).lower().replace(".", "")
    return [t for t in re.findall(r"[a-z0-9]+", text) if len(t) >= 2]


def text_similarity(ocr_text: str, other: str) -> float | None:
    """OCR yazısının diğer metinde geçme oranı; karşılaştıracak yazı yoksa None."""
    ocr_tokens, other_tokens = tokenize(ocr_text), tokenize(other)
    if not ocr_tokens or not other_tokens:
        return None
    best = [max(fuzz.ratio(a, b) for b in other_tokens) for a in ocr_tokens]
    return sum(r / 100 for r in best if r >= MIN_RATIO) / len(best)
