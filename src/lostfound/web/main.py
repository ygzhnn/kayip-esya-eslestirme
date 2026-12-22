import logging
import threading
import time
from contextlib import asynccontextmanager
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException
from starlette.middleware.sessions import SessionMiddleware

from lostfound.config import get_secret_key, get_settings
from lostfound.db.session import SessionLocal, init_db
from lostfound.logging_setup import setup_logging
from lostfound.matching.extractor import get_extractor, is_ready
from lostfound.matching.service import process_pending
from lostfound.web.deps import STATIC, LoginRequired, optional_user, redirect, render
from lostfound.web.routers import account, images, lost, staff

setup_logging()
log = logging.getLogger(__name__)

RETRY_SECONDS = 60


def _warm_up() -> None:
    """Modelleri yükler; internet yoksa bekleyip yeniden dener."""
    while True:
        try:
            get_extractor()
            break
        except Exception:
            app.state.models = "error"
            log.exception("Modeller yüklenemedi, %s saniye sonra yeniden denenecek", RETRY_SECONDS)
            time.sleep(RETRY_SECONDS)
    log.info("Modeller hazır")
    process_pending()


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    if get_settings().load_models:
        threading.Thread(target=_warm_up, daemon=True).start()
    yield


# sayfalar HTML, otomatik API belgesine gerek yok
app = FastAPI(title="Kayıp Eşya Eşleştirme", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.state.models = "loading"
# lax: başka siteden gelen form isteğinde oturum çerezi gitmez
app.add_middleware(SessionMiddleware, secret_key=get_secret_key(), same_site="lax", max_age=7 * 24 * 3600)
app.mount("/static", StaticFiles(directory=STATIC), name="static")
for module in (account, lost, staff, images):
    app.include_router(module.router)


@app.exception_handler(LoginRequired)
def login_required(request: Request, _: LoginRequired):
    return redirect(request, "/login", "Bu sayfa görevliler içindir, giriş yapın.")


@app.exception_handler(HTTPException)
def http_error(request: Request, exc: HTTPException):
    with SessionLocal() as db:
        user = optional_user(request, db)
    message = exc.detail
    if exc.status_code == 400:
        message = "Form okunamadı."
    elif message == HTTPStatus(exc.status_code).phrase:
        message = "Sayfa bulunamadı."
    return render(request, "error.html", user, exc.status_code, message=message)


@app.exception_handler(RequestValidationError)
def invalid_request(request: Request, exc: RequestValidationError):
    in_url = any(e["loc"][0] in ("path", "query") for e in exc.errors())
    return http_error(request, HTTPException(404 if in_url else 400))


@app.exception_handler(Exception)
def server_error(request: Request, _: Exception):
    return render(request, "error.html", None, 500, message="Beklenmeyen bir sorun oluştu.")


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "models": "ready" if is_ready() else app.state.models}
