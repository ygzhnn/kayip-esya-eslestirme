import re
from datetime import date, timedelta

from sqlalchemy import select

from lostfound.db.models import CATEGORIES, LostReport
from lostfound.notify import service as notify_service
from lostfound.web.deps import CATEGORY_ICONS, STATIC, format_day, format_days, level
from lostfound.web.routers import staff as staff_routes
from tests.conftest import add_item, add_report


def test_overview_starts_with_waiting_work(staff, outbox):
    empty = staff.get("/staff").text
    assert "Karar bekleyen eşleşme yok" in empty and "Teslim bekleyen eşya yok" in empty and "Depoda eşya yok" in empty

    add_report(), add_item(staff)
    add_report("veli@example.com", "kırmızı", description="kırmızı eldiven, tek kalmış", category="Giyim / aksesuar")
    page = staff.get("/staff").text
    assert "1 ilan kararınızı bekliyor" in page and "/staff/matches?report=1#ilan-1" in page
    unmatched = page[page.index("Adayı çıkmayan ilanlar") :]
    assert "kırmızı eldiven" in unmatched and "/staff/search?report=2" in unmatched
    assert "/staff/search?report=1" not in unmatched
    assert "Depoda 1 eşya, 2 açık ilan" in page and "category=Matara%20/%20termos" in page

    staff.post("/staff/matches/1/confirm")
    page = staff.get("/staff").text
    assert "Karar bekleyen eşleşme yok" in page and "1 eşya sahibini bekliyor" in page


def test_waiting_counts_are_in_the_menu(staff, visitor, outbox):
    def badge(url):
        return re.findall(rf'href="{url}".*?tabular-nums[^>]*>(\d+)<', staff.get("/staff/found/new").text)

    add_report(), add_item(staff), add_item(staff)  # tek ilanın iki adayı bir karar
    assert badge("/staff/matches") == ["1", "1"]  # üst menü ve telefondaki alt menü
    staff.post("/staff/matches/1/confirm")
    assert badge("/staff/handover") == ["1", "1"]
    assert "/staff/handover" not in visitor.get("/").text


def test_pickup_code_finds_the_item(staff, visitor, db, outbox):
    add_report(), add_item(staff, title="Yeşil matara")
    code = db.scalars(select(LostReport)).one().pickup_code
    find = lambda text: staff.get("/staff/handover", params={"code": text}).text  # noqa: E731
    assert "bekleyen eşya yok" in find(code) and "Yeşil matara" not in find(code)  # daha onaylanmadı

    staff.post("/staff/matches/1/confirm")
    for typed in (code, code.lower(), f" {code[:3]} {code[3:]} "):
        assert find(typed).count("Yeşil matara</h3>") == 2  # sonuçta ve listede
    for wrong in ("ZZZZZZ", code[:5], "%", "______", code + "1"):
        assert find(wrong).count("Yeşil matara</h3>") == 1 and "bekleyen eşya yok" in find(wrong)
    assert visitor.get("/staff/handover", params={"code": code}).url.path == "/login"

    page = staff.post("/staff/found/1/returned")
    assert page.url.path == "/staff/handover" and "teslim edildi olarak işaretlendi" in page.text
    assert "daha önce teslim edildi" in find(code) and "/staff/found/1/returned" not in find(code)


def test_unsent_mail_is_shown_where_it_can_be_sent_again(staff, monkeypatch):
    monkeypatch.setattr(notify_service, "send_mail", lambda *_: 1 / 0)
    add_report(), add_item(staff)
    r = staff.post("/staff/matches/1/confirm")
    assert r.url.path == "/staff/handover" and "e-posta gönderilemedi" in r.text and "Yeniden gönder" in r.text


def test_lists_are_filtered(staff, outbox):
    def titles(query=""):
        return re.findall(r"<h2[^>]*>([^<]+)</h2>", staff.get(f"/staff/found{query}").text)

    add_report(), add_item(staff, title="Yeşil matara")
    add_item(staff, "mavi", title="Mavi kalem", category="Kırtasiye")
    assert titles() == ["Mavi kalem", "Yeşil matara"]
    assert titles("?category=Kırtasiye") == ["Mavi kalem"] and titles("?category=Gözlük") == ["Bu kategoride eşya yok"]
    staff.post("/staff/matches/1/confirm")
    assert "Sahibi bulundu" in staff.get("/staff/found").text
    staff.post("/staff/found/1/returned")
    assert titles() == ["Mavi kalem"] and titles("?status=returned") == ["Yeşil matara"]
    assert titles("?status=all") == titles("?status=yok") == ["Mavi kalem", "Yeşil matara"]

    add_report("veli@example.com")

    def emails(status):
        return re.findall(r">(\w+)@example.com</p>", staff.get(f"/staff/reports?status={status}").text)

    assert emails("open") == ["veli"] and emails("closed") == ["ali"] and emails("matched") == []
    assert emails("all") == ["veli", "ali"]


def test_new_report_is_still_being_processed(staff, monkeypatch, outbox):
    monkeypatch.setattr("lostfound.web.routers.lost.process_record", lambda *_: None)
    monkeypatch.setattr(staff_routes, "can_extract", lambda: True)
    add_report()
    r = staff.get("/staff/search?report=1")
    assert r.status_code == 503 and "hâlâ inceleniyor" in r.text and "yükleniyor" not in r.text


def test_dates_and_similarity_are_written_in_words():
    today = date.today()
    assert format_day(today) == "bugün" and format_day(today - timedelta(days=1)) == "dün"
    assert format_day(date(2024, 2, 5)) == "5 Şubat 2024"
    assert format_days(date(2024, 2, 5), date(2024, 2, 5)) == "5 Şubat 2024"
    assert format_days(date(2024, 2, 5), date(2024, 2, 9)) == "5-9 Şubat 2024"
    assert format_days(date(2024, 1, 30), date(2024, 2, 1)) == "30 Ocak 2024 ile 1 Şubat 2024 arası"
    assert level(1.0) == (4, "çok benziyor") and level(0.0) == (1, "benzemiyor")
    assert [level(v)[0] for v in (0.74, 0.5, 0.49, 0.25, 0.24)] == [3, 3, 2, 2, 1]


def test_every_category_has_a_symbol():
    symbols = (STATIC / "icons.svg").read_text(encoding="utf-8")
    assert list(CATEGORY_ICONS) == list(CATEGORIES)
    assert all(f'<symbol id="{name}"' in symbols for name in CATEGORY_ICONS.values())
