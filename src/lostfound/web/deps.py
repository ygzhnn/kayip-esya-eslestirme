import math
import re
from datetime import date
from pathlib import Path
from typing import Annotated

from fastapi import Depends, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from PIL import Image
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from lostfound.config import get_settings
from lostfound.db.models import CATEGORIES, FoundItem, LostReport, User
from lostfound.db.session import get_db
from lostfound.images import MAX_BYTES, open_upload, small_copy

SIGNALS = {"dino": "Görünüm", "clip_img": "Genel benzerlik", "clip_txt": "Tarif", "ocr": "Üzerindeki yazı"}
STATUS = {
    "stored": "Depoda",
    "returned": "Teslim edildi",
    "open": "Aranıyor",
    "matched": "Bulundu",
    "closed": "Kapandı",
}

STATIC = Path(__file__).parent / "static"
PAGE_SIZE = 24
EMAIL = re.compile(r"[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+")


def static_url(name: str) -> str:
    """Dosya değişince adresi de değişir, tarayıcı eskisini kullanmaz."""
    return f"/static/{name}?v={int((STATIC / name).stat().st_mtime)}"


def photo_url(record: FoundItem | LostReport, small: bool = True) -> str:
    kind = "found" if isinstance(record, FoundItem) else "lost"
    return f"/images/{kind}/{record.id}?v={record.image_path[:8]}" + ("&small=1" if small else "")


templates = Jinja2Templates(Path(__file__).parent / "templates")
templates.env.globals.update(
    categories=CATEGORIES,
    signals=SIGNALS,
    status_names=STATUS,
    today=date.today,
    static_url=static_url,
    photo_url=photo_url,
)
templates.env.filters["tarih"] = lambda d: d.strftime("%d.%m.%Y")
templates.env.filters["yuzde"] = lambda v: round(v * 100)

DbSession = Annotated[Session, Depends(get_db)]


class LoginRequired(Exception):
    pass


def sign_in(request: Request, user: User) -> None:
    request.session.clear()
    request.session.update(user_id=user.id, email=user.email)


def optional_user(request: Request, db: DbSession) -> User | None:
    user_id = request.session.get("user_id")
    user = db.get(User, user_id) if user_id else None
    # veritabanı sıfırlanırsa aynı numara başkasına geçer, eski çerez onun hesabını açmasın
    return user if user and user.email == request.session.get("email") else None


def current_user(user: Annotated[User | None, Depends(optional_user)]) -> User:
    if user is None:
        raise LoginRequired
    return user


# hesaplar yalnızca görevlilerin, giriş yapan herkes görevlidir
OptionalStaff = Annotated[User | None, Depends(optional_user)]
Staff = Annotated[User, Depends(current_user)]


def render(request: Request, name: str, user: User | None, status_code: int = 200, **context):
    context["flash"] = request.session.pop("flash", None)
    return templates.TemplateResponse(request, name, {"user": user, **context}, status_code=status_code)


def redirect(request: Request, url: str, flash: str | None = None) -> RedirectResponse:
    if flash:
        request.session["flash"] = flash
    return RedirectResponse(url, status_code=303)


def fit_page(page: int, total: int, size: int) -> tuple[int, int]:
    """Sayfa numarasını sınırlar içinde tutar, sayfa sayısıyla birlikte döner."""
    pages = max(1, math.ceil(total / size))
    return min(max(page, 1), pages), pages


def paginate(db: Session, query: Select, page: int) -> dict:
    """Listenin istenen sayfası ve sayfa sayısı."""
    total = db.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
    page, pages = fit_page(page, total, PAGE_SIZE)
    rows = db.scalars(query.offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE))
    return {"rows": list(rows), "page": page, "pages": pages}


def send_photo(name: str | None, small: bool) -> FileResponse:
    path = get_settings().image_path / name if name else None
    if path is None or not path.is_file():
        raise HTTPException(404, "Fotoğraf bulunamadı.")
    # adres fotoğrafa özel (?v=), aynı adresin içeriği değişmez
    return FileResponse(small_copy(name) if small else path, headers={"Cache-Control": "private, max-age=604800"})


def read_photo(photo: UploadFile | None) -> Image.Image | None:
    """Formdaki fotoğraf; seçilmemişse None."""
    if photo is None or not photo.filename:
        return None
    return open_upload(photo.file.read(MAX_BYTES + 1))


def parse_date(value: str, label: str) -> date:
    try:
        result = date.fromisoformat(value)
    except ValueError:
        raise ValueError(f"{label} seçin.") from None
    if result > date.today():
        raise ValueError(f"{label} ileri bir tarih olamaz.")
    return result


def check_email(value: str) -> str:
    value = value.strip()
    if len(value) > 254 or not EMAIL.fullmatch(value):
        raise ValueError("Geçerli bir e-posta adresi yazın.")
    return value


def check_category(value: str) -> str:
    if value not in CATEGORIES:
        raise ValueError("Kategori seçin.")
    return value


def check_text(value: str, label: str, limit: int, required: bool = True) -> str:
    value = value.replace("\r\n", "\n").strip()  # tarayıcı satır sonunu iki karakter yollar
    if required and not value:
        raise ValueError(f"{label} yazın.")
    if len(value) > limit:
        raise ValueError(f"{label} en fazla {limit} karakter olabilir.")
    return value
