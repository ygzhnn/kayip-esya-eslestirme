import numpy as np
import pytest
from PIL import Image

from lostfound.embeddings.focus import GREY, VIEW, close_ups, crop, cutout, find_item, turns

ROWS, COLS = 30, 40
ITEM = (slice(8, 20), slice(22, 34))  # satırlar, sütunlar


def scene(noise=0.05):
    """Tek renk masada duran eşya: parça vektörleri ve modelin dikkati."""
    rng = np.random.default_rng(0)
    patches = np.tile(np.array([1.0, 0, 0, 0]), (ROWS, COLS, 1))
    patches[ITEM] = (0, 1.0, 0, 0)
    patches += rng.normal(0, noise, patches.shape)
    attention = rng.uniform(0, 0.1, (ROWS, COLS))
    attention[ITEM] += 1
    return (patches / np.linalg.norm(patches, axis=-1, keepdims=True)).astype(np.float32), attention.astype(np.float32)


@pytest.fixture
def photo():
    image = Image.new("RGB", (800, 600), (20, 40, 160))
    image.paste((200, 30, 30), (22 * 20, 8 * 20, 34 * 20, 20 * 20))
    return image


def test_item_is_found():
    box = find_item(*scene()).box
    assert box == pytest.approx((22 / COLS, 8 / ROWS, 34 / COLS, 20 / ROWS), abs=1.5 / ROWS)


def test_shine_on_the_item_leaves_no_hole():
    patches, attention = scene()
    patches[13:15, 27:29], attention[13:15, 27:29] = patches[0, 0], 0  # parlama, zemine benziyor
    assert find_item(patches, attention).mask[10:18, 24:32].all()


def test_whole_photo_is_used_when_nothing_stands_out():
    flat = np.full((ROWS, COLS, 4), 0.5, dtype=np.float32)
    for shape in ((ROWS, COLS), (1, COLS)):  # çok ince fotoğrafta kenar ile orta ayrılmaz
        focus = find_item(flat[: shape[0]], np.full(shape, 0.1, dtype=np.float32))
        assert focus.box == (0, 0, 1, 1) and focus.mask.all()


def test_background_is_removed_only_from_the_cutout(photo):
    focus = find_item(*scene())
    item, cut = crop(photo, focus), cutout(photo, focus)
    assert item.size == cut.size and item.width == item.height < photo.height
    middle, corner = (item.width // 2, item.height // 2), (1, 1)
    assert item.getpixel(middle) == cut.getpixel(middle) == (200, 30, 30)
    assert item.getpixel(corner) == (20, 40, 160) and cut.getpixel(corner) == GREY


def test_views_given_to_the_models(photo):
    assert [im.size for im in turns(photo)] == [(800, 600), (600, 800)] * 2
    parts = close_ups(photo, 3)
    assert len(parts) == 9 and {p.size for p in parts} == {(VIEW, VIEW)}
    assert len(close_ups(photo, 5)) == 25
