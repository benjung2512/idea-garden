"""정보 피드 v0 (목업): CSV 사례 적재와 유사도 매칭."""
import csv
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ml.embedder import Embedder, cosine
from app.models import FeedItem

REPO_DIR = Path(__file__).resolve().parents[3]
MOCK_CSV = REPO_DIR / "data" / "feed_seed" / "mock_cases.csv"


def load_csv(db: Session, embedder: Embedder, path: Path, is_mock: bool) -> int:
    """CSV를 읽어 feed_items에 넣는다. 같은 제목이면 내용을 갱신한다. 넣거나 바꾼 수를 돌려준다."""
    with path.open(encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if (r.get("title") or "").strip()]
    if not rows:
        return 0
    vecs = embedder.embed([r["problem"].strip() for r in rows])
    existing = {i.title: i for i in db.scalars(select(FeedItem))}
    for r, v in zip(rows, vecs):
        title = r["title"].strip()
        item = existing.get(title) or FeedItem(title=title)
        item.problem = r["problem"].strip()
        item.solution = r["solution"].strip()
        item.tags = [t.strip() for t in (r.get("tags") or "").split(";") if t.strip()]
        item.source_url = (r.get("source_url") or "").strip() or None
        item.is_mock = is_mock
        item.embedding = v
        db.add(item)
    db.commit()
    return len(rows)


def seed_mock_if_empty(db: Session, embedder: Embedder) -> int:
    if db.scalar(select(func.count(FeedItem.id))):
        return 0
    if not MOCK_CSV.exists():
        return 0
    return load_csv(db, embedder, MOCK_CSV, is_mock=True)


def match(db: Session, query_vec: list[float], k: int = 3) -> list[tuple[FeedItem, float]]:
    """코사인 유사도 상위 k개. 사례가 수백 개를 넘으면 pgvector <=> 로 옮긴다."""
    items = db.scalars(select(FeedItem).where(FeedItem.embedding.is_not(None))).all()
    scored = sorted(((i, cosine(i.embedding, query_vec)) for i in items), key=lambda x: -x[1])
    return scored[:k]
