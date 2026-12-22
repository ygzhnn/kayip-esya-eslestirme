from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from lostfound.config import get_scoring_config
from lostfound.db.models import OTHER, FoundItem, Match
from lostfound.matching.scorer import Features, score_pair
from lostfound.matching.store import load_features


@dataclass
class SearchResult:
    item: FoundItem
    score: float
    breakdown: dict[str, float]


def same_category(a: str | None, b: str | None) -> bool:
    return not a or not b or OTHER in (a, b) or a == b


def available_items(db: Session) -> list[FoundItem]:
    """Depoda duran ve sahibi henüz onaylanmamış eşyalar."""
    claimed = select(Match.found_item_id).where(Match.status == "confirmed")
    query = select(FoundItem).where(FoundItem.status == "stored", FoundItem.id.not_in(claimed))
    return list(db.scalars(query))


def search_items(
    db: Session, query: Features, category: str | None = None, lost_from: date | None = None, limit: int = 12
) -> list[SearchResult]:
    items = [
        i
        for i in available_items(db)
        if same_category(category, i.category) and (lost_from is None or i.found_at >= lost_from)
    ]
    features = load_features(db, items)
    results = [SearchResult(i, *score_pair(query, features[i.id])) for i in items if i.id in features]
    lowest = get_scoring_config()["min_search_score"]
    results = [r for r in results if r.score >= lowest]
    return sorted(results, key=lambda r: r.score, reverse=True)[:limit]
