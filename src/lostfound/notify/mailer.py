import smtplib
from email.message import EmailMessage

from lostfound.config import get_settings


def send_mail(to: str, subject: str, text: str, html: str, image: bytes) -> None:
    """HTML e-posta gönderir; html içindeki cid:esya fotoğrafı gösterir."""
    cfg = get_settings()
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, cfg.mail_from, to
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    msg.get_payload()[1].add_related(image, "image", "jpeg", cid="<esya>")

    smtp_class = smtplib.SMTP_SSL if cfg.smtp_port == 465 else smtplib.SMTP
    with smtp_class(cfg.smtp_host, cfg.smtp_port, timeout=15) as smtp:
        if cfg.smtp_user:
            if cfg.smtp_port != 465:
                smtp.starttls()
            smtp.login(cfg.smtp_user, cfg.smtp_password)
        smtp.send_message(msg)
