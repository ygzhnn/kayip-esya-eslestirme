import logging

import numpy as np
import torch
from PIL import Image
from transformers import AutoImageProcessor, AutoModel

from lostfound.embeddings.common import load_cached, pick_device, to_unit

log = logging.getLogger(__name__)


class DinoEncoder:
    """Fotoğraf-fotoğraf benzerliği için DINOv2 vektörü."""

    def __init__(self, model_name: str = "facebook/dinov2-base", device: str | None = None):
        self.device = device or pick_device()
        self.processor = load_cached(lambda: AutoImageProcessor.from_pretrained(model_name))
        self.model = load_cached(lambda: AutoModel.from_pretrained(model_name)).to(self.device).eval()
        log.info("DINOv2 yüklendi: %s (%s)", model_name, self.device)

    @torch.inference_mode()
    def encode_images(self, images: list[Image.Image]) -> np.ndarray:
        inputs = self.processor(images=images, return_tensors="pt").to(self.device)
        out = self.model(**inputs).last_hidden_state
        return to_unit(out[:, 0])  # CLS token
