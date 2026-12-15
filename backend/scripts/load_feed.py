"""정보 피드 사례 CSV를 feed_items에 넣는다.

실행 (backend/ 에서): python -m scripts.load_feed ../data/feed_seed/mock_cases.csv [--real]
--real 을 주면 목업이 아닌 실제 사례로 표시한다.
"""
import argparse
from pathlib import Path

from app.core.config import get_settings
from app.core.db import get_db, init_engine
from app.ml.embedder import E5Embedder, FakeEmbedder
from app.services.feed import load_csv

ap = argparse.ArgumentParser()
ap.add_argument("csv")
ap.add_argument("--real", action="store_true")
args = ap.parse_args()

s = get_settings()
init_engine(s.database_url)
emb = FakeEmbedder() if s.embedder == "fake" else E5Embedder(s.embedding_model)
db = next(get_db())
n = load_csv(db, emb, Path(args.csv), is_mock=not args.real)
print(f"{n}개 사례를 넣었어요.")
