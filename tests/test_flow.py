import io
import ssl
from datetime import date, timedelta
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select, update

from lostfound.config import get_settings
from lostfound.db.models import Embedding, FoundItem, LostReport, Match, Notification
from lostfound.db.session import SessionLocal
from lostfound.matching import service as matching_service
from lostfound.notify import mailer
from lostfound.notify import service as notify_service
from lostfound.web.main import app
from tests.conftest import PASSWORD, TODAY, FakeExtractor, add_item, add_report, photo


def test_candidates_are_visible_only_to_staff(login, db, outbox):
    member, staff = login("ali@example.com"), login("gorevli@example.com", "staff")
    add_report(member)
    add_item(staff, title="Çizikli termos", location="Kuzey bahçesi")
    match = db.scalars(select(Match)).one()
    photo_url = f"/images/found/{match.found_item_id}"

    assert outbox == []
    page = member.get("/me/reports").text
    assert "görevli kontrolü bekleniyor" in page
    assert not any(s in page for s in ("Çizikli termos", "Kuzey bahçesi", "/images/found/", "benzer</span>"))
    assert member.get(photo_url).status_code == 404
    assert member.get("/staff/search").status_code == 403
    assert "Çizikli termos" in staff.get("/staff/matches").text

    staff.post(f"/staff/matches/{match.id}/confirm")
    assert outbox == [("ali@example.com", "Eşyanızı teslim alabilirsiniz")]
    db.refresh(match)
    notify_service.notify(db, match, "match_confirmed")
    assert len(outbox) == 1  # aynı mail iki kez gitmez
    assert "Çizikli termos" in member.get("/me/reports").text
    assert member.get(photo_url).status_code == 200
    assert login("veli@example.com").get(photo_url).status_code == 404


def test_staff_sees_best_three(login, db, outbox):
    staff = login("gorevli@example.com", "staff")
    for n in range(4):
        add_item(staff, title=f"Aday {n}")
    add_report(login("ali@example.com"))
    page = staff.get("/staff/matches").text
    assert page.count("Bununla eşleştir") == 3
    assert "1 aday var" in page
    shown = next(m for m in db.scalars(select(Match)) if f"/staff/matches/{m.id}/reject" in page)
    page = staff.post(f"/staff/matches/{shown.id}/reject").text
    assert page.count("Bununla eşleştir") == 3
    assert "1 aday var" not in page


def test_different_item_does_not_match(login, db, outbox):
    add_report(login("ali@example.com"), "kırmızı")
    add_item(login("gorevli@example.com", "staff"), "mavi")
    assert db.scalars(select(Match)).all() == []
    assert outbox == []


def test_item_found_before_loss_does_not_match(login, db, outbox):
    add_report(login("ali@example.com"))
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    add_item(login("gorevli@example.com", "staff"), found_at=yesterday)
    assert db.scalars(select(Match)).all() == []


def test_new_report_finds_stored_item_without_mail(login, db, outbox):
    add_item(login("gorevli@example.com", "staff"))
    r = add_report(login("ali@example.com"))
    assert "görevli kontrol edecek" in r.text
    assert outbox == []


def test_confirm_and_return(login, db, outbox):
    ali, veli = login("ali@example.com"), login("veli@example.com")
    staff = login("gorevli@example.com", "staff")
    add_report(ali), add_report(veli), add_item(staff)
    first, second = db.scalars(select(Match).order_by(Match.id)).all()
    outbox.clear()

    assert staff.post(f"/staff/matches/{first.id}/confirm").status_code == 200
    assert outbox == [("ali@example.com", "Eşyanızı teslim alabilirsiniz")]
    # aynı eşya ikinci kişiye onaylanamaz, aramada da görünmez
    assert staff.post(f"/staff/matches/{second.id}/confirm").status_code == 409
    assert "Bu aramaya uygun eşya yok" in staff.post("/staff/search", data={"description": "yeşil"}).text

    staff.post(f"/staff/found/{first.found_item_id}/returned")
    db.expire_all()
    assert db.get(FoundItem, first.found_item_id).status == "returned"
    assert [r.status for r in db.scalars(select(LostReport).order_by(LostReport.id))] == ["closed", "open"]


def test_mail_failure_keeps_match(login, db, monkeypatch):
    def fail(*_):
        raise OSError("sunucu yok")

    monkeypatch.setattr(notify_service, "send_mail", fail)
    add_report(login("ali@example.com"))
    staff = login("gorevli@example.com", "staff")
    add_item(staff)
    match = db.scalars(select(Match)).one()
    staff.post(f"/staff/matches/{match.id}/confirm")
    db.refresh(match)
    assert match.status == "confirmed"
    assert db.scalars(select(Notification)).one().error == "sunucu yok"
    assert "Yeniden gönder" in staff.get("/staff/matches").text
    assert "yine gönderilemedi" in staff.post(f"/staff/matches/{match.id}/mail").text

    sent = []
    monkeypatch.setattr(notify_service, "send_mail", lambda to, *_: sent.append(to))
    assert "Yeniden gönder" not in staff.post(f"/staff/matches/{match.id}/mail").text
    assert sent == ["ali@example.com"]


