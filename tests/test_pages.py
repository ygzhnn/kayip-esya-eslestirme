import io
import re
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import event, select

from lostfound.config import get_settings
from lostfound.db.models import FoundItem, LostReport, Match, User
from lostfound.db.session import engine
from lostfound.images import ITEM_SIDE, SMALL_SIDE, open_upload, save_image, save_item_view
from lostfound.web import deps
from lostfound.web.main import app
from lostfound.web.routers import staff as staff_routes
from tests.conftest import add_item, add_report

WEB = Path(deps.__file__).parent


def test_error_pages_are_turkish_html(staff, monkeypatch):
    for response, status, text in (
        (staff.get("/yok"), 404, "Sayfa bulunamadı."),
        (staff.get("/images/found/abc"), 404, "Sayfa bulunamadı."),
        (staff.get("/staff/found?page=abc"), 404, "Sayfa bulunamadı."),
        (staff.post("/staff/reports"), 405, "Sayfa bulunamadı."),
        (staff.post("/staff/search", data={"photo": "dosya değil"}), 400, "Form okunamadı."),
    ):
        assert response.status_code == status and text in response.text
        assert "Çıkış" in response.text  # oturum açık görünmeli

    client = TestClient(app, raise_server_exceptions=False)
    monkeypatch.setattr(deps.templates.env, "get_template", _fail_once(deps.templates.env.get_template))
    r = client.get("/login")
    assert r.status_code == 500 and "Beklenmeyen bir sorun" in r.text
    assert client.get("/docs").status_code == client.get("/openapi.json").status_code == 404


def _fail_once(original):
    calls = []

    def get_template(*args, **kwargs):
        calls.append(1)
        return 1 / 0 if len(calls) == 1 else original(*args, **kwargs)

    return get_template


def test_old_cookie_does_not_open_another_account(staff, db):
    assert staff.get("/staff/matches", follow_redirects=False).status_code == 200
    # veritabanı sıfırlanınca 1 numara başkasının olur
    db.scalars(select(User)).one().email = "baskasi@example.com"
    db.commit()
    assert staff.get("/staff/matches", follow_redirects=False).headers["location"] == "/login"


def test_lists_are_paged(staff, monkeypatch):
    monkeypatch.setattr(deps, "PAGE_SIZE", 2)
    for n in range(3):
        add_item(staff, title=f"Eşya {n}")
    first, last = staff.get("/staff/found").text, staff.get("/staff/found?page=99").text
    assert "Eşya 2" in first and "Eşya 0" not in first and "?page=2" in first
    assert "Eşya 0" in last and "Eşya 2" not in last and "2 / 2" in last


def test_waiting_reports_are_paged(staff, outbox, monkeypatch):
    monkeypatch.setattr(staff_routes, "GROUPS_PER_PAGE", 1)
    add_item(staff)
    add_report("ali@example.com"), add_report("veli@example.com")
    owners = [re.findall(r">(\w+)@example.com</p>", staff.get(f"/staff/matches?page={n}").text) for n in (1, 2)]
    assert sorted(owners) == [["ali"], ["veli"]]
    # ilanlar sayfasındaki bağlantı ilanın bulunduğu sayfayı açar
    for number, who in ((1, "ali"), (2, "veli")):
        assert f">{who}@example.com</p>" in staff.get(f"/staff/matches?report={number}").text


def test_query_count_does_not_grow_with_rows(staff, visitor, db, outbox):
    url = add_report().url.path
    add_item(staff)
    counts = []

    def measure():
        seen = []
        listener = lambda *args: seen.append(args[2])  # noqa: E731
        event.listen(engine, "before_cursor_execute", listener)
        for page in ("", "/matches", "/handover", "/found", "/reports"):
            assert staff.get(f"/staff{page}").status_code == 200
        assert visitor.get(url).status_code == 200
        event.remove(engine, "before_cursor_execute", listener)
        counts.append(len(seen))

    staff.post("/staff/matches/1/confirm"), add_report(), add_item(staff)
    measure()
    add_report(), add_report(), add_item(staff), add_item(staff)
    first = db.scalars(select(Match).where(Match.status == "suggested")).first()
    staff.post(f"/staff/matches/{first.id}/confirm")
    measure()
    assert counts[0] == counts[1]


