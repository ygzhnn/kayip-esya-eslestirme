from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, Request, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import contains_eager, selectinload

from lostfound.config import get_scoring_config
from lostfound.db.models import OTHER, FoundItem, LostReport, Match
from lostfound.images import save_image
from lostfound.matching.extractor import can_extract, get_extractor
from lostfound.matching.scorer import Features
from lostfound.matching.search import search_items
from lostfound.matching.service import (
    can_delete,
    close_report,
    confirm_match,
    delete_report,
    mark_returned,
    match_by_hand,
    process_found_item,
    reject_match,
    resend_mail,
    restore_rejected,
    undo_match,
)
from lostfound.matching.store import load_features
from lostfound.notify.service import was_sent
from lostfound.web.deps import (
    DbSession,
    Staff,
    check_category,
    check_text,
    fit_page,
    paginate,
    parse_date,
    read_photo,
    redirect,
    render,
)

router = APIRouter(prefix="/staff")
GROUPS_PER_PAGE = 10  # bir ilanda dört fotoğrafa kadar çıkar


def group_by_report(matches: list[Match]) -> list[dict]:
    """Her ilanın en iyi adaylarını toplar; ilk ikisi yakınsa işaretler."""
    groups: dict[int, list[Match]] = {}
    for match in matches:  # skora göre sıralı gelir
        groups.setdefault(match.lost_report_id, []).append(match)
    cfg = get_scoring_config()
    limit, gap = cfg["max_candidates"], cfg["close_score_gap"]
    return [
        {
            "report": g[0].lost_report,
            "matches": g[:limit],
            "hidden": len(g[limit:]),
            "close": len(g) > 1 and g[0].score - g[1].score <= gap,
        }
        for g in groups.values()
    ]


@router.get("/matches")
def matches(request: Request, user: Staff, db: DbSession, page: int = 1):
    def by_status(status: str, report_status: str) -> list[Match]:
        query = select(Match).join(FoundItem).join(LostReport)
        query = query.where(
            Match.status == status, FoundItem.status == "stored", LostReport.status == report_status
        )
        query = query.options(
            contains_eager(Match.found_item),
            contains_eager(Match.lost_report),
            selectinload(Match.notifications),
        )
        return list(db.scalars(query.order_by(Match.score.desc())))

    counts = {
        "stored": db.scalar(select(func.count(FoundItem.id)).where(FoundItem.status == "stored")),
        "open": db.scalar(select(func.count(LostReport.id)).where(LostReport.status == "open")),
        "returned": db.scalar(select(func.count(FoundItem.id)).where(FoundItem.status == "returned")),
    }
    groups = group_by_report(by_status("suggested", "open"))
    page, pages = fit_page(page, len(groups), GROUPS_PER_PAGE)
    return render(
        request,
        "staff_matches.html",
        user,
        groups=groups[(page - 1) * GROUPS_PER_PAGE :][:GROUPS_PER_PAGE],
        page=page,
        pages=pages,
        confirmed=by_status("confirmed", "matched"),
        counts=counts,
    )


def _get_match(db: DbSession, match_id: int, status: str) -> Match:
    match = db.get(Match, match_id)
    if match is None:
        raise HTTPException(404, "Eşleşme bulunamadı.")
    if match.status != status:
        raise HTTPException(409, "Bu eşleşme için daha önce karar verilmiş.")
    return match


def _confirmed(request: Request, db: DbSession, match: Match):
    """Onaydan sonra e-postanın gidip gitmediğini söyler."""
    if was_sent(db, match, "match_confirmed"):
        flash = f"{match.found_item.title} eşleştirildi, {match.lost_report.email} adresine e-posta gönderildi."
    else:
        flash = f"{match.found_item.title} eşleştirildi ama e-posta gönderilemedi. Aşağıdan yeniden deneyin."
    return redirect(request, "/staff/matches", flash)


@router.post("/matches/{match_id}/confirm")
def match_confirm(request: Request, match_id: int, user: Staff, db: DbSession):
    match = _get_match(db, match_id, "suggested")
    if not confirm_match(db, match):
        raise HTTPException(409, "Bu eşya ya da ilan artık uygun değil.")
    return _confirmed(request, db, match)


