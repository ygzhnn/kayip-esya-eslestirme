"""İlan verenin hesabı yok: e-postasını yazar, ilanına gizli adresinden girer."""

import re

import pytest
from sqlalchemy import select

from lostfound.db.models import LostReport, Match
from lostfound.notify import service as notify_service
from lostfound.web.routers import images
from lostfound.web.routers import staff as staff_routes
from tests.conftest import PASSWORD, STAFF_EMAIL, add_item, add_report


@pytest.fixture
def mails(monkeypatch):
    sent = []
    monkeypatch.setattr(notify_service, "send_mail", lambda to, subject, text, html, _: sent.append((to, text, html)))
    return sent


def test_report_is_given_without_login(visitor, db):
    assert 'href="/lost/new"' in visitor.get("/").text and "/register" not in visitor.get("/login").text
    assert 'name="email"' in visitor.get("/lost/new").text
    r = add_report("Ali@Example.com")
    report = db.scalars(select(LostReport)).one()
    assert r.url.path == f"/lost/{report.token}" and len(report.token) == 32
    assert "İlanınız alındı" in r.text and "Ali@Example.com" in r.text
    assert visitor.get("/register").status_code == visitor.get("/me/reports").status_code == 404


@pytest.mark.parametrize("email", ["", "ali", "ali@example", "a@example.com,b@example.com", "a b@example.com"])
def test_report_needs_a_valid_email(db, email):
    r = add_report(email)
    assert r.status_code == 400 and "Geçerli bir e-posta adresi yazın" in r.text
    assert f'value="{email}"' in r.text  # yazılanlar formda kalır
    assert db.scalars(select(LostReport)).all() == []


def test_report_opens_only_with_its_own_address(visitor, db):
    url, other = add_report().url.path, add_report("veli@example.com").url.path
    assert url != other and "veli@example.com" not in visitor.get(url).text
    for wrong in ("/lost/1", f"/lost/{'0' * 32}", url[:-1], url + "0", url.upper().replace("LOST", "lost")):
        assert visitor.get(wrong).status_code == visitor.get(f"{wrong}/photo").status_code == 404
        assert visitor.post(f"{wrong}/close").status_code == visitor.post(f"{wrong}/delete").status_code == 404
    assert {r.status for r in db.scalars(select(LostReport))} == {"open"}


def test_every_staff_address_needs_login(visitor):
    add_report()
    routes = [*staff_routes.router.routes, *images.router.routes]
    assert len(routes) >= 18
    for route in routes:
        address = re.sub(r"{\w+}", "1", route.path)
        assert address.startswith(("/staff", "/images/"))
        for method in route.methods:
            r = visitor.request(method, address, follow_redirects=False)
            assert r.status_code == 303 and r.headers["location"] == "/login", address


def test_mail_has_the_address_and_pickup_code(staff, visitor, db, mails):
    url = add_report().url.path
    add_item(staff)
    code = db.scalars(select(LostReport)).one().pickup_code
    assert len(code) == 6
    assert "Teslim kodu" not in staff.get("/staff/matches").text  # onaydan önce kod yok
    staff.post("/staff/matches/1/confirm")
    to, text, html = mails.pop()
    assert to == "ali@example.com" and f"Teslim kodu: {code}" in text
    assert all(f"http://localhost:8000{url}" in body and code in body for body in (text, html))
    assert code in staff.get("/staff/handover").text and code in visitor.get(url).text

    staff.post("/staff/matches/1/undo")
    _, text, html = mails.pop()
    assert "Teslim kodu" not in text + html and url in text and url in html


def test_staff_closes_and_deletes_a_report(staff, visitor, db, outbox):
    url = add_report().url.path
    add_item(staff)
    assert "/staff/reports/1/delete" not in staff.get("/staff/reports").text
    assert staff.post("/staff/reports/1/delete").status_code == 409  # önce kapatılmalı
    page = staff.post("/staff/reports/1/close").text
    assert "İlan kapatıldı" in page and "/staff/reports/1/delete" in page
    assert "İlan kapandı" in visitor.get(url).text
    assert "İlan silindi" in staff.post("/staff/reports/1/delete").text
    assert visitor.get(url).status_code == staff.post("/staff/reports/1/close").status_code == 404
    assert db.scalars(select(LostReport)).all() == db.scalars(select(Match)).all() == [] == outbox


def test_staff_reports_for_someone_at_the_desk(staff):
    data = {"email": "ali@example.com", "category": "Diğer", "lost_from": "2026-01-01"}
    data["description"] = "yeşil matara, kapağı siyah, altı çizik"
    page = staff.post("/lost/new", data=data)
    assert page.url.path.startswith("/lost/") and "Çıkış" in page.text


def test_visitor_email_is_not_a_login(visitor):
    add_report()
    assert visitor.post("/login", data={"email": "ali@example.com", "password": PASSWORD}).status_code == 400
    assert visitor.post("/login", data={"email": STAFF_EMAIL, "password": ""}).status_code == 400
