import logging
from datetime import datetime
from pathlib import Path

from jinja2 import Environment, FileSystemLoader
from sqlalchemy import select
from sqlalchemy.orm import Session

from lostfound.config import get_settings
from lostfound.db.models import Match, Notification
from lostfound.images import email_thumbnail
from lostfound.notify.mailer import send_mail

log = logging.getLogger(__name__)
templates = Environment(loader=FileSystemLoader(Path(__file__).parent / "templates"), autoescape=True)

MESSAGES = {
    "match_confirmed": (
        "Eşyanızı teslim alabilirsiniz",
        "Görevli, bulunan eşyanın ilanınızla eşleştiğini onayladı. Kimliğinizle kayıp eşya bürosuna gelerek "
        "eşyanızı teslim alabilirsiniz.",
    ),
}


def notify(db: Session, match: Match, kind: str) -> None:
    """Eşleşme e-postasını bir kez gönderir, sonucu kaydeder."""
    if db.scalar(select(Notification.id).where(Notification.match_id == match.id, Notification.kind == kind)):
        return
    user, item = match.lost_report.user, match.found_item
    subject, message = MESSAGES[kind]
    record = Notification(user_id=user.id, match_id=match.id, kind=kind)
    url = f"{get_settings().base_url}/me/reports"
    try:
        html = templates.get_template("match.html").render(
            subject=subject, message=message, name=user.name, item=item, url=url
        )
        text = f"Merhaba {user.name},\n\n{message}\n\n{item.title}, {item.location}\n\n{url}\n"
        send_mail(user.email, subject, text, html, email_thumbnail(item.image_path))
        record.sent_at = datetime.now()
        log.info("E-posta gönderildi: eşleşme %s (%s)", match.id, kind)
    except Exception as e:  # e-posta gitmese de eşleşme kaybolmasın
        record.error = str(e)[:300]
        log.exception("E-posta gönderilemedi: eşleşme %s", match.id)
    db.add(record)
    db.commit()
