import logging
import threading

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from lostfound.config import get_scoring_config
from lostfound.db.models import Embedding, FoundItem, LostReport, Match, Notification
from lostfound.db.session import SessionLocal
from lostfound.images import delete_image, load_saved
from lostfound.matching.extractor import can_extract, get_extractor
from lostfound.matching.search import available_items, score_items
from lostfound.matching.store import delete_features, has_features, load_features, save_features, written_text
from lostfound.notify.service import notify, was_sent

log = logging.getLogger(__name__)

# kayıtlar sırayla işlensin, aynı anda gelen ilan ve eşya birbirini kaçırmasın
_process_lock = threading.Lock()
# aynı anda verilen kararlar (onay, geri alma, kapatma, teslim) birbirini ezmesin
_decision_lock = threading.Lock()


def _open_reports(db: Session) -> list[LostReport]:
    return list(db.scalars(select(LostReport).where(LostReport.status == "open")))


def _add_match(db: Session, report: LostReport, item: FoundItem, score: float, breakdown: dict) -> bool:
    """Adayı ekler; aynı çift zaten varsa dokunmaz."""
    row = insert(Match).values(
        lost_report_id=report.id, found_item_id=item.id, score=score, breakdown=breakdown, status="suggested"
    )
    return db.execute(row.on_conflict_do_nothing()).rowcount > 0


def _match(db: Session, reports: list[LostReport], items: list[FoundItem]) -> int:
    """İlanları eşyalarla karşılaştırır, eşiği geçenleri görevliye aday bırakır."""
    threshold = get_scoring_config()["auto_match_threshold"]
    lost, found = load_features(db, reports), load_features(db, items)
    created = 0
    for report in reports:
        for item in items:
            if report.id not in lost or item.id not in found or item.found_at < report.lost_from:
                continue
            score, breakdown = score_items(lost[report.id], found[item.id], report.category, item.category)
            if score >= threshold:
                created += _add_match(db, report, item, score, breakdown)
    return created


def _process(db: Session, record: FoundItem | LostReport) -> int:
    """Modelleri çalıştırır ve eşleştirir; ikisi birlikte kaydedilir, yarım kalan açılışta tamamlanır."""
    is_report = isinstance(record, LostReport)
    with _process_lock:
        if has_features(db, record):
            return 0
        image = load_saved(record.image_path) if record.image_path else None
        features = get_extractor().extract(image, written_text(record), record.category)
        with _decision_lock:
            db.refresh(record)  # model çalışırken kapatılmış ya da silinmiş olabilir
            save_features(db, record, features)
            count = 0
            if is_report and record.status == "open":
                count = _match(db, [record], available_items(db))
            elif not is_report and record.status == "stored":
                count = _match(db, _open_reports(db), [record])
            db.commit()
    return count


def process_found_item(item_id: int) -> None:
    """Arka planda çalışır; modeller hazır değilse kaydı açılıştaki tarama tamamlar."""
    if not can_extract():
        return
    try:
        with SessionLocal() as db:
            log.info("Eşya %s: %s aday", item_id, _process(db, db.get(FoundItem, item_id)))
    except Exception:
        log.exception("Eşya %s işlenemedi", item_id)


def process_lost_report(db: Session, report: LostReport) -> int | None:
    """Aday sayısını döner; şimdi karşılaştırılamadıysa None, açılıştaki tarama tamamlar."""
    if not can_extract():
        return None
    report_id = report.id
    try:
        return _process(db, report)
    except Exception:
        db.rollback()
        log.exception("İlan %s işlenemedi", report_id)
        return None


def process_pending() -> None:
    """Uygulama kapanınca ya da modeller yüklenirken bekleyen kayıtları tamamlar."""
    with SessionLocal() as db:
        done = {t: select(Embedding.owner_id).where(Embedding.owner_type == t) for t in ("found", "lost")}
        items = select(FoundItem.id).where(FoundItem.status == "stored", FoundItem.id.not_in(done["found"]))
        reports = select(LostReport).where(LostReport.status == "open", LostReport.id.not_in(done["lost"]))
        item_ids = list(db.scalars(items))
        for report in list(db.scalars(reports)):
            process_lost_report(db, report)
    for item_id in item_ids:
        process_found_item(item_id)


def can_confirm(match: Match) -> bool:
    return (
        match.status == "suggested"
        and match.lost_report.status == "open"
        and match.found_item.status == "stored"
        and all(m.status != "confirmed" for m in match.found_item.matches)
    )


def _confirm(db: Session, match: Match) -> bool:
    """Onaylar: diğer adaylar düşer, ilan sahibine haber gider. Karar kilidi altında çağrılır."""
    if not can_confirm(match):
        return False
    match.status = "confirmed"
    match.lost_report.status = "matched"
    _drop_suggestions(db, Match.found_item_id == match.found_item_id)
    _drop_suggestions(db, Match.lost_report_id == match.lost_report_id)
    # daha önce onaylanıp geri alındıysa kişiye yeniden haber verilsin
    db.execute(delete(Notification).where(Notification.match_id == match.id))
    db.commit()
    # kilit bırakılmadan gönderilir, geri alma maili onay mailinin önüne geçmesin
    notify(db, match, "match_confirmed")
    return True


