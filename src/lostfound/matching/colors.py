"""Tarifte söylenen renk eşyada var mı: aynı söz başka renklerle de kurulur, hangisi eşyaya daha çok uyuyor?

"yeşil ipi" ile "mavi ipi" CLIP için neredeyse aynı cümle, aradaki fark ancak yan yana sorulunca çıkıyor.
"""

import re

from lostfound.ocr.postprocess import tokenize

BASIC = ("siyah", "beyaz", "gri", "kırmızı", "pembe", "turuncu", "sarı", "yeşil", "mavi", "mor", "kahverengi")
# başka adla anılan renkler ve en yakın temel renk
SHADES = {
    "krem": "beyaz",
    "bej": "beyaz",
    "gümüş": "gri",
    "füme": "gri",
    "bordo": "kırmızı",
    "vişne": "kırmızı",
    "fuşya": "pembe",
    "altın": "sarı",
    "hardal": "sarı",
    "haki": "yeşil",
    "lacivert": "mavi",
    "turkuaz": "mavi",
    "lila": "mor",
    "taba": "kahverengi",
}
NAMES = {tokenize(name)[0]: name for name in (*BASIC, *SHADES)}
ENDING = re.compile(r"[ls]?[iu]|[iu]?ms[iu]")  # sarısı, beyazlı, mavimsi
# renge benzeyen ama ekle başka anlama gelen sözcükler: el kremi, altını, bantla sarılı
PLAIN = {"krem", "altin", "mor"}
NOT_COLORS = {"sarili"}
MOST = 6  # daha fazlası sorulmaz, her renk modele on bir söz demek


def _name(word: str) -> str | None:
    """Sözcük bir renkse adı: YESIL -> yeşil, hardal sarısı -> sarı."""
    folded = "".join(tokenize(word))
    if folded in NAMES:
        return NAMES[folded]
    for root, name in NAMES.items():
        if folded.startswith(root) and root not in PLAIN and folded not in NOT_COLORS:
            if ENDING.fullmatch(folded.removeprefix(root)):
                return name
    return None


def color_questions(text: str) -> list[list[str]]:
    """Tarifteki her renk için bir liste: ilk söz tarifteki hali, kalanlar öteki temel renklerle."""
    questions: dict[str, list[str]] = {}
    for part in re.split(r"[.,;:!?\n]", text):
        words = re.findall(r"\w+", part)
        for i, word in enumerate(words):
            name = _name(word)
            if name:
                others = [color for color in BASIC if color != SHADES.get(name, name)]
                own = name if tokenize(word) == tokenize(name) else word
                question = [" ".join([color, *words[i + 1 : i + 2]]) for color in (own, *others)]
                questions.setdefault(question[0], question)
    return list(questions.values())[:MOST]
