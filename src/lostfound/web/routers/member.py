from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from lostfound.db.models import LostReport, Match
from lostfound.images import save_image
from lostfound.matching.service import can_delete, close_report, delete_report, process_lost_report
from lostfound.web.deps import (
    DbSession,
    Member,
    check_category,
    check_text,
    parse_date,
    read_photo,
    redirect,
    render,
)

router = APIRouter()


@router.get("/lost/new")
def lost_form(request: Request, user: Member):
    return render(request, "lost_new.html", user, form={})


@router.post("/lost/new")
def lost_create(
    request: Request,
    user: Member,
    db: DbSession,
    description: str = Form(""),
    category: str = Form(""),
    location: str = Form(""),
    lost_from: str = Form(""),
    lost_to: str = Form(""),
    photo: UploadFile | None = File(None),
):
    form = {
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
            user_id=user.id,
            description=check_text(description, "Tarif", 1000, required=False),
            category=check_category(category),
            location=check_text(location, "Konum", 150, required=False),
            lost_from=parse_date(lost_from, "Kayıp tarihi"),
            lost_to=parse_date(lost_to or lost_from, "Bitiş tarihi"),
        )
        if image is None and not report.description:
            raise ValueError("Fotoğraf yükleyin ya da eşyayı tarif edin.")
        if report.lost_to < report.lost_from:
            raise ValueError("Bitiş tarihi, başlangıçtan önce olamaz.")
    except ValueError as e:
        error = f"{e} Fotoğrafı da yeniden seçin." if image else str(e)
        return render(request, "lost_new.html", user, 400, error=error, form=form)

    report.image_path = save_image(image) if image else None
    db.add(report)
    db.commit()
    matches = process_lost_report(db, report)
    if matches is None:
        flash = "İlanınız yayında. Depodaki eşyalarla karşılaştırma birazdan yapılacak."
    elif matches:
        flash = "İlanınız yayında. Benzeyen eşyalar bulundu, görevli kontrol edecek."
    else:
        flash = "İlanınız yayında. Eşyanız bulunursa e-posta göndereceğiz."
    return redirect(request, "/me/reports", flash)


@router.get("/me/reports")
def my_reports(request: Request, user: Member, db: DbSession):
    query = select(LostReport).where(LostReport.user_id == user.id).order_by(LostReport.id.desc())
    reports = db.scalars(query.options(selectinload(LostReport.matches).joinedload(Match.found_item)))
    return render(request, "my_reports.html", user, reports=list(reports), can_delete=can_delete)


def _own_report(db: DbSession, report_id: int, user: Member) -> LostReport:
    report = db.get(LostReport, report_id)
    if report is None or report.user_id != user.id:
        raise HTTPException(404, "İlan bulunamadı.")
    return report


@router.post("/lost/{report_id}/close")
def lost_close(request: Request, report_id: int, user: Member, db: DbSession):
    report = _own_report(db, report_id, user)
    closed = close_report(db, report)
    return redirect(request, "/me/reports", "İlan kapatıldı." if closed else "Bu ilan artık açık değil.")


@router.post("/lost/{report_id}/delete")
def lost_delete(request: Request, report_id: int, user: Member, db: DbSession):
    report = _own_report(db, report_id, user)
    if not can_delete(report):
        raise HTTPException(409, "Yalnızca teslim edilmemiş, kapalı ilanlar silinebilir.")
    delete_report(db, report)
    return redirect(request, "/me/reports", "İlan silindi.")