def confirm_match(db: Session, match: Match) -> bool:
    with _decision_lock:
        db.expire_all()  # beklerken başka görevli karar vermiş olabilir
        return _confirm(db, match)


def match_by_hand(db: Session, report: LostReport, item: FoundItem) -> Match | None:
    """Görevlinin aramada bulduğu eşyayı ilanla eşleştirir; aday çıkmamış ya da elenmiş olabilir."""
    with _decision_lock:
        db.expire_all()
        lost, found = load_features(db, [report]).get(report.id), load_features(db, [item]).get(item.id)
        score, breakdown = 0.0, {}
        if lost and found:  # modeller yüklenirken gelen kayıt henüz işlenmemiş olabilir
            score, breakdown = score_items(lost, found, report.category, item.category)
        _add_match(db, report, item, score, breakdown)
        match = db.scalar(select(Match).where(Match.lost_report_id == report.id, Match.found_item_id == item.id))
        if match.status in ("rejected", "dropped"):
            match.status = "suggested"
        if _confirm(db, match):
            return match
        db.rollback()  # uygun değilse çift hiç eklenmemiş gibi kalsın
        return None


def reject_match(db: Session, match: Match) -> bool:
    with _decision_lock:
        db.refresh(match)
        if match.status != "suggested":
            return False
        match.status = "rejected"
        db.commit()
    return True


def undo_match(db: Session, match: Match) -> bool:
    """Yanlış onayı geri alır; düşen adaylar döner, bu arada gelen kayıtlar da karşılaştırılır."""
    with _decision_lock:
        db.expire_all()
        report, item = match.lost_report, match.found_item
        if match.status != "confirmed" or item.status != "stored":
            return False
        match.status, report.status = "rejected", "open"
        db.flush()
        _bring_back(db, (Match.found_item_id == item.id) | (Match.lost_report_id == report.id), "dropped")
        _match(db, [report], available_items(db))
        _match(db, _open_reports(db), [item])
        db.commit()
        # onay maili hiç gitmediyse düzeltme maili de gerekmez
        if was_sent(db, match, "match_confirmed"):
            notify(db, match, "match_cancelled")
    return True


def restore_rejected(db: Session, report: LostReport) -> int:
    """Yanlışlıkla elenen adayları yeniden görevliye gösterir."""
    with _decision_lock:
        db.expire_all()
        count = _bring_back(db, Match.lost_report_id == report.id, "rejected")
        db.commit()
    return count


def resend_mail(db: Session, match: Match) -> bool:
    with _decision_lock:
        db.refresh(match)
        return match.status == "confirmed" and notify(db, match, "match_confirmed")


def mark_returned(db: Session, item: FoundItem) -> bool:
    with _decision_lock:
        db.expire_all()
        if item.status != "stored":
            return False
        item.status = "returned"
        for match in item.matches:
            if match.status == "confirmed":
                match.lost_report.status = "closed"
        _drop_suggestions(db, Match.found_item_id == item.id)
        db.commit()
    return True


def close_report(db: Session, report: LostReport) -> bool:
    with _decision_lock:
        db.refresh(report)
        if report.status != "open":
            return False
        report.status = "closed"
        _drop_suggestions(db, Match.lost_report_id == report.id)
        db.commit()
    return True


def can_delete(report: LostReport) -> bool:
    """Kapalı ilan silinebilir; teslim edilen eşyanın kaydı kalır."""
    return report.status == "closed" and all(m.status != "confirmed" for m in report.matches)


def delete_report(db: Session, report: LostReport) -> None:
    """İlanı fotoğrafı, vektörleri ve eşleşmeleriyle birlikte siler."""
    image = report.image_path
    match_ids = select(Match.id).where(Match.lost_report_id == report.id)
    with _decision_lock:  # o sırada işleniyorsa vektörleri geride kalmasın
        db.execute(delete(Notification).where(Notification.match_id.in_(match_ids)))
        db.execute(delete(Match).where(Match.lost_report_id == report.id))
        delete_features(db, report)
        db.execute(delete(LostReport).where(LostReport.id == report.id))
        db.commit()
    if image:
        delete_image(image)


def _drop_suggestions(db: Session, condition) -> None:
    # görevlinin elediği rejected, kendiliğinden düşen dropped
    db.execute(update(Match).where(condition, Match.status == "suggested").values(status="dropped"))


def _bring_back(db: Session, condition, status: str) -> int:
    """Düşmüş ya da elenmiş adaylardan hâlâ uygun olanları yeniden önerir."""
    count = 0
    for match in db.scalars(select(Match).where(condition, Match.status == status)).all():
        match.status = "suggested"
        if can_confirm(match):
            count += 1
        else:
            match.status = status
    return count
