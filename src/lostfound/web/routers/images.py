from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from lostfound.config import get_settings
from lostfound.db.models import FoundItem, LostReport, User
from lostfound.web.deps import CurrentUser, DbSession

router = APIRouter(prefix="/images")


def _send(name: str | None) -> FileResponse:
    path = get_settings().image_path / name if name else None
    if path is None or not path.is_file():
        raise HTTPException(404, "Fotoğraf bulunamadı.")
    return FileResponse(path, headers={"Cache-Control": "private, max-age=3600"})


def _can_see_item(user: User, item: FoundItem) -> bool:
    """Eşyayı görevli ve eşleşmesi onaylanan ilan sahibi görür."""
    return user.role == "staff" or any(
        m.status == "confirmed" and m.lost_report.user_id == user.id for m in item.matches
    )


@router.get("/found/{item_id}")
def found_image(item_id: int, user: CurrentUser, db: DbSession):
    item = db.get(FoundItem, item_id)
    return _send(item.image_path if item and _can_see_item(user, item) else None)


@router.get("/lost/{report_id}")
def lost_image(report_id: int, user: CurrentUser, db: DbSession):
    # ilan fotoğrafını yalnızca sahibi ve görevli görür
    report = db.get(LostReport, report_id)
    allowed = report and (user.role == "staff" or report.user_id == user.id)
    return _send(report.image_path if allowed else None)
