import pytest
import torch
from huggingface_hub import constants

from lostfound.embeddings import clip_encoder
from lostfound.embeddings.common import load_cached


def test_model_missing_on_disk_is_downloaded():
    offline = []

    def load():
        offline.append(constants.HF_HUB_OFFLINE)
        if constants.HF_HUB_OFFLINE:
            raise OSError("dosya yok")
        return "model"

    assert load_cached(load) == "model"
    assert offline == [True, False]
    assert load_cached(lambda: constants.HF_HUB_OFFLINE) is True  # diskteyse internete çıkmaz
    assert constants.HF_HUB_OFFLINE is False


def test_empty_vocabulary_is_not_accepted(monkeypatch):
    """Sözlük dosyası yokken kütüphane her kelimeyi "bilinmeyen" (3) sayan bir sözlük açıyor."""

    def empty(texts):
        return torch.tensor([[0, 3, 2] for _ in texts])

    def full(texts):
        return torch.tensor([[0, 10 + len(t), 2] for t in texts])

    fake = clip_encoder.open_clip
    monkeypatch.setattr(fake, "create_model_and_transforms", lambda *_, **__: (torch.nn.Identity(), None, None))
    monkeypatch.setattr(fake, "get_tokenizer", lambda _: empty if constants.HF_HUB_OFFLINE else full)
    assert clip_encoder.ClipEncoder(device="cpu").tokenizer is full  # diskteki boş sözlük yerine indirilen

    monkeypatch.setattr(fake, "get_tokenizer", lambda _: empty)
    with pytest.raises(RuntimeError, match="sözlüğü eksik"):
        clip_encoder.ClipEncoder(device="cpu")
