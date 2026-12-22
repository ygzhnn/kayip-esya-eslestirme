from collections.abc import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from lostfound.config import ROOT, get_settings
from lostfound.db.models import Base


def _database_url() -> str:
    # göreli yol proje köküne göre çözülsün
    prefix, _, path = get_settings().database_url.partition("sqlite:///")
    if prefix or not path:
        return get_settings().database_url
    full = ROOT / path
    full.parent.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{full.as_posix()}"


engine = create_engine(_database_url(), connect_args={"check_same_thread": False, "timeout": 30})
SessionLocal = sessionmaker(engine, expire_on_commit=False)


@event.listens_for(engine, "connect")
def _enable_foreign_keys(connection, _) -> None:
    connection.execute("PRAGMA foreign_keys=ON")


def init_db() -> None:
    Base.metadata.create_all(engine)


def get_db() -> Iterator[Session]:
    with SessionLocal() as db:
        yield db
