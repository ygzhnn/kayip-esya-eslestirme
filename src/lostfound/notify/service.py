import logging
from datetime import datetime
from pathlib import Path

from jinja2 import Environment, FileSystemLoader
from sqlalchemy import select
from sqlalchemy.orm import Session

from lostfound.config import get_settings
from lostfound.db.models import Match, Notification
from lostfound.images import item_view, small_copy
from lostfound.notify.mailer import send_mail

log = logging.getLogger(__name__)
templates = Environment(loader=FileSystemLoader(Path(__file__).parent / "templates"), autoescape=True)

MESSAGES = {
    "match_confirmed": (
        "Eşyanızı teslim alabilirsiniz",
        "Görevli, bulunan eşyanın ilanınızla eşleştiğini onayladı. Kayıp eşya bürosuna gelip görevliye "
        "aşağıdaki teslim kodunu söyleyerek eşyanızı alabilirsiniz.",
    ),
    "match_cancelled": (
        "Eşleşme geri alındı",
        "Bulunan eşyanın size ait olduğu onayı geri alındı, lütfen teslim almaya gelmeyin. İlanınız açık, "
        "eşyanızı aramaya devam ediyoruz.",
    ),
}


def was_sent(db: Session, match: Match, kind: str) -> bool:
    query = select(Notification.sent_at).where(Notification.match_id == match.id, Notification.kind == kind)
    return db.scalar(query) is not None


def notify(db: Session, match: Match, kind: str) -> bool:
    """E-postayı gönderir ve sonucu kaydeder; gitmiş olanı yeniden göndermez."""
    record = db.scalar(select(Notification).where(Notification.match_id == match.id, Notification.kind == kind))
    if record and record.sent_at:
        return True
    report, item = match.lost_report, match.found_item
    subject, message = MESSAGES[kind]
    record = record or Notification(match_id=match.id, kind=kind)
    url = f"{get_settings().base_url}/lost/{report.token}"
    code = report.pickup_code if kind == "match_confirmed" else None
    try:
        html = templates.get_template("match.html").render(
            subject=subject, message=message, code=code, item=item, url=url
        )
        parts = ["Merhaba,", message, f"Teslim kodu: {code}" if code else "", f"{item.title}, {item.location}", url]
        text = "\n\n".join(p for p in parts if p) + "\n"
        photo = item_view(item.image_path) or small_copy(item.image_path)
        send_mail(report.email, subject, text, html, photo.read_bytes())
        record.sent_at, record.error = datetime.now(), None
        log.info("E-posta gönderildi: eşleşme %s (%s)", match.id, kind)
    except Exception as e:  # e-posta gitmese de eşleşme kaybolmasın
        record.error = str(e)[:300]
        log.exception("E-posta gönderilemedi: eşleşme %s", match.id)
    db.add(record)
    db.commit()
    return record.sent_at is not None
