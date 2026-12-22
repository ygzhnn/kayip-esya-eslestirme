import threading
import time

from sqlalchemy import select

from lostfound.db.models import FoundItem, LostReport, Match
from lostfound.db.session import SessionLocal
from lostfound.matching import service
from lostfound.matching.store import load_features
from lostfound.notify import service as notify_service
from lostfound.web.routers import staff as staff_routes
from tests.conftest import FakeExtractor, add_item, add_report, statuses


def test_undo_compares_records_that_came_meanwhile(login, db, outbox):
    ali, veli = login("ali@example.com"), login("veli@example.com")
    staff = login("gorevli@example.com", "staff")
    add_report(ali), add_item(staff)
    staff.post("/staff/matches/1/confirm")
    # eşya ayrılmışken gelen ilan ve ilan kapalıyken gelen eşya
    add_report(veli), add_item(staff)
    assert statuses(db) == {(1, 1): "confirmed", (2, 2): "suggested"}
    staff.post("/staff/matches/1/undo")
    assert statuses(db) == {(1, 1): "rejected", (2, 2): "suggested", (2, 1): "suggested", (1, 2): "suggested"}


def test_rejected_candidate_can_be_brought_back(login, db, outbox):
    staff = login("gorevli@example.com", "staff")
    add_report(login("ali@example.com")), add_item(staff)
    assert "geri getir" not in staff.get("/staff/reports").text
    assert "Aday elendi" in staff.post("/staff/matches/1/reject").text
    assert "Elenen 1 adayı geri getir" in staff.get("/staff/reports").text
    assert "1 aday geri getirildi" in staff.post("/staff/reports/1/restore").text
    assert statuses(db) == {(1, 1): "suggested"}


def test_item_in_another_category_is_still_suggested(login, db, outbox):
    staff = login("gorevli@example.com", "staff")
    add_report(login("ali@example.com"))
    add_item(staff)
    add_item(staff, category="Elektronik")
    same, other = db.scalars(select(Match).order_by(Match.found_item_id)).all()
    assert round(same.score - other.score, 2) == 0.10
    assert staff.get("/staff/matches").text.count("Farklı kategoride kayıtlı: Elektronik") == 1


def test_mail_result_is_told_to_staff(login, db, outbox, monkeypatch):
    staff = login("gorevli@example.com", "staff")
    add_report(login("ali@example.com")), add_item(staff)
    page = staff.post("/staff/matches/1/confirm").text
    assert "ali e-postayla haberdar edildi" in page and "E-posta gönderildi, " in page

    monkeypatch.setattr(notify_service, "send_mail", lambda *_: 1 / 0)
    assert "ali@example.com adresine siz haber verin" in staff.post("/staff/matches/1/undo").text


def test_old_page_cannot_change_a_decision(login, db, outbox):
    ali, staff = login("ali@example.com"), login("gorevli@example.com", "staff")
    add_report(ali), add_item(staff)
    with SessionLocal() as stale:
        match, report = stale.get(Match, 1), stale.get(LostReport, 1)
        staff.post("/staff/matches/1/confirm")
        assert not service.reject_match(stale, match)
        assert not service.close_report(stale, report)
    assert statuses(db) == {(1, 1): "confirmed"}
    assert "artık açık değil" in ali.post("/lost/1/close").text
    assert "teslim edildi" in staff.post("/staff/found/1/returned").text
    assert not service.mark_returned(db, db.get(FoundItem, 1))
    assert not service.resend_mail(db, db.get(Match, 1)) or len(outbox) == 1


def test_report_and_item_arriving_together_are_compared(login, db, outbox, monkeypatch, caplog):
    class SlowExtractor(FakeExtractor):
        def extract(self, *args):
            time.sleep(0.05)
            return super().extract(*args)

    # model hazır değilken kaydedilsin, sonra ikisi aynı anda işlensin
    with monkeypatch.context() as m:
        m.setattr(service, "can_extract", lambda: False)
        assert "birazdan yapılacak" in add_report(login("ali@example.com")).text
        add_item(login("gorevli@example.com", "staff"))
    monkeypatch.setattr(service, "get_extractor", SlowExtractor)
    jobs = [
        threading.Thread(target=service.process_found_item, args=(1,)),
        threading.Thread(target=service.process_pending),
    ]
    [j.start() for j in jobs], [j.join() for j in jobs]
    assert statuses(db) == {(1, 1): "suggested"}
    assert not [r for r in caplog.records if r.levelname == "ERROR"]  # aynı kayıt iki kez işlenmesin


def test_deleted_report_leaves_no_vectors_behind(login, db, monkeypatch):
    ali = login("ali@example.com")
    add_report(ali), ali.post("/lost/1/close"), ali.post("/lost/1/delete")
    monkeypatch.setattr(service, "can_extract", lambda: False)
    add_report(ali)  # SQLite silinen numarayı yeniden verir
    assert load_features(db, [db.get(LostReport, 1)]) == {}


def test_search_while_models_are_loading(login, monkeypatch):
    monkeypatch.setattr(staff_routes, "can_extract", lambda: False)
    r = login("gorevli@example.com", "staff").post("/staff/search", data={"description": "yeşil"})
    assert r.status_code == 503 and "hâlâ yükleniyor" in r.text