def test_small_photo_copy(visitor, db):
    url = add_report().url.path
    report = db.scalars(select(LostReport)).one()
    report.image_path = save_image(Image.new("RGB", (1600, 900)))
    db.commit()
    assert Image.open(io.BytesIO(visitor.get(f"{url}/photo").content)).width == 1600
    assert Image.open(io.BytesIO(visitor.get(f"{url}/photo?small=1").content)).width == SMALL_SIDE
    assert f"{url}/photo?v={report.image_path[:8]}&small=1" in visitor.get(url).text

    # model çalışınca aynı adres eşyaya yakınlaştırılmış kopyayı verir, tarayıcı eskisini saklamasın
    assert visitor.get(f"{url}/photo?small=1").headers["cache-control"] == "no-cache"
    save_item_view(report.image_path, Image.new("RGB", (1600, 900)), (0.0, 0.4, 0.2, 0.6))
    r = visitor.get(f"{url}/photo?small=1")
    assert Image.open(io.BytesIO(r.content)).size == (384, 384) and "max-age" in r.headers["cache-control"]

    copies = [get_settings().image_path / folder / report.image_path for folder in ("small", "item", "")]
    assert all(c.exists() for c in copies)
    visitor.post(f"{url}/close"), visitor.post(f"{url}/delete")
    assert not any(c.exists() for c in copies)


def test_long_item_is_not_cut_in_the_close_view(db):
    name = save_image(Image.new("RGB", (900, 1600)))
    save_item_view(name, Image.new("RGB", (900, 1600)), (0.4, 0.0, 0.6, 1.0))  # dik duran şemsiye
    view = Image.open(get_settings().image_path / "item" / name)
    assert view.size == (ITEM_SIDE * 900 // 1600, ITEM_SIDE)


def test_photo_is_turned_shrunk_and_flattened():
    buffer, exif = io.BytesIO(), Image.Exif()
    exif[0x0112] = 6  # telefon yan çekmiş
    Image.new("RGB", (4000, 3000), "red").save(buffer, "JPEG", exif=exif)
    assert open_upload(buffer.getvalue()).size == (1200, 1600)

    buffer = io.BytesIO()
    Image.new("RGBA", (60, 60), (0, 0, 0, 0)).save(buffer, "PNG")
    assert open_upload(buffer.getvalue()).getpixel((5, 5)) == (255, 255, 255)


def test_multiline_text_up_to_the_limit(db):
    text = "\r\n".join(["a" * 9] * 100)  # tarayıcıda 999, gönderilince 1098 karakter
    assert "İlanınız alındı" in add_report(description=text).text
    assert len(db.scalars(select(LostReport)).one().description) == 999


def test_photo_must_be_chosen_again_after_an_error(staff, db):
    assert "Fotoğrafı da yeniden seçin" in add_item(staff, title="").text
    assert "Fotoğrafı da yeniden seçin" in add_report(email="ali").text
    assert db.scalars(select(FoundItem)).all() == db.scalars(select(LostReport)).all() == []


def test_stylesheet_is_up_to_date():
    """Şablonda kullanılan her sınıf derlenmiş CSS'te olmalı; değilse: npm run css"""
    css = (WEB / "static" / "app.css").read_text(encoding="utf-8").replace("\\", "")
    missing = set()
    for page in (WEB / "templates").glob("*.html"):
        raw = page.read_text(encoding="utf-8")
        html = re.sub(r"\{%.*?%\}|\{\{.*?\}\}", " ", raw, flags=re.S)
        for names in re.findall(r'class="([^"]*)"', html) + re.findall(r'"((?:bg|text)-[^"]*)"', raw):
            missing |= {n for n in names.split() if f".{n}" not in css}
    assert not missing
