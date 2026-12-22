import logging

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from lostfound.config import get_scoring_config
from lostfound.db.models import Embedding, FoundItem, LostReport, Match, Notification, OcrText
from lostfound.db.session import SessionLocal
from lostfound.images import delete_image, load_saved
from lostfound.matching.extractor import get_extractor
from lostfound.matching.scorer import score_pair
from lostfound.matching.search import available_items, same_category
from lostfound.matching.store import load_features, save_features
from lostfound.notify.service import notify

log = logging.getLogger(__name__)


def _add_match(db: Session, report: LostReport, item: FoundItem, score: float, breakdown: dict) -> Match | None:
    exists = select(Match.id).where(Match.lost_report_id == report.id, Match.found_item_id == item.id)
    if db.scalar(exists):
        return None
    match = Match(lost_report=report, found_item=item, score=score, breakdown=breakdown)
    db.add(match)
    return match


def match_found_item(db: Session, item: FoundItem) -> list[Match]:
    """Yeni bulunan eşyayı açık ilanlarla karşılaştırır, adayları görevliye bırakır."""
    threshold = get_scoring_config()["auto_match_threshold"]
    reports = [
        r
        for r in db.scalars(select(LostReport).where(LostReport.status == "open"))
        if same_category(r.category, item.category) and item.found_at >= r.lost_from
    ]
    item_features = load_features(db, [item]).get(item.id)
    if item_features is None:
        return []
    report_features = load_features(db, reports)
    created = []
    for report in reports:
        if report.id not in report_features:
            continue
        score, breakdown = score_pair(report_features[report.id], item_features)
        if score >= threshold and (match := _add_match(db, report, item, score, breakdown)):
            created.append(match)
    db.commit()
    log.info("Eşya %s: %s ilan incelendi, %s eşleşme", item.id, len(reports), len(created))
    return created


def match_lost_report(db: Session, report: LostReport) -> list[Match]:
    """Yeni ilanı depodaki eşyalarla karşılaştırır."""
    features = load_features(db, [report]).get(report.id)
    if features is None:
        return []
    threshold = get_scoring_config()["auto_match_threshold"]
    items = [
        i for i in available_items(db) if same_category(report.category, i.category) and i.found_at >= report.lost_from
    ]
    item_features = load_features(db, items)
    created = []
    for item in items:
        if item.id not in item_features:
            continue
        score, breakdown = score_pair(features, item_features[item.id])
        if score >= threshold and (match := _add_match(db, report, item, score, breakdown)):
            created.append(match)
    db.commit()
    return created


def process_found_item(item_id: int) -> None:
    """Arka planda çalışır: model bilgilerini çıkarır ve eşleştirir."""
    try:
        with SessionLocal() as db:
            item = db.get(FoundItem, item_id)
            save_features(db, "found", item.id, get_extractor().extract(load_saved(item.image_path)))
            db.commit()
            match_found_item(db, item)
    except Exception:
        log.exception("Eşya %s işlenemedi", item_id)


def process_lost_report(db: Session, report: LostReport) -> list[Match]:
    image = load_saved(report.image_path) if report.image_path else None
    save_features(db, "lost", report.id, get_extractor().extract(image, report.description))
    db.commit()
    return match_lost_report(db, report)


def process_pending() -> None:
    """Uygulama kapanınca yarım kalan kayıtları tamamlar."""
    with SessionLocal() as db:
        done = {t: select(Embedding.owner_id).where(Embedding.owner_type == t) for t in ("found", "lost")}
        reports = list(
            db.scalars(select(LostReport).where(LostReport.status == "open", LostReport.id.not_in(done["lost"])))
        )
        item_ids = list(
            db.scalars(select(FoundItem.id).where(FoundItem.status == "stored", FoundItem.id.not_in(done["found"])))
        )
        for report in reports:
            try:
                process_lost_report(db, report)
            except Exception:
                db.rollback()
                log.exception("İlan %s işlenemedi", report.id)
    for item_id in item_ids:
        process_found_item(item_id)


def confirm_match(db: Session, match: Match) -> None:
    """Görevli onayı: aynı eşya ve ilanın diğer önerileri düşer, sahibine haber gider."""
    match.status = "confirmed"
    match.lost_report.status = "matched"
    _reject_suggestions(db, Match.found_item_id == match.found_item_id)
    _reject_suggestions(db, Match.lost_report_id == match.lost_report_id)
    db.commit()
    notify(db, match, "match_confirmed")


def mark_returned(db: Session, item: FoundItem) -> None:
    item.status = "returned"
    for match in item.matches:
        if match.status == "confirmed":
            match.lost_report.status = "closed"
    _reject_suggestions(db, Match.found_item_id == item.id)
    db.commit()


def close_report(db: Session, report: LostReport) -> None:
    report.status = "closed"
    _reject_suggestions(db, Match.lost_report_id == report.id)
    db.commit()


def can_delete(report: LostReport) -> bool:
    """Kapalı ilan silinebilir; teslim edilen eşyanın kaydı kalır."""
    return report.status == "closed" and all(m.status != "confirmed" for m in report.matches)


def delete_report(db: Session, report: LostReport) -> None:
    """İlanı fotoğrafı, vektörleri ve eşleşmeleriyle birlikte siler."""
    image = report.image_path
    match_ids = select(Match.id).where(Match.lost_report_id == report.id)
    db.execute(delete(Notification).where(Notification.match_id.in_(match_ids)))
    db.execute(delete(Match).where(Match.lost_report_id == report.id))
    for table in (Embedding, OcrText):
        db.execute(delete(table).where(table.owner_type == "lost", table.owner_id == report.id))
    db.execute(delete(LostReport).where(LostReport.id == report.id))
    db.commit()
    if image:
        delete_image(image)


def _reject_suggestions(db: Session, condition) -> None:
    for match in db.scalars(select(Match).where(condition, Match.status == "suggested")):
        match.status = "rejected"
