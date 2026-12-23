import logging

import numpy as np
import torch
from PIL import Image
from transformers import AutoModel

from lostfound.embeddings.common import load_cached, pick_device, to_unit

log = logging.getLogger(__name__)

PATCH = 14  # modelin tek seferde baktığı kare, piksel
INPUT_SIDE = 224
LOOK_SIDE = 518  # eşya aranırken fotoğrafın uzun kenarı
MEAN, STD = (0.485, 0.456, 0.406), (0.229, 0.224, 0.225)


class DinoEncoder:
    """DINOv2: fotoğrafta eşyanın yerini gösterir, biçimini vektöre çevirir."""

    def __init__(self, model_name: str = "facebook/dinov2-base", device: str | None = None):
        self.device = device or pick_device()
        self.model = load_cached(lambda: AutoModel.from_pretrained(model_name)).to(self.device).eval()
        log.info("DINOv2 yüklendi: %s (%s)", model_name, self.device)

    def _pixels(self, images: list[Image.Image], size: tuple[int, int]) -> torch.Tensor:
        resized = [im.resize(size, Image.Resampling.BICUBIC) for im in images]
        batch = np.stack([np.asarray(im, dtype=np.float32) / 255 for im in resized])
        batch = (batch - np.float32(MEAN)) / np.float32(STD)
        return torch.from_numpy(batch).permute(0, 3, 1, 2).to(self.device)

    @torch.inference_mode()
    def encode_images(self, images: list[Image.Image]) -> np.ndarray:
        out = self.model(self._pixels(images, (INPUT_SIDE, INPUT_SIDE))).last_hidden_state
        return to_unit(out[:, 0])  # CLS token

    @torch.inference_mode()
    def look(self, image: Image.Image) -> tuple[np.ndarray, np.ndarray]:
        """Fotoğrafın parçalarının vektörleri ve modelin her parçaya verdiği dikkat."""
        scale = LOOK_SIDE / max(image.size)
        cols, rows = (max(1, round(side * scale / PATCH)) for side in image.size)
        out = self.model(self._pixels([image], (cols * PATCH, rows * PATCH)), output_hidden_states=True)
        patches = to_unit(out.last_hidden_state[0, 1:])
        attention = self._attention(out.hidden_states[-2])
        return patches.reshape(rows, cols, -1), attention.reshape(rows, cols)

    def _attention(self, hidden: torch.Tensor) -> np.ndarray:
        """Son katmanda fotoğrafın özetinin parçalara dikkati; bütün katmanları istemek çok bellek harcıyor."""
        layer = self.model.encoder.layer[-1]
        attn, x = layer.attention, layer.norm1(hidden)
        query, key = attn.q_proj(x[0, :1]), attn.k_proj(x[0])
        query, key = (v.view(v.shape[0], -1, attn.head_dim).transpose(0, 1) for v in (query, key))
        weights = torch.softmax(query @ key.transpose(1, 2) * attn.scaling, dim=-1)
        return weights.mean(0)[0, 1:].float().cpu().numpy()
