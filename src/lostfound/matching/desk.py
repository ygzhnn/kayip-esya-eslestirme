"""Görevlinin masası: karar bekleyenler, teslim bekleyenler, depodaki durum."""

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session, contains_eager, selectinload

from lostfound.db.models import FoundItem, LostReport, Match

CODE_LENGTH = 6  # LostReport.pickup_code ile aynı


def _matches(status: str, report_status: str) -> Select:
    query = select(Match).join(FoundItem).join(LostReport)
    return query.where(Match.status == status, FoundItem.status == "stored", LostReport.status == report_status)


def _with_records(query: Select) -> Select:
    return query.options(
        contains_eager(Match.found_item), contains_eager(Match.lost_report), selectinload(Match.notifications)
    )


def suggestions(db: Session) -> list[Match]:
    """Görevlinin kararını bekleyen adaylar, en benzeyen önce."""
    return list(db.scalars(_with_records(_matches("suggested", "open")).order_by(Match.score.desc())))


def pickups(db: Session) -> list[Match]:
    """Sahibi bulunmuş, teslim alınmayı bekleyen eşyalar."""
    return list(db.scalars(_with_records(_matches("confirmed", "matched")).order_by(Match.id)))


def count_decisions(db: Session) -> int:
    query = _matches("suggested", "open").with_only_columns(func.count(func.distinct(Match.lost_report_id)))
    return db.scalar(query)


def count_pickups(db: Session) -> int:
    return db.scalar(_matches("confirmed", "matched").with_only_columns(func.count(Match.id)))


def find_by_code(db: Session, code: str) -> Match | None:
    """Teslim kodunun onaylanmış eşleşmesi; eşya daha önce verilmiş de olabilir."""
    code = "".join(code.split()).lower()
    if len(code) != CODE_LENGTH or not code.isalnum():
        return None
    query = _with_records(select(Match).join(FoundItem).join(LostReport))
    query = query.where(Match.status == "confirmed", LostReport.token.startswith(code))
    return db.scalars(query.order_by(FoundItem.status.desc())).first()


def reports_without_candidate(db: Session) -> list[LostReport]:
    has_candidate = _matches("suggested", "open").with_only_columns(Match.lost_report_id)
    query = select(LostReport).where(LostReport.status == "open", LostReport.id.not_in(has_candidate))
    return list(db.scalars(query.order_by(LostReport.id.desc())))


def stored_by_category(db: Session) -> dict[str, int]:
    query = select(FoundItem.category, func.count(FoundItem.id)).where(FoundItem.status == "stored")
    return dict(db.execute(query.group_by(FoundItem.category)).all())
