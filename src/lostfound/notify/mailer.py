import smtplib
import ssl
from email.message import EmailMessage

from lostfound.config import get_settings

TIMEOUT = 10  # saniye; sunucu cevap vermezse görevli çok beklemesin


def send_mail(to: str, subject: str, text: str, html: str, image: bytes) -> None:
    """HTML e-posta gönderir; html içindeki cid:esya fotoğrafı gösterir."""
    cfg = get_settings()
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, cfg.mail_from, to
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    msg.get_payload()[1].add_related(image, "image", "jpeg", cid="<esya>")

    context = ssl.create_default_context()  # sunucunun sertifikası doğrulansın
    if cfg.smtp_port == 465:
        server = smtplib.SMTP_SSL(cfg.smtp_host, cfg.smtp_port, timeout=TIMEOUT, context=context)
    else:
        server = smtplib.SMTP(cfg.smtp_host, cfg.smtp_port, timeout=TIMEOUT)
    with server as smtp:
        if cfg.smtp_user:
            if cfg.smtp_port != 465:
                smtp.starttls(context=context)
            smtp.login(cfg.smtp_user, cfg.smtp_password)
        smtp.send_message(msg)
