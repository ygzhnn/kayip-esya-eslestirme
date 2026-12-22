import numpy as np
import pytest

from lostfound.matching.extractor import WINDOW, split_text
from lostfound.matching.scorer import Features, combine, score_pair

ALL = {"dino": 1.0, "clip_img": 1.0, "clip_txt": 1.0, "ocr": 1.0}


def test_perfect_and_worst_scores():
    assert combine(ALL)[0] == pytest.approx(1)
    assert combine({k: -1.0 for k in ALL})[0] == 0


def test_missing_signal_does_not_lower_score():
    assert combine({**ALL, "clip_txt": None, "ocr": None})[0] == pytest.approx(1)


def test_nothing_to_compare():
    assert score_pair(Features(), Features()) == (0.0, {})


def test_different_text_lowers_score():
    v = np.array([1, 0], dtype=np.float32)
    lost = Features(clip_img=v, dino=v, ocr_text="NOVA")
    same, _ = score_pair(lost, Features(clip_img=v, dino=v, ocr_text="NOVA"))
    other, _ = score_pair(lost, Features(clip_img=v, dino=v, ocr_text="VOLT"))
    assert same > other


def test_text_not_mentioned_in_description_is_ignored():
    v = np.array([1, 0], dtype=np.float32)
    _, parts = score_pair(Features(clip_txt=v, description="yeşil matara"), Features(clip_img=v, ocr_text="NOVA"))
    assert "ocr" not in parts


def test_long_description_is_split_without_losing_words():
    words = [f"k{i}" for i in range(100)]
    parts = split_text(" ".join(words))
    assert max(len(p.split()) for p in parts) <= WINDOW
    assert {w for p in parts for w in p.split()} == set(words)
    assert split_text("siyah deri cüzdan") == ["siyah deri cüzdan"]


def test_best_part_of_description_counts():
    item = Features(clip_img=np.array([1, 0], dtype=np.float32))
    parts = np.array([[0, 1], [1, 0]], dtype=np.float32)
    assert score_pair(Features(clip_txt=parts), item)[0] == pytest.approx(1)
