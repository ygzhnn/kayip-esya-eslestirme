from datetime import date, timedelta

import pytest
from sqlalchemy import select

from lostfound.config import get_scoring_config
from lostfound.db.models import Embedding, FoundItem, LostReport, Match
from lostfound.matching import service
from lostfound.web.routers import staff as staff_routes
from tests.conftest import add_item, add_report, statuses


@pytest.fixture
def no_candidates(monkeypatch):
    monkeypatch.setitem(get_scoring_config(), "auto_match_threshold", 2)


def pair(client, report_id: int, item_id: int):
    return client.post("/staff/matches", data={"report_id": report_id, "item_id": item_id})


def test_search_result_is_matched_with_a_report(staff, visitor, db, outbox, no_candidates):
    url = add_report().url.path
    add_item(staff, "turkuaz", title="Turkuaz matara"), add_item(staff, title="Yeşil matara")
    assert statuses(db) == {}
    page = staff.get("/staff/reports").text
    assert "Aday yok" in page and "/staff/search?report=1" in page
    assert "İlanları gör" in staff.get("/staff/matches").text

    page = staff.get("/staff/search?report=1").text
    assert "ali@example.com</p>" in page and page.count(">Bununla eşleştir<") == 2
    assert page.count('name="report_id" value="1"') == 2  # hem arama hem eşleştirme formunda
    assert "Turkuaz matara" not in visitor.get(url).text

    page = pair(staff, 1, 1).text
    assert "Turkuaz matara eşleştirildi, ali@example.com adresine e-posta gönderildi." in page
    assert statuses(db) == {(1, 1): "confirmed"} and [to for to, _ in outbox] == ["ali@example.com"]
    assert "Turkuaz matara" in visitor.get(url).text
    # ikisi de artık aramada çıkmaz
    assert staff.get("/staff/search?report=1").status_code == 409
    assert "Turkuaz matara" not in staff.post("/staff/search", data={"description": "yeşil"}).text


def test_visitors_cannot_match_by_hand(staff, visitor, db, outbox, no_candidates):
    add_report(), add_item(staff)
    assert visitor.get("/staff/search?report=1").url.path == pair(visitor, 1, 1).url.path == "/login"
    assert statuses(db) == {} and outbox == []


def test_unavailable_pairs_are_refused(staff, db, outbox, no_candidates):
    add_report(), add_report("veli@example.com")
    for _ in range(3):
        add_item(staff)
    assert pair(staff, 9, 1).status_code == pair(staff, 1, 9).status_code == 404
    assert staff.post("/staff/matches", data={"report_id": 1}).status_code == 400
    assert pair(staff, 1, 1).status_code == 200
    assert pair(staff, 1, 1).status_code == pair(staff, 1, 2).status_code == pair(staff, 2, 1).status_code == 409
    staff.post("/staff/found/2/returned")
    assert pair(staff, 2, 2).status_code == 409
    staff.post("/staff/reports/2/close")
    assert pair(staff, 2, 3).status_code == 409
    assert statuses(db) == {(1, 1): "confirmed"} and len(outbox) == 1


def test_item_given_to_someone_else_meanwhile_is_refused(staff, db, outbox, no_candidates):
    add_report(), add_report("veli@example.com"), add_item(staff)
    report, item = db.get(LostReport, 2), db.get(FoundItem, 1)
    assert item.matches == []  # bu oturum eski durumu görüyor
    pair(staff, 1, 1)
    assert service.match_by_hand(db, report, item) is None
    assert statuses(db) == {(1, 1): "confirmed"} and len(outbox) == 1


def test_rejected_item_is_marked_but_can_be_matched(staff, db, outbox):
    add_report(), add_item(staff)
    staff.post("/staff/matches/1/reject")
    assert "daha önce elendi" in staff.get("/staff/search?report=1").text
    pair(staff, 1, 1)
    assert statuses(db) == {(1, 1): "confirmed"} and len(outbox) == 1


