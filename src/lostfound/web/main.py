import logging

from fastapi import FastAPI

from lostfound.logging_setup import setup_logging

setup_logging()
log = logging.getLogger(__name__)

app = FastAPI(title="Kayıp Eşya Eşleştirme")


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}
