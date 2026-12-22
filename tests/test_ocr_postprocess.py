from lostfound.ocr.postprocess import text_similarity, tokenize


def test_turkish_letters_are_folded():
    assert tokenize("FİKİR") == tokenize("fikir") == tokenize("FIKIR") == ("fikir",)


def test_initials():
    assert tokenize("M.K.") == tokenize("M. K.") == ("mk",)


def test_small_ocr_error_still_matches():
    assert text_similarity("SAMSUNC", "siyah Samsung telefon") > 0.8


def test_unrelated_text_scores_zero():
    assert text_similarity("VOLT", "NOVA yazılı matara") == 0.0


def test_missing_text_gives_none():
    assert text_similarity("", "siyah cüzdan") is None


def test_missing_space_after_period_keeps_words_apart():
    assert tokenize("Üzerinde NOVA.Siyah kapaklı") == ("uzerinde", "nova", "siyah", "kapakli")


def test_common_words_are_not_evidence():
    assert text_similarity("SUÇ VE CEZA", "mavi ve beyaz bir matara") == 0


def test_brand_in_description_is_enough_on_a_wordy_item():
    item = "ODTÜ BİLGİSAYAR MÜHENDİSLİĞİ BÖLÜMÜ 2026"
    assert text_similarity(item, "üzerinde ODTÜ yazan mavi defter", enough=1) == 1
    assert text_similarity(item, "ODTÜ") == 1
    assert text_similarity(item, "ODTÜ kırtasiye mavi") == 0.5