def test_other_suggestions_drop_and_return_after_undo(staff, db, outbox):
    add_report(), add_item(staff), add_item(staff, "kırmızı")
    assert statuses(db) == {(1, 1): "suggested"}
    pair(staff, 1, 2)
    assert statuses(db) == {(1, 1): "dropped", (1, 2): "confirmed"}
    staff.post("/staff/matches/2/undo")
    assert statuses(db) == {(1, 1): "suggested", (1, 2): "rejected"}


def test_mail_goes_again_when_confirmed_after_undo(staff, outbox):
    add_report(), add_item(staff)
    for _ in range(2):
        staff.post("/staff/matches/1/confirm"), staff.post("/staff/matches/1/undo")
        staff.post("/staff/reports/1/restore")
    assert [subject for _, subject in outbox] == ["Eşyanızı teslim alabilirsiniz", "Eşleşme geri alındı"] * 2


def test_staff_is_warned_about_date_and_category(staff, outbox):
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    add_report(), add_item(staff, category="Çanta", found_at=yesterday)
    page = staff.get("/staff/search?report=1&category=").text
    assert "Farklı kategoride kayıtlı: Çanta" in page and "kayıp tarihinden önce bulunmuş" in page
    assert "%90 benzer" in page  # puan Eşleşmeler sayfasındaki gibi düşer
    add_report("veli@example.com", category="Diğer")
    assert "Farklı kategoride" not in staff.get("/staff/search?report=2").text


def test_vague_report_lists_everything_in_its_category(staff, outbox):
    add_report(color="kırmızı")
    assert "bu kategoride eşya yok" in staff.get("/staff/search?report=1").text
    add_item(staff, "mavi", title="Mavi matara"), add_item(staff, "mavi", title="Mavi çanta", category="Çanta")
    # başka kategoride benzemeyen eşya hiçbirinde çıkmaz
    for page in (staff.get("/staff/search?report=1"), staff.get("/staff/search?report=1&category=")):
        assert "Mavi matara" in page.text and "%0 benzer" in page.text and "Mavi çanta" not in page.text


def test_chosen_category_is_listed_whatever_the_score(staff, outbox):
    add_item(staff, "mavi")
    query = {"description": "kırmızı"}
    assert "uygun eşya yok" in staff.post("/staff/search", data=query).text
    assert "%0 benzer" in staff.post("/staff/search", data=query | {"category": "Matara / termos"}).text


def test_search_keeps_the_report_when_repeated(staff, outbox, no_candidates):
    add_report()
    add_item(staff, title="Yeşil matara"), add_item(staff, "mavi", title="Mavi matara")
    page = staff.post("/staff/search", data={"report_id": 1, "description": "mavi"}).text
    assert "ali@example.com</p>" in page and page.index("Mavi matara") < page.index("Yeşil matara")
    page = staff.post("/staff/search", data={"report_id": 1}).text  # boş form ilanın kendisiyle arar
    assert page.index("Yeşil matara") < page.index("Mavi matara")


def test_free_search_offers_only_open_reports(staff, outbox, no_candidates):
    add_report(description="kapalı yeşil"), staff.post("/staff/reports/1/close")
    add_report(description="açık yeşil"), add_item(staff)
    page = staff.post("/staff/search", data={"description": "yeşil"}).text
    assert "açık yeşil" in page and "kapalı yeşil" not in page and ">Bununla eşleştir<" in page
    staff.post("/staff/reports/2/close")
    assert ">Bununla eşleştir<" not in staff.post("/staff/search", data={"description": "yeşil"}).text


def test_report_waiting_for_models(staff, db, outbox, monkeypatch):
    add_item(staff)
    with monkeypatch.context() as m:
        for module in (service, staff_routes):
            m.setattr(module, "can_extract", lambda: False)
        add_report()
        r = staff.get("/staff/search?report=1")
    assert r.status_code == 503 and "hâlâ yükleniyor" in r.text and "ali@example.com</p>" in r.text
    # görevli yine de eşleştirebilir, sonradan işlenince yeni aday çıkmaz
    assert pair(staff, 1, 1).status_code == 200
    service.process_pending()
    assert statuses(db) == {(1, 1): "confirmed"} and db.scalars(select(Match)).one().score == 0
    assert db.scalars(select(Embedding).where(Embedding.owner_type == "lost")).all() == []
