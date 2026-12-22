import io
import uuid

from PIL import Image, ImageOps

from lostfound.config import get_settings

MAX_BYTES = 10 * 1024 * 1024
MAX_SIDE = 1600
MAX_PIXELS = 50_000_000  # küçük dosya da açılınca belleği doldurabilir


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
            img = ImageOps.exif_transpose(img).convert("RGB")
    except ImageError:
        raise
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as e:
        raise ImageError("Dosya açılamadı. JPG, PNG veya WEBP bir fotoğraf yükleyin.") from e
    img.thumbnail((MAX_SIDE, MAX_SIDE))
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


def delete_image(name: str) -> None:
    (get_settings().image_path / name).unlink(missing_ok=True)


def email_thumbnail(name: str) -> bytes:
    img = load_saved(name)
    img.thumbnail((480, 480))
    buffer = io.BytesIO()
    img.save(buffer, "JPEG", quality=80)
    return buffer.getvalue()
