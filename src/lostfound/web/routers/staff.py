from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, Request, UploadFile
from sqlalchemy import func, select

from lostfound.config import get_scoring_config
from lostfound.db.models import FoundItem, LostReport, Match
from lostfound.images import save_image
from lostfound.matching.extractor import get_extractor
from lostfound.matching.search import search_items
from lostfound.matching.service import confirm_match, mark_returned, process_found_item, undo_match
from lostfound.notify.service import notify
from lostfound.web.deps import (
    DbSession,
    Staff,
    check_category,
    check_text,
    parse_date,
    read_photo,
    redirect,
    render,
)

router = APIRouter(prefix="/staff")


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
def matches(request: Request, user: Staff, db: DbSession):
    def by_status(status: str, report_status: str) -> list[Match]:
        query = select(Match).join(FoundItem).join(LostReport)
        query = query.where(
            Match.status == status, FoundItem.status == "stored", LostReport.status == report_status
        )
        return list(db.scalars(query.order_by(Match.score.desc())))

    counts = {
        "stored": db.scalar(select(func.count(FoundItem.id)).where(FoundItem.status == "stored")),
        "open": db.scalar(select(func.count(LostReport.id)).where(LostReport.status == "open")),
        "returned": db.scalar(select(func.count(FoundItem.id)).where(FoundItem.status == "returned")),
    }
    return render(
        request,
        "staff_matches.html",
        user,
        groups=group_by_report(by_status("suggested", "open")),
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


@router.post("/matches/{match_id}/confirm")
def match_confirm(request: Request, match_id: int, user: Staff, db: DbSession):
    match = _get_match(db, match_id, "suggested")
    if not confirm_match(db, match):
        raise HTTPException(409, "Bu eşya ya da ilan artık uygun değil.")
    return redirect(request, "/staff/matches", f"Eşleşme onaylandı: {match.found_item.title}")


@router.post("/matches/{match_id}/reject")
def match_reject(request: Request, match_id: int, user: Staff, db: DbSession):
    _get_match(db, match_id, "suggested").status = "rejected"
    db.commit()
    return redirect(request, "/staff/matches", "Eşleşme reddedildi.")


@router.post("/matches/{match_id}/undo")
def match_undo(request: Request, match_id: int, user: Staff, db: DbSession):
    if not undo_match(db, _get_match(db, match_id, "confirmed")):
        raise HTTPException(409, "Teslim edilmiş eşyanın eşleşmesi geri alınamaz.")
    return redirect(request, "/staff/matches", "Eşleşme geri alındı, ilan yeniden açık.")


@router.post("/matches/{match_id}/mail")
def match_mail(request: Request, match_id: int, user: Staff, db: DbSession):
    sent = notify(db, _get_match(db, match_id, "confirmed"), "match_confirmed")
    return redirect(request, "/staff/matches", "E-posta gönderildi." if sent else "E-posta yine gönderilemedi.")


@router.get("/found")
def found_list(request: Request, user: Staff, db: DbSession):
    items = db.scalars(select(FoundItem).order_by(FoundItem.status.desc(), FoundItem.id.desc()))
    return render(request, "staff_found.html", user, items=list(items))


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
        return render(request, "found_new.html", user, 400, error=str(e), form=form)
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
    if item.status == "stored":
        mark_returned(db, item)
    return redirect(request, "/staff/found", f"{item.title} teslim edildi olarak işaretlendi.")


@router.get("/reports")
def reports(request: Request, user: Staff, db: DbSession):
    rows = db.scalars(select(LostReport).order_by(LostReport.status.desc(), LostReport.id.desc()))
    return render(request, "staff_reports.html", user, reports=list(rows))


@router.get("/search")
def search_form(request: Request, user: Staff):
    return render(request, "search.html", user, form={})


@router.post("/search")
def search(
    request: Request,
    user: Staff,
    db: DbSession,
    description: str = Form(""),
    category: str = Form(""),
    photo: UploadFile | None = File(None),
):
    form = {"description": description, "category": category}
    try:
        description = check_text(description, "Tarif", 1000, required=False)
        image = read_photo(photo)
        if image is None and not description:
            raise ValueError("Arama için fotoğraf yükleyin ya da eşyayı tarif edin.")
        if category:
            check_category(category)
    except ValueError as e:
        return render(request, "search.html", user, 400, error=str(e), form=form)
    results = search_items(db, get_extractor().extract(image, description), category or None)
    return render(request, "search.html", user, form=form, results=results)
