import logging

import numpy as np
import open_clip
import torch
from PIL import Image

from lostfound.embeddings.common import load_cached, pick_device, to_unit

log = logging.getLogger(__name__)


def open_tokenizer(model_name: str):
    """Kelime sözlüğünü açar; eksikse hata verir."""
    tokenizer = open_clip.get_tokenizer(model_name)
    # dosyası diskte yokken kütüphane hata vermeden boş sözlük açıyor, her kelimeyi aynı sayıyor
    if torch.equal(tokenizer(["siyah"]), tokenizer(["mavi"])):
        raise RuntimeError("CLIP sözlüğü eksik, kelimeler ayırt edilemiyor")
    return tokenizer


class ClipEncoder:
    """Görsel ve metni aynı uzayda vektöre çevirir."""

    def __init__(
        self,
        model_name: str = "xlm-roberta-base-ViT-B-32",
        pretrained: str = "laion5b_s13b_b90k",
        device: str | None = None,
    ):
        self.device = device or pick_device()
        self.model, _, self.preprocess = load_cached(
            lambda: open_clip.create_model_and_transforms(model_name, pretrained=pretrained, device=self.device)
        )
        self.model.eval()
        self.tokenizer = load_cached(lambda: open_tokenizer(model_name))
        # metinler 77 parçaya boşlukla doldurulur; çok dilli model kısa girdi de alıyor, İngilizce olan almıyor
        config = getattr(getattr(self.model, "text", None), "config", None)
        self.padding = config.pad_token_id if config else None
        log.info("CLIP yüklendi: %s (%s)", model_name, self.device)

    @torch.inference_mode()
    def encode_images(self, images: list[Image.Image]) -> np.ndarray:
        batch = torch.stack([self.preprocess(im) for im in images]).to(self.device)
        return to_unit(self.model.encode_image(batch))

    @torch.inference_mode()
    def encode_texts(self, texts: list[str]) -> np.ndarray:
        tokens = self.tokenizer(texts)
        if self.padding is not None:  # sondaki boşluk atılınca sonuç aynı kalıyor, işlemcide dört kat hızlanıyor
            tokens = tokens[:, : int((tokens != self.padding).sum(dim=1).max())]
        return to_unit(self.model.encode_text(tokens.to(self.device)))
