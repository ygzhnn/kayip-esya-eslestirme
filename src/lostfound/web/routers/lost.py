from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from sqlalchemy import select

from lostfound.config import get_scoring_config
from lostfound.db.models import FoundItem, LostReport
from lostfound.images import save_image
from lostfound.matching.service import can_delete, close_report, delete_report, process_lost_report
from lostfound.notify.service import was_sent
from lostfound.web.deps import (
    DbSession,
    OptionalStaff,
    check_category,
    check_email,
    check_text,
    parse_date,
    read_photo,
    redirect,
    render,
    send_photo,
)

router = APIRouter(prefix="/lost")

# fotoğraf yoksa tarif en az bu kadar kelime olmalı
MIN_WORDS = get_scoring_config()["min_description_words"]


def _form_page(request: Request, user: OptionalStaff, form: dict, error: str | None = None):
    status = 400 if error else 200
    return render(request, "lost_new.html", user, status, error=error, form=form, min_words=MIN_WORDS)


@router.get("/new")
def lost_form(request: Request, user: OptionalStaff):
    return _form_page(request, user, {})


@router.post("/new")
def lost_create(
    request: Request,
    user: OptionalStaff,
    db: DbSession,
    email: str = Form(""),
    description: str = Form(""),
    category: str = Form(""),
    location: str = Form(""),
    lost_from: str = Form(""),
    lost_to: str = Form(""),
    photo: UploadFile | None = File(None),
):
    form = {
        "email": email,
        "description": description,
        "category": category,
        "location": location,
        "lost_from": lost_from,
        "lost_to": lost_to,
    }
    image = None
    try:
        image = read_photo(photo)
        report = LostReport(
            description=check_text(description, "Tarif", 1000, required=False),
            category=check_category(category),
            location=check_text(location, "Konum", 150, required=False),
            lost_from=parse_date(lost_from, "Kayıp tarihi"),
            lost_to=parse_date(lost_to or lost_from, "Bitiş tarihi"),
            email=check_email(email),
        )
        if image is None and len(report.description.split()) < MIN_WORDS:
            raise ValueError(
                f"Fotoğraf yoksa en az {MIN_WORDS} kelimeyle tarif edin: rengi, markası, üzerindeki yazı ya da çizikler."
            )
        if report.lost_to < report.lost_from:
            raise ValueError("Bitiş tarihi, başlangıçtan önce olamaz.")
    except ValueError as e:
        return _form_page(request, user, form, f"{e} Fotoğrafı da yeniden seçin." if image else str(e))

    report.image_path = save_image(image) if image else None
    db.add(report)
    db.commit()
    waiting = process_lost_report(db, report) is None
    flash = "İlanınız alındı." + (" Depodaki eşyalarla karşılaştırma birazdan yapılacak." if waiting else "")
    return redirect(request, f"/lost/{report.token}", flash)


def own_report(token: str, db: DbSession) -> LostReport:
    """Hesap olmadığı için ilanın gizli adresini bilen kişi sahibi sayılır."""
    report = db.scalar(select(LostReport).where(LostReport.token == token))
    if report is None:
        raise HTTPException(404, "İlan bulunamadı.")
    return report


OwnReport = Annotated[LostReport, Depends(own_report)]


def _confirmed_item(db: DbSession, report: LostReport) -> FoundItem | None:
    """Görevlinin onayladığı eşya; haber e-postası gitmeden ilan sahibine gösterilmez."""
    match = next((m for m in report.matches if m.status == "confirmed"), None)
    if match is None or (report.status == "matched" and not was_sent(db, match, "match_confirmed")):
        return None
    return match.found_item


@router.get("/{token}")
def lost_report(request: Request, report: OwnReport, user: OptionalStaff, db: DbSession):
    item = _confirmed_item(db, report)
    # aday çıktığı ya da onayın e-postasının gitmediği yazılmaz, ilan hâlâ aranıyor görünür
    status = "open" if report.status == "matched" and item is None else report.status
    return render(
        request, "lost_report.html", user, report=report, item=item, status=status, can_delete=can_delete(report)
    )


@router.get("/{token}/photo")
def own_photo(report: OwnReport, small: bool = False):
    return send_photo(report.image_path, small)


@router.get("/{token}/item")
def item_photo(report: OwnReport, db: DbSession, small: bool = False):
    item = _confirmed_item(db, report)
    return send_photo(item.image_path if item else None, small)


@router.post("/{token}/close")
def lost_close(request: Request, report: OwnReport, db: DbSession):
    closed = close_report(db, report)
    return redirect(request, f"/lost/{report.token}", "İlan kapatıldı." if closed else "Bu ilan artık açık değil.")


@router.post("/{token}/delete")
def lost_delete(request: Request, report: OwnReport, db: DbSession):
    if not can_delete(report):
        raise HTTPException(409, "Yalnızca teslim edilmemiş, kapalı ilanlar silinebilir.")
    delete_report(db, report)
    return redirect(request, "/lost/new", "İlan silindi.")