def test_roles_and_ownership(login, db, outbox):
    ali, veli = login("ali@example.com"), login("veli@example.com")
    staff = login("gorevli@example.com", "staff")
    add_report(ali)
    report = db.scalars(select(LostReport)).one()

    assert ali.get("/staff/matches").status_code == 403
    assert add_item(ali).status_code == 403
    assert veli.get(f"/images/lost/{report.id}").status_code == 404
    assert ali.get(f"/images/lost/{report.id}").status_code == 200
    assert staff.get(f"/images/lost/{report.id}").status_code == 200
    assert veli.post(f"/lost/{report.id}/close").status_code == 404
    assert TestClient(app).get("/staff/search", follow_redirects=False).headers["location"] == "/login"
    for page in ("/staff/matches", "/staff/found", "/staff/found/new", "/staff/reports", "/staff/search"):
        assert staff.get(page).status_code == 200


def test_delete_closed_report(login, db, outbox):
    ali, veli = login("ali@example.com"), login("veli@example.com")
    add_report(ali), add_report(veli)
    add_item(login("gorevli@example.com", "staff"))
    report, other = db.scalars(select(LostReport).order_by(LostReport.id)).all()
    image = get_settings().image_path / report.image_path
    url = f"/lost/{report.id}"

    assert ali.post(f"{url}/delete").status_code == 409  # önce kapatılmalı
    ali.post(f"{url}/close")
    assert veli.post(f"{url}/delete").status_code == 404
    assert image.exists()
    assert "İlan silindi" in ali.post(f"{url}/delete").text

    db.expire_all()
    assert not image.exists()
    assert [r.id for r in db.scalars(select(LostReport))] == [other.id]
    assert [m.lost_report_id for m in db.scalars(select(Match))] == [other.id]
    assert {e.owner_id for e in db.scalars(select(Embedding).where(Embedding.owner_type == "lost"))} == {other.id}


def test_returned_report_is_kept(login, db, outbox):
    ali, staff = login("ali@example.com"), login("gorevli@example.com", "staff")
    add_report(ali), add_item(staff)
    match = db.scalars(select(Match)).one()
    staff.post(f"/staff/matches/{match.id}/confirm")
    staff.post(f"/staff/found/{match.found_item_id}/returned")
    assert "/delete" not in ali.get("/me/reports").text
    assert ali.post(f"/lost/{match.lost_report_id}/delete").status_code == 409


def test_close_candidates_show_warning(login, outbox):
    staff = login("gorevli@example.com", "staff")
    add_report(login("ali@example.com"))
    add_item(staff)
    assert "birbirine çok benziyor" not in staff.get("/staff/matches").text
    add_item(staff)
    page = staff.get("/staff/matches").text
    assert page.count("birbirine çok benziyor") == 1
    assert page.count("ali arıyor") == 1


def test_search_orders_by_similarity(login, outbox):
    staff = login("gorevli@example.com", "staff")
    for color in ("turkuaz", "mavi", "yeşil"):
        add_item(staff, color, title=f"Renk {color}")
    text = staff.post("/staff/search", files=photo("yeşil")).text
    assert text.index("Renk yeşil") < text.index("Renk turkuaz")
    assert "Renk mavi" not in text


def test_form_errors(login, db):
    ali = login("ali@example.com")
    bad_file = {"photo": ("a.jpg", b"resim degil", "image/jpeg")}
    data = {"category": "Diğer", "lost_from": TODAY}
    assert "Dosya açılamadı" in ali.post("/lost/new", data=data, files=bad_file).text
    assert "tarif edin" in ali.post("/lost/new", data=data).text
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    assert "ileri bir tarih" in add_report(ali, lost_from=tomorrow).text
    assert db.scalars(select(LostReport)).all() == []


def test_register_and_login():
    client = TestClient(app)
    form = {"name": "Ayşe", "email": "Ayse@Example.com", "password": PASSWORD}
    assert "En az 8" in client.get("/register").text
    assert "en az 8" in client.post("/register", data=form | {"password": "kisa"}).text
    assert "Hesabınız açıldı" in client.post("/register", data=form | {"role": "staff"}).text
    assert client.get("/staff/matches").status_code == 403
    client.post("/logout")
    assert "bir hesap var" in client.post("/register", data=form).text
    assert client.post("/login", data={"email": form["email"], "password": "yanlis-sifre"}).status_code == 400
    assert client.post("/login", data={"email": "ayse@example.com", "password": PASSWORD}).status_code == 200