@router.post("/matches")
def match_create(request: Request, user: Staff, db: DbSession, report_id: int = Form(), item_id: int = Form()):
    """Aramada bulunan eşyayı ilanla eşleştirir."""
    report, item = db.get(LostReport, report_id), db.get(FoundItem, item_id)
    if report is None or item is None:
        raise HTTPException(404, "İlan ya da eşya bulunamadı.")
    match = match_by_hand(db, report, item)
    if match is None:
        raise HTTPException(409, "Bu eşya ya da ilan artık uygun değil.")
    return _confirmed(request, db, match)


@router.post("/matches/{match_id}/reject")
def match_reject(request: Request, match_id: int, user: Staff, db: DbSession):
    if not reject_match(db, _get_match(db, match_id, "suggested")):
        raise HTTPException(409, "Bu eşleşme için daha önce karar verilmiş.")
    return redirect(request, "/staff/matches", "Aday elendi. Yanlışlıkla olduysa İlanlar sayfasından geri getirin.")


@router.post("/matches/{match_id}/undo")
def match_undo(request: Request, match_id: int, user: Staff, db: DbSession):
    match = _get_match(db, match_id, "confirmed")
    if not undo_match(db, match):
        raise HTTPException(409, "Teslim edilmiş eşyanın eşleşmesi geri alınamaz.")
    flash = "Eşleşme geri alındı, ilan yeniden açık."
    if was_sent(db, match, "match_confirmed") and not was_sent(db, match, "match_cancelled"):
        flash += f" E-posta gönderilemedi, {match.lost_report.email} adresine siz haber verin."
    return redirect(request, "/staff/matches", flash)


@router.post("/matches/{match_id}/mail")
def match_mail(request: Request, match_id: int, user: Staff, db: DbSession):
    sent = resend_mail(db, _get_match(db, match_id, "confirmed"))
    return redirect(request, "/staff/matches", "E-posta gönderildi." if sent else "E-posta yine gönderilemedi.")


@router.get("/found")
def found_list(request: Request, user: Staff, db: DbSession, page: int = 1):
    query = select(FoundItem).order_by(FoundItem.status.desc(), FoundItem.id.desc())
    return render(request, "staff_found.html", user, **paginate(db, query, page))


@router.get("/found/new")
def found_form(request: Request, user: Staff):
    return render(request, "found_new.html", user, form={})


@router.post("/found/new")
def found_create(
    request: Request,
    background: BackgroundTasks,
    user: Staff,
    db: DbSession,
    title: str = Form(""),
    category: str = Form(""),
    description: str = Form(""),
    location: str = Form(""),
    found_at: str = Form(""),
    photo: UploadFile | None = File(None),
):
    form = {
        "title": title,
        "category": category,
        "description": description,
        "location": location,
        "found_at": found_at,
    }
    image = None
    try:
        image = read_photo(photo)
        if image is None:
            raise ValueError("Eşyanın fotoğrafını yükleyin.")
        item = FoundItem(
            created_by=user.id,
            title=check_text(title, "Eşya adı", 100),
            category=check_category(category),
            description=check_text(description, "Not", 1000, required=False),
            location=check_text(location, "Bulunduğu yer", 150),
            found_at=parse_date(found_at, "Bulunma tarihi"),
        )
    except ValueError as e:
        error = f"{e} Fotoğrafı da yeniden seçin." if image else str(e)
        return render(request, "found_new.html", user, 400, error=error, form=form)
    item.image_path = save_image(image)
    db.add(item)
    db.commit()
    background.add_task(process_found_item, item.id)
    return redirect(request, "/staff/found", f"{item.title} kaydedildi. Açık ilanlarla karşılaştırılıyor.")


@router.post("/found/{item_id}/returned")
def found_returned(request: Request, item_id: int, user: Staff, db: DbSession):
    item = db.get(FoundItem, item_id)
    if item is None:
        raise HTTPException(404, "Eşya bulunamadı.")
    mark_returned(db, item)
    return redirect(request, "/staff/found", f"{item.title} teslim edildi olarak işaretlendi.")


