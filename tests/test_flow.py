import io
import ssl
from datetime import date, timedelta
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import delete, func, select, update

from lostfound.auth.users import create_user
from lostfound.config import get_scoring_config, get_settings
from lostfound.db.models import Embedding, FoundItem, LostReport, Match, Notification
from lostfound.db.session import SessionLocal
from lostfound.matching import service as matching_service
from lostfound.matching import store
from lostfound.notify import mailer
from lostfound.notify import service as notify_service
from lostfound.web.main import app
from tests.conftest import PASSWORD, STAFF_EMAIL, TODAY, FakeExtractor, add_item, add_report, photo, statuses


def test_candidates_are_visible_only_to_staff(staff, visitor, db, outbox):
    url = add_report().url.path
    before = visitor.get(url).text
    add_item(staff, title="Çizikli termos", location="Kuzey bahçesi")
    match = db.scalars(select(Match)).one()

    assert outbox == []
    page = visitor.get(url).text
    assert "Eşleşme olursa e-posta ile bilgilendirileceksiniz." in page
    assert page == before  # aday çıktığı sayfadan anlaşılmaz
    hidden = ("Çizikli termos", "Kuzey bahçesi", "/images/", "/item", "benzer</span>", "teslim kodu")
    assert not any(s in page for s in hidden)
    assert visitor.get(f"{url}/item").status_code == 404
    assert visitor.get(f"/images/found/{match.found_item_id}").url.path == "/login"
    assert "Çizikli termos" in staff.get("/staff/matches").text

    staff.post(f"/staff/matches/{match.id}/confirm")
    assert outbox == [("ali@example.com", "Eşyanızı teslim alabilirsiniz")]
    db.refresh(match)
    notify_service.notify(db, match, "match_confirmed")
    assert len(outbox) == 1  # aynı mail iki kez gitmez
    assert "Çizikli termos" in visitor.get(url).text
    assert visitor.get(f"{url}/item").headers["content-type"] == "image/jpeg"
    other = add_report("veli@example.com").url.path
    assert "Çizikli termos" not in visitor.get(other).text
    assert visitor.get(f"{other}/item").status_code == 404


def test_staff_sees_best_three(staff, db, outbox):
    for n in range(4):
        add_item(staff, title=f"Aday {n}")
    add_report()
    page = staff.get("/staff/matches").text
    assert page.count("Bununla eşleştir") == 3
    assert "1 aday var" in page
    shown = next(m for m in db.scalars(select(Match)) if f"/staff/matches/{m.id}/reject" in page)
    page = staff.post(f"/staff/matches/{shown.id}/reject").text
    assert page.count("Bununla eşleştir") == 3
    assert "1 aday var" not in page


def test_different_item_does_not_match(staff, db, outbox):
    add_report(color="kırmızı")
    add_item(staff, "mavi")
    assert db.scalars(select(Match)).all() == []
    assert outbox == []


def test_item_found_before_loss_does_not_match(staff, db, outbox):
    add_report()
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    add_item(staff, found_at=yesterday)
    assert db.scalars(select(Match)).all() == []


def test_new_report_finds_stored_item_without_mail(staff, db, outbox):
    add_item(staff)
    page = add_report().text
    assert "bilgilendirileceksiniz.</strong> İletiyi ali@example.com adresine" in page
    assert statuses(db) == {(1, 1): "suggested"}
    assert outbox == []


def test_confirm_and_return(staff, db, outbox):
    add_report(), add_report("veli@example.com"), add_item(staff)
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


def test_mail_failure_keeps_match(staff, visitor, db, monkeypatch):
    def fail(*_):
        raise OSError("sunucu yok")

    monkeypatch.setattr(notify_service, "send_mail", fail)
    url = add_report().url.path
    add_item(staff)
    match = db.scalars(select(Match)).one()
    staff.post(f"/staff/matches/{match.id}/confirm")
    db.refresh(match)
    assert match.status == "confirmed"
    assert db.scalars(select(Notification)).one().error == "sunucu yok"
    # e-posta gitmeden ilan sahibine bulundu denmez
    page = visitor.get(url).text
    assert "Aranıyor" in page and "bilgilendirileceksiniz" in page
    assert not any(s in page for s in ("buldu", "Bulun", "Matara</h3>", "teslim kodu", match.lost_report.pickup_code))
    assert visitor.get(f"{url}/item").status_code == 404
    assert "Yeniden gönder" in staff.get("/staff/handover").text
    assert "yine gönderilemedi" in staff.post(f"/staff/matches/{match.id}/mail").text

    sent = []
    monkeypatch.setattr(notify_service, "send_mail", lambda to, *_: sent.append(to))
    assert "Yeniden gönder" not in staff.post(f"/staff/matches/{match.id}/mail").text
    assert sent == ["ali@example.com"]
    page = visitor.get(url).text
    assert "Görevli eşyanızı buldu" in page and "Bilgileri ali@example.com adresine de gönderdik." in page
    assert visitor.get(f"{url}/item").status_code == 200


