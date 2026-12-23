import logging
import threading

from PIL import Image
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from lostfound.config import get_scoring_config
from lostfound.db.models import Embedding, FoundItem, LostReport, Match, Notification
from lostfound.db.session import SessionLocal
from lostfound.images import delete_image, load_saved, save_item_view
from lostfound.matching.extractor import can_extract, get_extractor
from lostfound.matching.scorer import Features
from lostfound.matching.search import available_items, score_items
from lostfound.matching.store import delete_features, has_features, load_features, save_features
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


def _extract(record: FoundItem | LostReport) -> tuple[Image.Image | None, Features]:
    """Eşyanın adı karşılaştırılmaz: "Siyah kartlık" gibi genel bir ad, her siyah kartlığı öne çıkarıyor."""
    image = load_saved(record.image_path) if record.image_path else None
    stored = isinstance(record, FoundItem)
    return image, get_extractor().extract(image, record.description, record.category, stored)


def _save(db: Session, record: FoundItem | LostReport, image: Image.Image | None, features: Features) -> None:
    """Model sonucunu kaydeder; karar kilidi altında çağrılır."""
    db.refresh(record)  # model çalışırken kapatılmış ya da silinmiş olabilir
    delete_features(db, record)
    save_features(db, record, features)
    if image is not None and features.box:
        save_item_view(record.image_path, image, features.box)


def _process(db: Session, record: FoundItem | LostReport) -> int:
    """Modelleri çalıştırır ve eşleştirir; ikisi birlikte kaydedilir, yarım kalan açılışta tamamlanır."""
    with _process_lock:
        if has_features(db, record):
            return 0
        image, features = _extract(record)
        with _decision_lock:
            _save(db, record, image, features)
            count = 0
            if record.status == "open":
                count = _match(db, [record], available_items(db))
            elif record.status == "stored":
                count = _match(db, _open_reports(db), [record])
            db.commit()
    return count


def process_record(kind: type[FoundItem] | type[LostReport], record_id: int) -> None:
    """Arka planda çalışır; modeller hazır değilse kaydı açılıştaki tarama tamamlar."""
    if not can_extract():
        return
    try:
        with SessionLocal() as db:
            record = db.get(kind, record_id)
            if record is not None:
                log.info("%s %s: %s aday", kind.__name__, record_id, _process(db, record))
    except Exception:
        log.exception("%s %s işlenemedi", kind.__name__, record_id)


def process_pending() -> None:
    """Uygulama kapanınca ya da modeller yüklenirken bekleyen kayıtları tamamlar."""
    _refresh_old_records()
    with SessionLocal() as db:
        done = {t: select(Embedding.owner_id).where(Embedding.owner_type == t) for t in ("found", "lost")}
        reports = select(LostReport.id).where(LostReport.status == "open", LostReport.id.not_in(done["lost"]))
        items = select(FoundItem.id).where(FoundItem.status == "stored", FoundItem.id.not_in(done["found"]))
        waiting = [(LostReport, i) for i in db.scalars(reports)] + [(FoundItem, i) for i in db.scalars(items)]
    for kind, record_id in waiting:
        process_record(kind, record_id)


def _refresh_old_records() -> None:
    """Önceki sürümün işlediği kayıtları bugünkü yöntemle işler, kayıtlı puanları yeniler."""
    with SessionLocal() as db, _process_lock:
        old: list[FoundItem | LostReport] = []
        for kind, owner in ((FoundItem, "found"), (LostReport, "lost")):
            done = select(Embedding.owner_id).where(Embedding.owner_type == owner)
            # bugünkü yöntem fotoğraftan clip_tile, fotoğrafsız ilanın tarifinden clip_part çıkarır
            current = done.where(Embedding.kind.in_(("clip_tile", "clip_part")))
            old += db.scalars(select(kind).where(kind.id.in_(done), kind.id.not_in(current)))
        if not old:
            return
        log.info("%s kayıt yeni yöntemle yeniden işleniyor", len(old))
        for record in old:
            name = f"{type(record).__name__} {record.id}"
            try:
                image, features = _extract(record)
                with _decision_lock:
                    _save(db, record, image, features)
                    db.commit()
            except Exception:
                db.rollback()
                log.exception("%s yeniden işlenemedi", name)
        with _decision_lock:
            _rescore(db)
            db.commit()


def _rescore(db: Session) -> None:
    """Eşiğin altında kalan bekleyen aday düşer, üstüne çıkan eklenir; verilmiş kararlar değişmez."""
    db.expire_all()
    threshold = get_scoring_config()["auto_match_threshold"]
    matches = list(db.scalars(select(Match)))
    lost = load_features(db, [m.lost_report for m in matches])
    found = load_features(db, [m.found_item for m in matches])
    for match in matches:
        report, item = match.lost_report, match.found_item
        if report.id in lost and item.id in found:
            match.score, match.breakdown = score_items(
                lost[report.id], found[item.id], report.category, item.category
            )
            if match.status == "suggested" and match.score < threshold:
                match.status = "dropped"
    db.flush()
    _match(db, _open_reports(db), available_items(db))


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
