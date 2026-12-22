from fastapi import APIRouter

from lostfound.db.models import FoundItem, LostReport
from lostfound.web.deps import DbSession, Staff, send_photo

# yalnızca görevli; ilan sahibinin fotoğrafları kendi ilanının altında (lost.py)
router = APIRouter(prefix="/images")


@router.get("/found/{item_id}")
def found_image(item_id: int, user: Staff, db: DbSession, small: bool = False):
    item = db.get(FoundItem, item_id)
    return send_photo(item.image_path if item else None, small)


@router.get("/lost/{report_id}")
def lost_image(report_id: int, user: Staff, db: DbSession, small: bool = False):
    report = db.get(LostReport, report_id)
    return send_photo(report.image_path if report else None, small)