def test_staff_pages_open(staff):
    add_report(), add_item(staff)
    pages = ("/staff/matches", "/staff/found", "/staff/found/new", "/staff/reports", "/staff/search")
    for page in (*pages, "/images/lost/1", "/images/found/1"):
        assert staff.get(page, follow_redirects=False).status_code == 200


def test_delete_closed_report(staff, visitor, db, outbox):
    url = add_report().url.path
    add_report("veli@example.com"), add_item(staff)
    report, other = db.scalars(select(LostReport).order_by(LostReport.id)).all()
    image = get_settings().image_path / report.image_path

    assert visitor.post(f"{url}/delete").status_code == 409  # önce kapatılmalı
    visitor.post(f"{url}/close")
    assert image.exists()
    assert "İlan silindi" in visitor.post(f"{url}/delete").text
    assert visitor.get(url).status_code == 404

    db.expire_all()
    assert not image.exists()
    assert [r.id for r in db.scalars(select(LostReport))] == [other.id]
    assert [m.lost_report_id for m in db.scalars(select(Match))] == [other.id]
    assert {e.owner_id for e in db.scalars(select(Embedding).where(Embedding.owner_type == "lost"))} == {other.id}


def test_returned_report_is_kept(staff, visitor, db, outbox):
    url = add_report().url.path
    add_item(staff)
    match = db.scalars(select(Match)).one()
    staff.post(f"/staff/matches/{match.id}/confirm")
    staff.post(f"/staff/found/{match.found_item_id}/returned")
    page = visitor.get(url).text
    assert "Eşyanız teslim edildi" in page and "teslim kodu" not in page
    for client, page, address in ((visitor, url, url), (staff, "/staff/reports", "/staff/reports/1")):
        assert "/delete" not in client.get(page).text
        assert client.post(f"{address}/delete").status_code == 409


def test_close_candidates_show_warning(staff, outbox):
    add_report(), add_item(staff)
    assert "birbirine çok benziyor" not in staff.get("/staff/matches").text
    add_item(staff)
    page = staff.get("/staff/matches").text
    assert page.count("birbirine çok benziyor") == 1
    assert page.count(">ali@example.com</p>") == 1


def test_search_orders_by_similarity(staff, outbox):
    for color in ("turkuaz", "mavi", "yeşil"):
        add_item(staff, color, title=f"Renk {color}")
    text = staff.post("/staff/search", files=photo("yeşil")).text
    assert text.index("Renk yeşil") < text.index("Renk turkuaz")
    assert "Renk mavi" not in text


def test_report_without_photo_needs_detail(visitor, db):
    data = {"email": "ali@example.com", "category": "Matara / termos", "lost_from": TODAY}
    assert 'data-min-words="5"' in visitor.get("/lost/new").text
    page = visitor.post("/lost/new", data=data | {"description": "yeşil matara, kapağı siyah"})
    assert page.status_code == 400 and "en az 5 kelimeyle" in page.text
    assert ">yeşil matara, kapağı siyah</textarea>" in page.text  # yazdığı silinmesin
    assert "İlanınız alındı" in add_report(description="yeşil matara").text  # fotoğraf varsa kısa olabilir
    page = visitor.post("/lost/new", data=data | {"description": "yeşil matara, kapağı siyah, çizik"})
    assert "İlanınız alındı" in page.text
    assert len(db.scalars(select(LostReport)).all()) == 2


def test_description_is_compared_with_staff_note(visitor, staff, db, monkeypatch):
    monkeypatch.setitem(get_scoring_config(), "auto_match_threshold", 0.15)  # fotoğraf tutmuyor, yalnızca not
    data = {"email": "ali@example.com", "category": "Matara / termos", "lost_from": TODAY}
    visitor.post("/lost/new", data=data | {"description": "yeşil matara, kapağı siyah, altı çizik"})
    add_item(staff, "mavi", title="Yeşil matara")  # eşyanın adı puana karışmaz
    assert statuses(db) == {}
    add_item(staff, "mavi", description="yeşil, altında çizik var")
    assert statuses(db) == {(1, 2): "suggested"}
    # görevlinin kendi araması da notu görür
    text = staff.post("/staff/search", data={"description": "yeşil"}).text
    assert text.count(">Matara</h3>") == 1


def test_form_errors(visitor, db):
    bad_file = {"photo": ("a.jpg", b"resim degil", "image/jpeg")}
    data = {"email": "ali@example.com", "category": "Diğer", "lost_from": TODAY}
    assert "Dosya açılamadı" in visitor.post("/lost/new", data=data, files=bad_file).text
    assert "tarif edin" in visitor.post("/lost/new", data=data).text
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    assert "ileri bir tarih" in add_report(lost_from=tomorrow).text
    assert db.scalars(select(LostReport)).all() == []


def test_login_and_logout(staff):
    assert staff.get("/").url.path == staff.get("/login").url.path == "/staff"
    assert staff.post("/logout").url.path == "/"
    assert staff.get("/staff/matches").url.path == "/login"
    wrong = {"email": STAFF_EMAIL, "password": "yanlis-sifre"}
    assert staff.post("/login", data=wrong).status_code == 400
    assert staff.post("/login", data={"email": "yok@example.com", "password": PASSWORD}).status_code == 400
    form = {"email": f" {STAFF_EMAIL.title()} ", "password": PASSWORD}
    assert staff.post("/login", data=form).url.path == "/staff"


