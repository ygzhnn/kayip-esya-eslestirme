import io
import os
import uuid
from pathlib import Path

from PIL import Image, ImageOps

from lostfound.config import get_settings

MAX_BYTES = 10 * 1024 * 1024
MAX_SIDE = 1600
MIN_SIDE = 50  # çizgi gibi ince görseller OCR'ı bozuyor
MAX_PIXELS = 50_000_000  # küçük dosya da açılınca belleği doldurabilir
SMALL_SIDE = 560  # e-postada ve işlenmemiş kayıtlarda kullanılan kopya
ITEM_SIDE = 800  # eşyaya yakınlaştırılmış kopya


class ImageError(ValueError):
    pass


def open_upload(data: bytes) -> Image.Image:
    """Yüklenen dosyayı doğrular, yönünü düzeltir ve küçültür."""
    if len(data) > MAX_BYTES:
        raise ImageError("Fotoğraf 10 MB'tan büyük olamaz.")
    try:
        with Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as img:
            if img.width * img.height > MAX_PIXELS:
                raise ImageError("Fotoğrafın çözünürlüğü çok yüksek, en fazla 50 megapiksel olabilir.")
            scale = MAX_SIDE / max(img.size)
            img.draft("RGB", (round(img.width * scale), round(img.height * scale)))  # büyük JPEG hızlı açılsın
            img = ImageOps.exif_transpose(img)
            if img.has_transparency_data:  # saydam yerler siyah değil beyaz olsun
                img = img.convert("RGBA")
                img = Image.alpha_composite(Image.new("RGBA", img.size, "white"), img)
            img = img.convert("RGB")
    except ImageError:
        raise
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as e:
        raise ImageError("Dosya açılamadı. JPG, PNG veya WEBP bir fotoğraf yükleyin.") from e
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    if min(img.size) < MIN_SIDE:
        raise ImageError("Fotoğraf çok küçük ya da çok ince, eşya seçilemiyor.")
    return img


def save_image(img: Image.Image) -> str:
    """Konum gibi EXIF bilgileri olmadan kaydeder, dosya adını döner."""
    folder = get_settings().image_path
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex}.jpg"
    img.save(folder / name, "JPEG", quality=90)
    return name


def load_saved(name: str) -> Image.Image:
    with Image.open(get_settings().image_path / name) as img:
        return img.convert("RGB")


def _copy_path(folder: str, name: str) -> Path:
    return get_settings().image_path / folder / name


def _save_copy(img: Image.Image, path: Path, side: int) -> None:
    img.thumbnail((side, side))
    path.parent.mkdir(exist_ok=True)
    part = path.with_name(f"{uuid.uuid4().hex}.part")
    img.save(part, "JPEG", quality=85)
    os.replace(part, path)  # yarım dosya kimseye gönderilmesin


def small_copy(name: str) -> Path:
    """Fotoğrafın küçük kopyası; ilk istendiğinde oluşturulur."""
    path = _copy_path("small", name)
    if not path.exists():
        _save_copy(load_saved(name), path, SMALL_SIDE)
    return path


def _span(start: float, end: float, side: float, limit: int) -> tuple[int, int]:
    """Aralığı ortasından side kadar genişletir, fotoğrafın dışına taşırmaz."""
    side = min(side, limit)
    first = min(max((start + end - side) / 2, 0), limit - side)
    return round(first), round(first + side)


def save_item_view(name: str, img: Image.Image, box: tuple[float, float, float, float]) -> None:
    """Eşyaya yakınlaştırılmış kopya; görevli iki fotoğrafı aynı büyüklükte görür."""
    left, top, right, bottom = box[0] * img.width, box[1] * img.height, box[2] * img.width, box[3] * img.height
    side = max(right - left, bottom - top) * 1.2
    (x0, x1), (y0, y1) = _span(left, right, side, img.width), _span(top, bottom, side, img.height)
    _save_copy(img.crop((x0, y0, x1, y1)), _copy_path("item", name), ITEM_SIDE)


def item_view(name: str) -> Path | None:
    path = _copy_path("item", name)
    return path if path.exists() else None


def delete_image(name: str) -> None:
    for folder in ("small", "item", ""):
        _copy_path(folder, name).unlink(missing_ok=True)
