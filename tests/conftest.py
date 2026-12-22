import atexit
import io
import os
import shutil
import tempfile
from datetime import date
from pathlib import Path

# ayarlar uygulama yüklenmeden önce verilmeli: gerçek veritabanına dokunulmasın, gerçek e-posta gitmesin
_tmp = Path(tempfile.mkdtemp())
os.environ |= {
    "DATABASE_URL": f"sqlite:///{(_tmp / 'test.db').as_posix()}",
    "IMAGE_DIR": str(_tmp / "images"),
    "SECRET_KEY": "test",
    "LOAD_MODELS": "false",
    "SMTP_HOST": "127.0.0.1",
    "SMTP_PORT": "1",
    "SMTP_USER": "",
    "SMTP_PASSWORD": "",
    "MAIL_FROM": "test@example.com",
}

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select

from lostfound.auth import passwords, throttle
from lostfound.auth.users import create_user
from lostfound.db.models import Base, Match
from lostfound.db.session import SessionLocal, engine
from lostfound.matching import service, store
from lostfound.matching.scorer import Features
from lostfound.notify import service as notify_service
from lostfound.web.main import app
from lostfound.web.routers import staff

COLORS = {"kırmızı": (255, 0, 0), "yeşil": (0, 255, 0), "mavi": (0, 0, 255), "turkuaz": (0, 255, 255)}
PASSWORD = "test-sifre"
TODAY = date.today().isoformat()
atexit.register(lambda: (engine.dispose(), shutil.rmtree(_tmp, ignore_errors=True)))
_gensalt = passwords.bcrypt.gensalt


class FakeExtractor:
    """Model yerine rengi vektör olarak kullanır."""

    def extract(self, image, description=""):
        f = Features(description=description)
        if image is not None:
            rgb = np.array(image, dtype=np.float32).mean(axis=(0, 1))
            f.clip_img = f.dino = rgb / np.linalg.norm(rgb)
        for name, rgb in COLORS.items():
            if name in description:
                f.clip_txt = np.array(rgb, dtype=np.float32) / 255
        return f


def photo(color: str) -> dict:
    buffer = io.BytesIO()
    Image.new("RGB", (64, 64), COLORS[color]).save(buffer, "PNG")
    return {"photo": ("esya.png", buffer.getvalue(), "image/png")}


def add_report(client, color="yeşil", **extra):
    data = {"description": f"{color} matara", "category": "Matara / termos", "lost_from": TODAY} | extra
    return client.post("/lost/new", data=data, files=photo(color))


def add_item(client, color="yeşil", **extra):
    data = {"title": "Matara", "category": "Matara / termos", "location": "Bahçe", "found_at": TODAY} | extra
    return client.post("/staff/found/new", data=data, files=photo(color))


def statuses(db) -> dict:
    """(ilan, eşya) çiftlerinin güncel durumu."""
    db.expire_all()
    return {(m.lost_report_id, m.found_item_id): m.status for m in db.scalars(select(Match))}


@pytest.fixture(autouse=True)
def clean_db(monkeypatch):
    throttle._fails.clear()
    store._cache.clear()
    monkeypatch.setattr(passwords.bcrypt, "gensalt", lambda: _gensalt(4))
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    for module in (service, staff):
        monkeypatch.setattr(module, "get_extractor", FakeExtractor)


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


@pytest.fixture
def outbox(monkeypatch):
    mails = []
    monkeypatch.setattr(notify_service, "send_mail", lambda to, subject, *_: mails.append((to, subject)))
    return mails


@pytest.fixture
def login(db):
    def _login(email: str, role: str = "user") -> TestClient:
        create_user(db, email, email.split("@")[0], PASSWORD, role)
        client = TestClient(app)
        assert client.post("/login", data={"email": email, "password": PASSWORD}).status_code == 200
        return client

    return _login