def test_undo_wrong_match(staff, visitor, db, outbox):
    url = add_report().url.path
    add_report("veli@example.com"), add_item(staff), add_item(staff)
    matches = {(m.lost_report_id, m.found_item_id): m for m in db.scalars(select(Match))}
    wrong = matches[1, 1]
    staff.post(f"/staff/matches/{matches[2, 2].id}/reject")
    staff.post(f"/staff/matches/{wrong.id}/confirm")
    outbox.clear()

    assert visitor.get(f"{url}/item").status_code == 200
    assert visitor.post(f"/staff/matches/{wrong.id}/undo").url.path == "/login"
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
    assert visitor.get(f"{url}/item").status_code == 404
    assert "teslim kodu" not in visitor.get(url).text
    assert staff.post(f"/staff/matches/{wrong.id}/undo").status_code == 409


def test_stale_confirm_is_refused(staff, db, outbox):
    add_report(), add_report("veli@example.com"), add_item(staff)
    first, second = db.scalars(select(Match).order_by(Match.id)).all()
    staff.post(f"/staff/matches/{first.id}/confirm")
    assert second.status == "suggested"  # bu oturum eski durumu görüyor
    assert matching_service.confirm_match(db, second) is False
    assert len(outbox) == 1


def test_closed_report_gets_no_candidates(staff, visitor, db, outbox):
    url = add_report(color="kırmızı").url.path
    add_item(staff)
    assert "İlan kapatıldı" in visitor.post(f"{url}/close").text
    db.add(Match(lost_report_id=1, found_item_id=1, score=0.9, breakdown={}))
    db.commit()
    assert "ali@example.com" not in staff.get("/staff/matches").text
    assert staff.post("/staff/matches/1/confirm").status_code == 409


def test_report_closed_while_model_runs(staff, db, outbox, monkeypatch):
    class SlowExtractor(FakeExtractor):
        def extract(self, *args):
            with SessionLocal() as other:
                other.execute(update(LostReport).values(status="closed"))
                other.commit()
            return super().extract(*args)

    add_item(staff)
    monkeypatch.setattr(matching_service, "get_extractor", SlowExtractor)
    add_report()
    assert db.scalars(select(Match)).all() == []


def test_startup_completes_interrupted_matching(staff, db, outbox, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(matching_service, "_match", lambda *_: 1 / 0)
        add_report()
        add_item(staff)
    assert db.scalars(select(Match)).all() == []
    matching_service.process_pending()
    matching_service.process_pending()
    assert len(db.scalars(select(Match)).all()) == 1


def test_records_from_the_old_version_are_processed_again(visitor, staff, db, outbox):
    add_report(), add_item(staff), add_item(staff, "mavi"), add_item(staff), add_item(staff)
    without_photo = {"email": "veli@example.com", "category": "Matara / termos", "lost_from": TODAY}
    visitor.post("/lost/new", data=without_photo | {"description": "kırmızı matara, kapağı siyah, altı çizik"})
    staff.post("/staff/matches/3/reject")
    # önceki sürümden kalmış gibi: yakın planlar ve tarifin parçaları yok, puanlar eski yöntemden
    db.execute(delete(Embedding).where(Embedding.kind.in_(("clip_tile", "clip_cut", "clip_part"))))
    db.execute(delete(Match).where(Match.id == 2))
    db.execute(update(Match).values(score=0.1, breakdown={}))
    db.add(Match(lost_report_id=1, found_item_id=2, score=0.9, breakdown={}))
    db.commit()
    store._cache.clear()

    matching_service.process_pending()
    assert statuses(db) == {(1, 1): "suggested", (1, 2): "dropped", (1, 3): "suggested", (1, 4): "rejected"}
    scores = {m.found_item_id: m.score for m in db.scalars(select(Match))}
    assert scores[1] == scores[3] == scores[4] > 0.5 > scores[2]
    count = dict(db.execute(select(Embedding.kind, func.count()).group_by(Embedding.kind)).all())
    assert (count["clip_tile"], count["clip_part"]) == (5, 2)
    assert outbox == []


def test_unusable_images_are_refused(visitor, db):
    for image, message in (
        (Image.new("1", (8000, 8000)), "çözünürlüğü çok yüksek"),
        (Image.new("RGB", (1600, 1)), "çok ince"),
    ):
        buffer = io.BytesIO()
        image.save(buffer, "PNG")
        files = {"photo": ("a.png", buffer.getvalue(), "image/png")}
        data = {"email": "ali@example.com", "category": "Diğer", "lost_from": TODAY}
        assert message in visitor.post("/lost/new", data=data, files=files).text
    assert db.scalars(select(LostReport)).all() == []


def test_login_is_throttled(staff, db):
    create_user(db, "veli@example.com", "Veli", PASSWORD)
    client = TestClient(app)
    wrong = {"email": STAFF_EMAIL, "password": "yanlis-sifre"}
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
