from lostfound.ocr.postprocess import text_similarity, tokenize


def test_turkish_letters_are_folded():
    assert tokenize("FİKİR") == tokenize("fikir") == tokenize("FIKIR") == ["fikir"]


def test_initials():
    assert tokenize("M.K.") == ["mk"]


def test_small_ocr_error_still_matches():
    assert text_similarity("SAMSUNC", "siyah Samsung telefon") > 0.8


def test_unrelated_text_scores_zero():
    assert text_similarity("VOLT", "NOVA yazılı matara") == 0.0


def test_missing_text_gives_none():
    assert text_similarity("", "siyah cüzdan") is None
