import logging
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException
from starlette.middleware.sessions import SessionMiddleware

from lostfound.config import get_secret_key, get_settings
from lostfound.db.models import User
from lostfound.db.session import SessionLocal, init_db
from lostfound.logging_setup import setup_logging
from lostfound.matching.extractor import get_extractor, is_ready
from lostfound.matching.service import process_pending
from lostfound.web.deps import LoginRequired, redirect, render
from lostfound.web.routers import account, images, member, staff

setup_logging()
log = logging.getLogger(__name__)


def _warm_up() -> None:
    try:
        get_extractor()
        process_pending()
        log.info("Modeller hazır")
    except Exception:
        log.exception("Modeller yüklenemedi")


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    if get_settings().load_models:
        threading.Thread(target=_warm_up, daemon=True).start()
    yield


app = FastAPI(title="Kayıp Eşya Eşleştirme", lifespan=lifespan)
# lax: başka siteden gelen form isteğinde oturum çerezi gitmez
app.add_middleware(SessionMiddleware, secret_key=get_secret_key(), same_site="lax", max_age=7 * 24 * 3600)
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
for module in (account, member, staff, images):
    app.include_router(module.router)


@app.exception_handler(LoginRequired)
def login_required(request: Request, _: LoginRequired):
    return redirect(request, "/login", "Devam etmek için giriş yapın.")


@app.exception_handler(HTTPException)
def http_error(request: Request, exc: HTTPException):
    with SessionLocal() as db:
        user_id = request.session.get("user_id")
        user = db.get(User, user_id) if user_id else None
    message = "Sayfa bulunamadı." if exc.detail == "Not Found" else exc.detail
    return render(request, "error.html", user, exc.status_code, message=message)


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "models": "ready" if is_ready() else "loading"}
