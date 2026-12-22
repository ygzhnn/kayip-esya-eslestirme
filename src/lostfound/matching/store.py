import numpy as np
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from lostfound.db.models import Embedding, FoundItem, LostReport, OcrText
from lostfound.matching.scorer import Features
from lostfound.ocr.postprocess import tokenize

VECTOR_KINDS = ("clip_img", "clip_txt", "dino")

# kaydın vektörleri sonradan değişmez, her aramada diskten okunmasın
_cache: dict[tuple[str, int], Features] = {}


def _owner_type(record: FoundItem | LostReport) -> str:
    return "found" if isinstance(record, FoundItem) else "lost"


def written_text(record: FoundItem | LostReport) -> str:
    """İlanda tarif, eşyada görevlinin yazdığı ad ve not."""
    if isinstance(record, FoundItem):
        return ". ".join(filter(None, (record.title, record.description)))
    return record.description


def save_features(db: Session, record: FoundItem | LostReport, features: Features) -> None:
    owner = {"owner_type": _owner_type(record), "owner_id": record.id}
    for kind in VECTOR_KINDS:
        vector = getattr(features, kind)
        if vector is not None:
            db.add(Embedding(**owner, kind=kind, dim=vector.shape[-1], vector=vector.tobytes()))
    if features.ocr_text:
        clean = " ".join(tokenize(features.ocr_text))
        db.add(
            OcrText(**owner, raw_text=features.ocr_text, clean_text=clean, confidence=features.ocr_confidence)
        )
    _cache[owner["owner_type"], record.id] = features


def has_features(db: Session, record: FoundItem | LostReport) -> bool:
    query = select(Embedding.id).where(Embedding.owner_type == _owner_type(record), Embedding.owner_id == record.id)
    return db.scalar(query.limit(1)) is not None


def load_features(db: Session, records: list[FoundItem] | list[LostReport]) -> dict[int, Features]:
    """Kayıtların bilgilerini döner; modeli henüz çalışmamış kayıtlar atlanır."""
    if not records:
        return {}
    owner = _owner_type(records[0])
    missing = {r.id: written_text(r) for r in records if (owner, r.id) not in _cache}
    if missing:
        loaded: dict[int, Features] = {}
        vectors = select(Embedding.owner_id, Embedding.kind, Embedding.dim, Embedding.vector)
        for owner_id, kind, dim, raw in db.execute(
            vectors.where(Embedding.owner_type == owner, Embedding.owner_id.in_(missing))
        ):
            vector = np.frombuffer(raw, dtype=np.float32)
            features = loaded.setdefault(owner_id, Features(description=missing[owner_id]))
            setattr(features, kind, vector.reshape(-1, dim) if kind == "clip_txt" else vector)
        texts = select(OcrText.owner_id, OcrText.raw_text)
        for owner_id, text in db.execute(texts.where(OcrText.owner_type == owner, OcrText.owner_id.in_(loaded))):
            loaded[owner_id].ocr_text = text
        _cache.update({(owner, owner_id): features for owner_id, features in loaded.items()})
    return {r.id: _cache[owner, r.id] for r in records if (owner, r.id) in _cache}


def delete_features(db: Session, record: FoundItem | LostReport) -> None:
    owner = _owner_type(record)
    for table in (Embedding, OcrText):
        db.execute(delete(table).where(table.owner_type == owner, table.owner_id == record.id))
    _cache.pop((owner, record.id), None)
