import logging
from collections.abc import Callable
from pathlib import Path

import numpy as np
import torch
from huggingface_hub import constants
from PIL import Image, ImageOps

log = logging.getLogger(__name__)


def pick_device() -> str:
    return "cuda" if torch.cuda.is_available() else "cpu"


def load_image(path: str | Path) -> Image.Image:
    """Görseli açar, telefonun EXIF yönünü düzeltir."""
    with Image.open(path) as img:
        return ImageOps.exif_transpose(img).convert("RGB")


def load_cached[T](load: Callable[[], T]) -> T:
    """Modeli diskteki kopyadan açar, yoksa indirir; ikinci açılıştan sonra internet gerekmez."""
    constants.HF_HUB_OFFLINE = True
    try:
        return load()
    except Exception:
        log.info("Model diskte yok, indiriliyor")
    finally:
        constants.HF_HUB_OFFLINE = False
    return load()


def to_unit(x: torch.Tensor) -> np.ndarray:
    # birim vektör: kosinüs benzerliği düz çarpıma döner
    x = torch.nn.functional.normalize(x.float(), dim=-1)
    return x.cpu().numpy().astype(np.float32)
