"""Fotoğraftaki eşyayı bulur, keser ve yakın planlara böler."""

from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image, ImageStat

VIEW = 224  # modellere verilen karenin kenarı
MARGIN = 0.08  # eşyanın çevresinde bırakılan pay
GREY = (128, 128, 128)


@dataclass
class Focus:
    """Eşyanın yeri: 0-1 arası kutu (sol, üst, sağ, alt) ve parça ızgarasındaki maskesi."""

    box: tuple[float, float, float, float]
    mask: np.ndarray


def _to_unit_range(x: np.ndarray) -> np.ndarray:
    return (x - x.min()) / (np.ptp(x) + 1e-6)


def find_item(patches: np.ndarray, attention: np.ndarray) -> Focus:
    """Fotoğrafın kenarlarına benzemeyen ve modelin dikkat ettiği parçalar eşyadır."""
    rows, cols = attention.shape
    everything = Focus((0.0, 0.0, 1.0, 1.0), np.ones((rows, cols), dtype=bool))
    if min(rows, cols) < 3:
        return everything
    edge = np.ones((rows, cols), dtype=bool)
    edge[1:-1, 1:-1] = False
    sims = patches.reshape(rows * cols, -1) @ patches[edge].T
    background = np.partition(sims, -8, axis=1)[:, -8:].mean(axis=1).reshape(rows, cols)
    # tek tük aşırı parlak parçalar asıl eşyayı gölgelemesin
    watched = np.minimum(attention, np.percentile(attention, 98))
    watched = cv2.GaussianBlur(watched, (9, 9), 1.0, borderType=cv2.BORDER_REFLECT)
    heat = _to_unit_range(1 - background) * np.sqrt(_to_unit_range(watched))

    level = (_to_unit_range(heat) * 255).astype(np.uint8)
    _, mask = cv2.threshold(level, 0, 1, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    dot = np.ones((2, 2), dtype=np.uint8)
    mask = cv2.dilate(cv2.erode(mask, dot, anchor=(0, 0)), dot, anchor=(1, 1))
    mask = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3)))
    count, labels = cv2.connectedComponents(mask, connectivity=8)
    if count < 2:
        return everything
    weight = np.bincount(labels.ravel(), heat.ravel())
    weight[0] = 0
    mask = np.isin(labels, np.flatnonzero(weight >= 0.35 * weight.max()))
    ys, xs = np.nonzero(mask)
    box = (xs.min() / cols, ys.min() / rows, (xs.max() + 1) / cols, (ys.max() + 1) / rows)
    return Focus(tuple(float(v) for v in box), _fill_holes(mask))


def _fill_holes(mask: np.ndarray) -> np.ndarray:
    """Parlama gibi yerlerde maskede kalan delik ve çentikleri kapatır."""
    pad = 4
    wide = cv2.copyMakeBorder(mask.astype(np.uint8), pad, pad, pad, pad, cv2.BORDER_REPLICATE)
    wide = cv2.morphologyEx(wide, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    closed = wide[pad:-pad, pad:-pad].copy()
    outlines, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    return cv2.drawContours(np.zeros_like(closed), outlines, -1, 1, cv2.FILLED) > 0


def _square(image: Image.Image, box: tuple, fill: tuple) -> Image.Image:
    """Kutuyu payıyla birlikte kareye tamamlar, fotoğraftan taşan yer tek renk olur."""
    width, height = image.size
    left, top, right, bottom = box[0] * width, box[1] * height, box[2] * width, box[3] * height
    side = max(1, round(max(right - left, bottom - top) * (1 + 2 * MARGIN)))
    square = Image.new("RGB", (side, side), fill)
    square.paste(image, (round((side - left - right) / 2), round((side - top - bottom) / 2)))
    return square


def crop(image: Image.Image, focus: Focus) -> Image.Image:
    """Eşyanın zeminiyle birlikte kesilmiş hali."""
    return _square(image, focus.box, tuple(round(v) for v in ImageStat.Stat(image).mean))


def cutout(image: Image.Image, focus: Focus) -> Image.Image:
    """Zemini gri yapılmış hali; "mavi ip" arkadaki mavi koltuğa değil eşyaya uysun."""
    mask = cv2.dilate(focus.mask.astype(np.uint8), np.ones((3, 3), dtype=np.uint8)).astype(np.float32)
    mask = cv2.resize(mask, image.size, interpolation=cv2.INTER_LINEAR)
    mask = cv2.GaussianBlur(mask, (0, 0), max(image.size) / 120)
    alpha = Image.fromarray((np.clip((mask - 0.25) / 0.5, 0, 1) * 255).astype(np.uint8))
    return _square(Image.composite(image, Image.new("RGB", image.size, GREY), alpha), focus.box, GREY)


def turns(image: Image.Image) -> list[Image.Image]:
    """Dört yöne çevrilmiş hali; fotoğraf yan ya da ters çekilmiş olabilir."""
    ways = (Image.Transpose.ROTATE_90, Image.Transpose.ROTATE_180, Image.Transpose.ROTATE_270)
    return [image, *(image.transpose(way) for way in ways)]


def close_ups(image: Image.Image, count: int) -> list[Image.Image]:
    """Yarı yarıya üst üste binen count × count yakın plan."""
    step = VIEW // 2
    side = step * (count + 1)
    big = image.resize((side, side), Image.Resampling.BICUBIC)
    starts = range(0, step * count, step)
    return [big.crop((x, y, x + VIEW, y + VIEW)) for y in starts for x in starts]
