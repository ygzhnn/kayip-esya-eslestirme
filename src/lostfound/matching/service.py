import logging
import threading

from sqlalchemy import delete, select
from sqlalchemy.dialects.sqlite import insert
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


# iki görevli aynı anda karar verirse sırayla işlensin
_decision_lock = threading.Lock()


def _add_match(db: Session, report: LostReport, item: FoundItem, score: float, breakdown: dict) -> bool:
    """Adayı ekler; aynı çift zaten varsa dokunmaz."""
    row = insert(Match).values(
        lost_report_id=report.id, found_item_id=item.id, score=score, breakdown=breakdown, status="suggested"
    )
    return db.execute(row.on_conflict_do_nothing()).rowcount > 0


def match_found_item(db: Session, item: FoundItem) -> int:
    """Yeni bulunan eşyayı açık ilanlarla karşılaştırır, adayları görevliye bırakır."""
    threshold = get_scoring_config()["auto_match_threshold"]
    reports = [
        r
        for r in db.scalars(select(LostReport).where(LostReport.status == "open"))
        if same_category(r.category, item.category) and item.found_at >= r.lost_from
    ]
    item_features = load_features(db, [item]).get(item.id)
    if item_features is None:
        return 0
    report_features = load_features(db, reports)
    created = 0
    for report in reports:
        if report.id in report_features:
            score, breakdown = score_pair(report_features[report.id], item_features)
            if score >= threshold:
                created += _add_match(db, report, item, score, breakdown)
    db.commit()
    log.info("Eşya %s: %s ilan incelendi, %s aday", item.id, len(reports), created)
    return created


def match_lost_report(db: Session, report: LostReport) -> int:
    """Açık ilanı depodaki eşyalarla karşılaştırır."""
    db.refresh(report)  # model çalışırken ilan kapatılmış olabilir
    features = load_features(db, [report]).get(report.id)
    if features is None or report.status != "open":
        return 0
    threshold = get_scoring_config()["auto_match_threshold"]
    items = [
        i for i in available_items(db) if same_category(report.category, i.category) and i.found_at >= report.lost_from
    ]
    item_features = load_features(db, items)
    created = 0
    for item in items:
        if item.id in item_features:
            score, breakdown = score_pair(features, item_features[item.id])
            if score >= threshold:
                created += _add_match(db, report, item, score, breakdown)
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


def process_lost_report(db: Session, report: LostReport) -> int:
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
    # vektörü olup karşılaştırması yarım kalanlar
    with SessionLocal() as db:
        for report in list(db.scalars(select(LostReport).where(LostReport.status == "open"))):
            match_lost_report(db, report)


def can_confirm(match: Match) -> bool:
    return (
        match.status == "suggested"
        and match.lost_report.status == "open"
        and match.found_item.status == "stored"
        and all(m.status != "confirmed" for m in match.found_item.matches)
    )


def confirm_match(db: Session, match: Match) -> bool:
    """Görevli onayı: diğer adaylar düşer, ilan sahibine haber gider."""
    with _decision_lock:
        db.expire_all()  # beklerken başka görevli karar vermiş olabilir
        if not can_confirm(match):
            return False
        match.status = "confirmed"
        match.lost_report.status = "matched"
        _drop_suggestions(db, Match.found_item_id == match.found_item_id)
        _drop_suggestions(db, Match.lost_report_id == match.lost_report_id)
        db.commit()
    notify(db, match, "match_confirmed")
    return True


def undo_match(db: Session, match: Match) -> bool:
    """Yanlış onayı geri alır, onayla düşen adayları geri getirir."""
    with _decision_lock:
        db.expire_all()
        if match.status != "confirmed" or match.found_item.status != "stored":
            return False
        match.status = "rejected"
        match.lost_report.status = "open"
        db.flush()
        same = (Match.found_item_id == match.found_item_id) | (Match.lost_report_id == match.lost_report_id)
        for other in db.scalars(select(Match).where(same, Match.status == "dropped")):
            other.status = "suggested"
            if not can_confirm(other):
                other.status = "dropped"
        db.commit()
    # onay maili hiç gitmediyse düzeltme maili de gerekmez
    if any(n.kind == "match_confirmed" and n.sent_at for n in match.notifications):
        notify(db, match, "match_cancelled")
    return True


def mark_returned(db: Session, item: FoundItem) -> None:
    item.status = "returned"
    for match in item.matches:
        if match.status == "confirmed":
            match.lost_report.status = "closed"
    _drop_suggestions(db, Match.found_item_id == item.id)
    db.commit()


def close_report(db: Session, report: LostReport) -> None:
    report.status = "closed"
    _drop_suggestions(db, Match.lost_report_id == report.id)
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


def _drop_suggestions(db: Session, condition) -> None:
    # görevlinin elediği rejected, kendiliğinden düşen dropped
    for match in db.scalars(select(Match).where(condition, Match.status == "suggested")):
        match.status = "dropped"
