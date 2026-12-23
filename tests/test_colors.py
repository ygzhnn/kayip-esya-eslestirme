from types import SimpleNamespace

import numpy as np
import pytest

from lostfound.matching.colors import BASIC, MOST, color_questions
from lostfound.matching.extractor import Extractor
from lostfound.matching.scorer import Features


@pytest.mark.parametrize(
    ("text", "asked"),
    [
        ("Bordo sırt çantası, YESIL ipi var", ["bordo sırt", "yeşil ipi"]),
        ("siyah/beyaz çizgili, hardal sarısı", ["siyah beyaz", "beyaz çizgili", "hardal sarısı", "sarısı"]),
        ("mor bantla sarılı. Altını çizdim, el kremi ve gripin", ["mor bantla"]),
        ("hakiki deri, altında NOVA yazıyor", []),
    ],
)
def test_colors_are_found_in_a_description(text, asked):
    assert [question[0] for question in color_questions(text)] == asked


def test_same_words_are_asked_with_other_colors():
    question = color_questions("lacivert şemsiye")[0]
    assert len(question) == len(BASIC) and "siyah şemsiye" in question
    assert "mavi şemsiye" not in question  # lacivert zaten mavinin koyusu


def test_number_of_questions_is_limited():
    assert len(color_questions("mavi ip " * 50)) == 1
    assert len(color_questions(" ".join(f"mavi ip{i}" for i in range(50)))) == MOST


def test_color_vector_shows_what_sets_the_word_apart():
    known = ("yeşil", "mavi")
    clip = SimpleNamespace(encode_texts=lambda texts: np.array([[float(k in t) for k in known] for t in texts]))
    features = Features(description="yeşil ipi var")
    Extractor._read_wanted(SimpleNamespace(clip=clip), features, ["yeşil ipi var, çanta"], ["yeşil ipi var"])
    assert len(features.clip_txt) == len(features.clip_part) == 1
    assert features.clip_color == pytest.approx(np.array([[1, -0.1]]))
