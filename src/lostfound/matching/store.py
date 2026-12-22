import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from lostfound.db.models import Embedding, FoundItem, LostReport, OcrText
from lostfound.matching.scorer import Features
from lostfound.ocr.postprocess import tokenize

VECTOR_KINDS = ("clip_img", "clip_txt", "dino")


def save_features(db: Session, owner_type: str, owner_id: int, features: Features) -> None:
    for kind in VECTOR_KINDS:
        vector = getattr(features, kind)
        if vector is not None:
            db.add(
                Embedding(
                    owner_type=owner_type, owner_id=owner_id, kind=kind, dim=len(vector), vector=vector.tobytes()
                )
            )
    if features.ocr_text:
        db.add(
            OcrText(
                owner_type=owner_type,
                owner_id=owner_id,
                raw_text=features.ocr_text,
                clean_text=" ".join(tokenize(features.ocr_text)),
                confidence=features.ocr_confidence,
            )
        )


def load_features(db: Session, records: list[FoundItem] | list[LostReport]) -> dict[int, Features]:
    """Kayıtların bilgilerini okur; modeli henüz çalışmamış kayıtlar atlanır."""
    if not records:
        return {}
    owner_type = "found" if isinstance(records[0], FoundItem) else "lost"
    descriptions = {r.id: r.description for r in records}
    result: dict[int, Features] = {}
    for e in db.scalars(select(Embedding).where(Embedding.owner_type == owner_type)):
        if e.owner_id in descriptions:
            f = result.setdefault(e.owner_id, Features(description=descriptions[e.owner_id]))
            setattr(f, e.kind, np.frombuffer(e.vector, dtype=np.float32))
    for o in db.scalars(select(OcrText).where(OcrText.owner_type == owner_type)):
        if o.owner_id in result:
            result[o.owner_id].ocr_text = o.raw_text
    return result