@router.get("/reports")
def reports(request: Request, user: Staff, db: DbSession, page: int = 1):
    query = select(LostReport).order_by(LostReport.status.desc(), LostReport.id.desc())
    query = query.options(selectinload(LostReport.matches))
    return render(request, "staff_reports.html", user, can_delete=can_delete, **paginate(db, query, page))


def _get_report(db: DbSession, report_id: int) -> LostReport:
    report = db.get(LostReport, report_id)
    if report is None:
        raise HTTPException(404, "İlan bulunamadı.")
    return report


@router.post("/reports/{report_id}/restore")
def report_restore(request: Request, report_id: int, user: Staff, db: DbSession):
    count = restore_rejected(db, _get_report(db, report_id))
    flash = f"{count} aday geri getirildi." if count else "Geri getirilecek uygun aday yok."
    return redirect(request, "/staff/matches", flash)


@router.post("/reports/{report_id}/close")
def report_close(request: Request, report_id: int, user: Staff, db: DbSession):
    """İlanının adresini kaybeden kişi için görevli kapatır."""
    closed = close_report(db, _get_report(db, report_id))
    return redirect(request, "/staff/reports", "İlan kapatıldı." if closed else "Bu ilan artık açık değil.")


@router.post("/reports/{report_id}/delete")
def report_delete(request: Request, report_id: int, user: Staff, db: DbSession):
    report = _get_report(db, report_id)
    if not can_delete(report):
        raise HTTPException(409, "Yalnızca teslim edilmemiş, kapalı ilanlar silinebilir.")
    delete_report(db, report)
    return redirect(request, "/staff/reports", "İlan silindi.")


def _open_report(db: DbSession, report_id: int) -> LostReport:
    report = _get_report(db, report_id)
    if report.status != "open":
        raise HTTPException(409, "Bu ilan artık açık değil.")
    return report


def _show_results(
    request: Request, user: Staff, db: DbSession, query: Features | None, form: dict, report: LostReport | None
):
    """Sonuçlar; ilan seçili değilse eşleştirmek için açık ilanlar da listelenir."""
    if query is None:
        error = "Modeller hâlâ yükleniyor, birkaç dakika sonra yeniden deneyin."
        return render(request, "search.html", user, 503, error=error, form=form, report=report)
    open_reports = select(LostReport).where(LostReport.status == "open").order_by(LostReport.id.desc())
    return render(
        request,
        "search.html",
        user,
        form=form,
        report=report,
        results=search_items(db, query, form.get("category") or None, report.category if report else None),
        reports=[] if report else list(db.scalars(open_reports)),
        rejected={m.found_item_id for m in report.matches if m.status == "rejected"} if report else set(),
    )


@router.get("/search")
def search_form(
    request: Request, user: Staff, db: DbSession, report: int | None = None, category: str | None = None
):
    """İlandan gelindiyse onun fotoğrafı ve tarifiyle, önce kendi kategorisinde arar."""
    if report is None:
        return render(request, "search.html", user, form={})
    selected = _open_report(db, report)
    if category is None and selected.category != OTHER:
        category = selected.category
    query = load_features(db, [selected]).get(selected.id)
    return _show_results(request, user, db, query, {"category": category}, selected)


@router.post("/search")
def search(
    request: Request,
    user: Staff,
    db: DbSession,
    description: str = Form(""),
    category: str = Form(""),
    photo: UploadFile | None = File(None),
    report_id: int | None = Form(None),
):
    form = {"description": description, "category": category}
    report = _open_report(db, report_id) if report_id else None
    try:
        description = check_text(description, "Tarif", 1000, required=False)
        image = read_photo(photo)
        if image is None and not description and report is None:
            raise ValueError("Arama için fotoğraf yükleyin ya da eşyayı tarif edin.")
        if category:
            check_category(category)
    except ValueError as e:
        return render(request, "search.html", user, 400, error=str(e), form=form, report=report)
    if image is None and not description:  # yalnızca ilan seçili, onun fotoğrafı ve tarifiyle ara
        query = load_features(db, [report]).get(report.id)
    else:
        kind = category or (report.category if report else "")
        query = get_extractor().extract(image, description, kind) if can_extract() else None
    return _show_results(request, user, db, query, form, report)