def test_undo_wrong_match(login, db, outbox):
    ali, veli = login("ali@example.com"), login("veli@example.com")
    staff = login("gorevli@example.com", "staff")
    add_report(ali), add_report(veli), add_item(staff), add_item(staff)
    matches = {(m.lost_report_id, m.found_item_id): m for m in db.scalars(select(Match))}
    wrong = matches[1, 1]
    staff.post(f"/staff/matches/{matches[2, 2].id}/reject")
    staff.post(f"/staff/matches/{wrong.id}/confirm")
    outbox.clear()

    assert ali.post(f"/staff/matches/{wrong.id}/undo").status_code == 403
    assert "geri alındı" in staff.post(f"/staff/matches/{wrong.id}/undo").text
    assert outbox == [("ali@example.com", "Eşleşme geri alındı")]
    db.expire_all()
    # onayla düşenler döner, görevlinin elediği dönmez
    assert {k: m.status for k, m in matches.items()} == {
        (1, 1): "rejected",
        (1, 2): "suggested",
        (2, 1): "suggested",
        (2, 2): "rejected",
    }
    assert ali.get("/images/found/1").status_code == 404
    assert staff.post(f"/staff/matches/{wrong.id}/undo").status_code == 409


def test_stale_confirm_is_refused(login, db, outbox):
    ali, veli = login("ali@example.com"), login("veli@example.com")
    staff = login("gorevli@example.com", "staff")
    add_report(ali), add_report(veli), add_item(staff)
    first, second = db.scalars(select(Match).order_by(Match.id)).all()
    staff.post(f"/staff/matches/{first.id}/confirm")
    assert second.status == "suggested"  # bu oturum eski durumu görüyor
    assert matching_service.confirm_match(db, second) is False
    assert len(outbox) == 1


def test_closed_report_gets_no_candidates(login, db, outbox):
    ali, staff = login("ali@example.com"), login("gorevli@example.com", "staff")
    add_report(ali, "kırmızı"), add_item(staff)
    ali.post("/lost/1/close")
    db.add(Match(lost_report_id=1, found_item_id=1, score=0.9, breakdown={}))
    db.commit()
    assert "ali arıyor" not in staff.get("/staff/matches").text
    assert staff.post("/staff/matches/1/confirm").status_code == 409


def test_report_closed_while_model_runs(login, db, outbox, monkeypatch):
    class SlowExtractor(FakeExtractor):
        def extract(self, *args):
            with SessionLocal() as other:
                other.execute(update(LostReport).values(status="closed"))
                other.commit()
            return super().extract(*args)

    add_item(login("gorevli@example.com", "staff"))
    monkeypatch.setattr(matching_service, "get_extractor", SlowExtractor)
    add_report(login("ali@example.com"))
    assert db.scalars(select(Match)).all() == []


def test_startup_completes_interrupted_matching(login, db, outbox, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(matching_service, "_match", lambda *_: 1 / 0)
        assert "birazdan yapılacak" in add_report(login("ali@example.com")).text
        add_item(login("gorevli@example.com", "staff"))
    assert db.scalars(select(Match)).all() == []
    matching_service.process_pending()
    matching_service.process_pending()
    assert len(db.scalars(select(Match)).all()) == 1


def test_huge_image_is_refused(login):
    buffer = io.BytesIO()
    Image.new("1", (8000, 8000)).save(buffer, "PNG")
    files = {"photo": ("a.png", buffer.getvalue(), "image/png")}
    data = {"category": "Diğer", "lost_from": TODAY}
    assert "çözünürlüğü çok yüksek" in login("ali@example.com").post("/lost/new", data=data, files=files).text


def test_line_thin_image_is_refused(login):
    buffer = io.BytesIO()
    Image.new("RGB", (1600, 1)).save(buffer, "PNG")
    files = {"photo": ("a.png", buffer.getvalue(), "image/png")}
    data = {"category": "Diğer", "lost_from": TODAY}
    assert "çok ince" in login("ali@example.com").post("/lost/new", data=data, files=files).text


def test_login_is_throttled(login):
    login("ali@example.com"), login("veli@example.com")
    client = TestClient(app)
    wrong = {"email": "ali@example.com", "password": "yanlis-sifre"}
    assert [client.post("/login", data=wrong).status_code for _ in range(11)] == [400] * 10 + [429]
    assert client.post("/login", data=wrong | {"password": PASSWORD}).status_code == 429
    assert client.post("/login", data={"email": "veli@example.com", "password": PASSWORD}).status_code == 200


def test_mail_server_certificate_is_checked(monkeypatch):
    contexts = []

    server = MagicMock()
    server.__enter__.return_value.starttls = lambda context: contexts.append(context)
    monkeypatch.setattr(mailer.smtplib, "SMTP", lambda *_, **__: server)
    settings = get_settings().model_copy(update={"smtp_port": 587, "smtp_user": "a", "smtp_password": "b"})
    monkeypatch.setattr(mailer, "get_settings", lambda: settings)
    mailer.send_mail("ali@example.com", "Konu", "metin", "<p>metin</p>", b"resim")
    assert contexts[0].verify_mode == ssl.CERT_REQUIRED and contexts[0].check_hostname
