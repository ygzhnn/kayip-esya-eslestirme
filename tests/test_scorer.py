import numpy as np
import pytest

from lostfound.config import get_scoring_config
from lostfound.matching.extractor import WINDOW, describe, phrases, split_text
from lostfound.matching.scorer import Features, combine, compare, score_pair

ALL = {"clip_tile": 1.0, "clip_img": 1.0, "dino": 1.0, "clip_txt": 1.0, "ocr": 1.0}
V = np.eye(4, dtype=np.float32)


def test_perfect_and_worst_scores():
    assert combine(ALL)[0] == pytest.approx(1)
    assert combine({k: -1.0 for k in ALL})[0] == 0


def test_missing_signal_does_not_lower_score():
    assert combine({**ALL, "clip_txt": None, "ocr": None})[0] == pytest.approx(1)


def test_nothing_to_compare():
    assert score_pair(Features(), Features()) == (0.0, {})


def test_different_text_lowers_score():
    lost = Features(clip_img=V[:1], dino=V[:1], ocr_text="NOVA")
    same, _ = score_pair(lost, Features(clip_img=V[:1], dino=V[:1], ocr_text="NOVA"))
    other, _ = score_pair(lost, Features(clip_img=V[:1], dino=V[:1], ocr_text="VOLT"))
    assert same > other


def test_text_not_mentioned_in_description_is_ignored():
    lost = Features(clip_txt=V[:1], description="yeşil matara")
    _, parts = score_pair(lost, Features(clip_cut=V[[0, 0]], ocr_text="NOVA"))
    assert list(parts) == ["clip_txt"]


def test_long_description_is_split_without_losing_words():
    words = [f"k{i}" for i in range(100)]
    parts = split_text(" ".join(words))
    assert max(len(p.split()) for p in parts) <= WINDOW
    assert {w for p in parts for w in p.split()} == set(words)
    assert split_text("siyah deri cüzdan") == ["siyah deri cüzdan"]


def test_category_is_added_to_every_part():
    assert describe("siyah, köşesi çizik", "Cüzdan / kartlık") == ["siyah, köşesi çizik, cüzdan / kartlık"]
    assert all(p.endswith("mavi, çanta") for p in describe("mavi " * 100, "Çanta"))
    assert describe("siyah kutu", "Diğer") == describe("siyah kutu") == ["siyah kutu"]


def test_staff_note_can_only_raise_the_score():
    photo_only, _ = combine({"clip_txt": 0.2})
    bonus = get_scoring_config()["note_bonus"]
    assert combine({"clip_txt": 0.2, "note": 1.0})[0] == pytest.approx(photo_only + bonus)
    assert combine({"clip_txt": 0.2, "note": 0.7})[0] == photo_only  # ilgisiz not
    assert combine({"clip_txt": 1.0, "note": 1.0}) == (1, {"clip_txt": 1})


def test_one_matching_detail_in_the_note_is_enough():
    lost, item = Features(clip_part=V[1:3]), Features(clip_part=V[:2])
    assert compare(lost, item)["note"] == pytest.approx(1)


def test_color_missing_on_the_item_lowers_the_score():
    score = combine({"clip_txt": 0.3})[0]
    assert combine({"clip_txt": 0.3, "color": 0.05}) == (score, {"clip_txt": pytest.approx(score), "color": 1})
    assert combine({"clip_txt": 0.3, "color": -0.02})[0] == pytest.approx(score - get_scoring_config()["color_penalty"])
    assert combine({"clip_txt": 0.1, "color": -0.02})[0] == 0  # eksiye düşmez


def test_every_color_in_the_description_is_looked_for():
    item = Features(clip_cut=V[:2])
    assert compare(Features(clip_color=V[:2]), item)["color"] == pytest.approx(1)
    assert compare(Features(clip_color=V[1:3]), item)["color"] == pytest.approx(0)


def test_text_is_split_into_details():
    text = "Siyah kartlık, içinde öğrenci kartı ve 50 lira var. Çizik."
    assert phrases(text) == ["Siyah kartlık", "içinde öğrenci kartı", "50 lira var"]
    assert phrases("Çizik") == ["Çizik"]


def test_best_part_of_description_counts():
    assert score_pair(Features(clip_txt=V[:2]), Features(clip_cut=V[[1, 1]]))[0] == pytest.approx(1)


def test_small_detail_in_one_close_up_is_enough_for_a_description():
    whole_only = compare(Features(clip_txt=V[:1]), Features(clip_cut=V[[0, 1, 2]]))["clip_txt"]
    detail_only = compare(Features(clip_txt=V[:1]), Features(clip_cut=V[[1, 2, 0]]))["clip_txt"]
    assert (whole_only, detail_only) == (pytest.approx(1 / 3), pytest.approx(2 / 3))


def test_photo_is_compared_in_the_best_direction():
    stored = np.repeat(V[:3], 3, axis=0)  # dokuz yakın plan
    sideways = np.concatenate([np.repeat(V[3:], 9, axis=0), stored[::-1]])  # ilk yön tutmaz, ikincisi tutar
    assert compare(Features(clip_tile=sideways), Features(clip_tile=stored))["clip_tile"] == pytest.approx(1)
    assert compare(Features(clip_img=V[2:]), Features(clip_img=V[3:]))["clip_img"] == pytest.approx(1)


def test_one_different_close_up_lowers_the_score():
    stored = np.repeat(V[:3], 3, axis=0)
    other = stored.copy()
    other[-3:] = V[3]  # yalnız bir köşesi farklı, benzer eşya
    lost = Features(clip_tile=stored)
    assert compare(lost, Features(clip_tile=other))["clip_tile"] == pytest.approx(2 / 3)
