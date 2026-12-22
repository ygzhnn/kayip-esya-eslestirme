from dataclasses import dataclass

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


def score_items(query: Features, found: Features, wanted: str | None, category: str) -> tuple[float, dict]:
    """İki kaydın puanı; kategorileri farklıysa düşürülür."""
    score, breakdown = score_pair(query, found)
    if not same_category(wanted, category):
        score = max(0.0, score - get_scoring_config()["category_penalty"])
    return score, breakdown


def available_items(db: Session) -> list[FoundItem]:
    """Depoda duran ve sahibi henüz onaylanmamış eşyalar."""
    claimed = select(Match.found_item_id).where(Match.status == "confirmed")
    query = select(FoundItem).where(FoundItem.status == "stored", FoundItem.id.not_in(claimed))
    return list(db.scalars(query))


def search_items(
    db: Session, query: Features, category: str | None = None, wanted: str | None = None, limit: int = 12
) -> list[SearchResult]:
    """Depodaki en benzer eşyalar; category süzer, wanted (ilanın kategorisi) farklı olanın puanını düşürür."""
    items = [i for i in available_items(db) if same_category(category, i.category)]
    features = load_features(db, items)
    results = [
        SearchResult(i, *score_items(query, features[i.id], wanted, i.category)) for i in items if i.id in features
    ]
    lowest = get_scoring_config()["min_search_score"]
    # bu iki kategoridekiler puanı düşük olsa da gelir, görevli gözle bulabilsin
    results = [r for r in results if r.score >= lowest or r.item.category in (category, wanted)]
    return sorted(results, key=lambda r: r.score, reverse=True)[:limit]
