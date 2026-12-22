from datetime import date
from pathlib import Path
from typing import Annotated

from fastapi import Depends, HTTPException, Request, UploadFile
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from PIL import Image
from sqlalchemy.orm import Session

from lostfound.db.models import CATEGORIES, User
from lostfound.db.session import get_db
from lostfound.images import MAX_BYTES, open_upload

SIGNALS = {"dino": "Görünüm", "clip_img": "Genel benzerlik", "clip_txt": "Tarif", "ocr": "Üzerindeki yazı"}
STATUS = {
    "stored": "Depoda",
    "returned": "Teslim edildi",
    "open": "Aranıyor",
    "matched": "Bulundu",
    "closed": "Kapandı",
}

templates = Jinja2Templates(Path(__file__).parent / "templates")
templates.env.globals.update(categories=CATEGORIES, signals=SIGNALS, status_names=STATUS, today=date.today)
templates.env.filters["tarih"] = lambda d: d.strftime("%d.%m.%Y")
templates.env.filters["yuzde"] = lambda v: round(v * 100)

DbSession = Annotated[Session, Depends(get_db)]


class LoginRequired(Exception):
    pass


def optional_user(request: Request, db: DbSession) -> User | None:
    user_id = request.session.get("user_id")
    return db.get(User, user_id) if user_id else None


def current_user(user: Annotated[User | None, Depends(optional_user)]) -> User:
    if user is None:
        raise LoginRequired
    return user


def require_role(role: str):
    def check(user: Annotated[User, Depends(current_user)]) -> User:
        if user.role != role:
            raise HTTPException(403, "Bu sayfayı görme yetkiniz yok.")
        return user

    return check


OptionalUser = Annotated[User | None, Depends(optional_user)]
CurrentUser = Annotated[User, Depends(current_user)]
Member = Annotated[User, Depends(require_role("user"))]
Staff = Annotated[User, Depends(require_role("staff"))]


def render(request: Request, name: str, user: User | None, status_code: int = 200, **context):
    context["flash"] = request.session.pop("flash", None)
    return templates.TemplateResponse(request, name, {"user": user, **context}, status_code=status_code)


def redirect(request: Request, url: str, flash: str | None = None) -> RedirectResponse:
    if flash:
        request.session["flash"] = flash
    return RedirectResponse(url, status_code=303)


def home_url(user: User) -> str:
    return "/staff/matches" if user.role == "staff" else "/me/reports"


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


def check_category(value: str) -> str:
    if value not in CATEGORIES:
        raise ValueError("Kategori seçin.")
    return value


def check_text(value: str, label: str, limit: int, required: bool = True) -> str:
    value = value.strip()
    if required and not value:
        raise ValueError(f"{label} yazın.")
    if len(value) > limit:
        raise ValueError(f"{label} en fazla {limit} karakter olabilir.")
    return value
