from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, Request, UploadFile
from sqlalchemy import Select, func, select
from sqlalchemy.orm import selectinload

from lostfound.config import get_scoring_config
from lostfound.db.models import CATEGORIES, OTHER, FoundItem, LostReport, Match
from lostfound.images import save_image
from lostfound.matching.desk import find_by_code, pickups, reports_without_candidate, stored_by_category, suggestions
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
    process_record,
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
RECENT_ITEMS = 6  # genel bakışta görünen son eşyalar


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


def filter_status(query: Select, model: type[FoundItem] | type[LostReport], status: str) -> Select:
    """Sekmedeki durum; "all" ya da tanınmayan bir değer hepsini gösterir."""
    known = {"stored", "returned"} if model is FoundItem else {"open", "matched", "closed"}
    return query.where(model.status == status) if status in known else query


def count_by_status(db: DbSession, model: type[FoundItem] | type[LostReport]) -> dict[str, int]:
    return dict(db.execute(select(model.status, func.count(model.id)).group_by(model.status)).all())


@router.get("")
def overview(request: Request, user: Staff, db: DbSession):
    """Görevlinin ana sayfası: önce karar ve teslim bekleyenler, sonra depo."""
    recent = select(FoundItem).where(FoundItem.status == "stored").order_by(FoundItem.id.desc()).limit(RECENT_ITEMS)
    return render(
        request,
        "staff_home.html",
        user,
        groups=group_by_report(suggestions(db)),
        pickups=pickups(db),
        unmatched=reports_without_candidate(db),
        open_reports=count_by_status(db, LostReport).get("open", 0),
        stored=stored_by_category(db),
        recent=list(db.scalars(recent)),
    )


@router.get("/matches")
def matches(request: Request, user: Staff, db: DbSession, page: int | None = None, report: int | None = None):
    groups = group_by_report(suggestions(db))
    if page is None:  # ilanın adresiyle gelindiyse onun bulunduğu sayfa açılır
        index = next((n for n, g in enumerate(groups) if g["report"].id == report), 0)
        page = index // GROUPS_PER_PAGE + 1
    page, pages = fit_page(page, len(groups), GROUPS_PER_PAGE)
    shown = groups[(page - 1) * GROUPS_PER_PAGE :][:GROUPS_PER_PAGE]
    open_reports = db.scalar(select(func.count(LostReport.id)).where(LostReport.status == "open"))
    return render(
        request, "staff_matches.html", user, groups=shown, page=page, pages=pages, open_reports=open_reports
    )


@router.get("/handover")
def handover(request: Request, user: Staff, db: DbSession, code: str = ""):
    """Gelen kişinin söylediği teslim koduyla eşyası bulunur."""
    code = code.strip().upper()[:20]
    return render(
        request, "staff_handover.html", user, code=code, match=find_by_code(db, code), pickups=pickups(db)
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
    title, email = match.found_item.title, match.lost_report.email
    if was_sent(db, match, "match_confirmed"):
        return redirect(request, "/staff/matches", f"{title} eşleştirildi, {email} adresine e-posta gönderildi.")
    flash = f"{title} eşleştirildi ama e-posta gönderilemedi. Aşağıdan yeniden deneyin."
    return redirect(request, "/staff/handover", flash)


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
    return redirect(request, "/staff/handover", "E-posta gönderildi." if sent else "E-posta yine gönderilemedi.")


@router.get("/found")
def found_list(
    request: Request, user: Staff, db: DbSession, page: int = 1, status: str = "stored", category: str = ""
):
    counts = count_by_status(db, FoundItem)
    query = filter_status(select(FoundItem), FoundItem, status)
    if category in CATEGORIES:
        query = query.where(FoundItem.category == category)
    query = query.order_by(FoundItem.status.desc(), FoundItem.id.desc())
    claimed = set(db.scalars(select(Match.found_item_id).where(Match.status == "confirmed")))
    context = {"status": status, "category": category, "counts": counts, "claimed": claimed}
    return render(request, "staff_found.html", user, **context, **paginate(db, query, page))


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
    background.add_task(process_record, FoundItem, item.id)
    flash = f"{item.title} kaydedildi, depo numarası {item.id:03}. Açık ilanlarla karşılaştırılıyor."
    return redirect(request, "/staff/found", flash)


@router.post("/found/{item_id}/returned")
def found_returned(request: Request, item_id: int, user: Staff, db: DbSession):
    item = db.get(FoundItem, item_id)
    if item is None:
        raise HTTPException(404, "Eşya bulunamadı.")
    mark_returned(db, item)
    claimed = any(m.status == "confirmed" for m in item.matches)
    url = "/staff/handover" if claimed else "/staff/found"
    return redirect(request, url, f"{item.title} teslim edildi olarak işaretlendi.")


@router.get("/reports")
def reports(request: Request, user: Staff, db: DbSession, page: int = 1, status: str = "open"):
    query = filter_status(select(LostReport), LostReport, status)
    query = query.order_by(LostReport.status.desc(), LostReport.id.desc()).options(selectinload(LostReport.matches))
    context = {"status": status, "counts": count_by_status(db, LostReport), "can_delete": can_delete}
    return render(request, "staff_reports.html", user, **context, **paginate(db, query, page))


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
    flash = "İlan kapatıldı." if closed else "Bu ilan artık açık değil."
    return redirect(request, "/staff/reports?status=closed", flash)


@router.post("/reports/{report_id}/delete")
def report_delete(request: Request, report_id: int, user: Staff, db: DbSession):
    report = _get_report(db, report_id)
    if not can_delete(report):
        raise HTTPException(409, "Yalnızca teslim edilmemiş, kapalı ilanlar silinebilir.")
    delete_report(db, report)
    return redirect(request, "/staff/reports?status=closed", "İlan silindi.")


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
        if report and can_extract():  # ilan az önce verildi
            error = "Bu ilanın fotoğrafı ve tarifi hâlâ inceleniyor, birkaç saniye sonra sayfayı yenileyin."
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
