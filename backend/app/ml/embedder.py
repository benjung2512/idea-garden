"""경량 계층: multilingual-e5-small 문장 임베딩 (CPU).

서버 시작 시 모델을 한 번만 로드한다. e5 계열은 입력 앞에 "query: " / "passage: "를 붙여야
성능이 나온다. 카드끼리 비교하는 대칭 작업이라 둘 다 "query: "를 쓴다.
테스트·키 없는 로컬 실행용으로 FakeEmbedder(EMBEDDER=fake)를 둔다.
"""
import hashlib
from typing import Protocol

import numpy as np

from app.models import EMBEDDING_DIM


class Embedder(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]: ...


class E5Embedder:
    def __init__(self, model_name: str = "intfloat/multilingual-e5-small"):
        from sentence_transformers import SentenceTransformer  # 무거운 import는 여기서만

        self.model = SentenceTransformer(model_name, device="cpu")

    def embed(self, texts: list[str]) -> list[list[float]]:
        vecs = self.model.encode(
            [f"query: {t}" for t in texts], normalize_embeddings=True, batch_size=16
        )
        return [v.tolist() for v in vecs]


class FakeEmbedder:
    """글자 n-gram 해시로 만든 384차원 벡터. 비슷한 글자를 쓰면 대략 가까워진다."""

    def embed(self, texts: list[str]) -> list[list[float]]:
        out = []
        for t in texts:
            v = np.zeros(EMBEDDING_DIM, dtype=np.float32)
            s = t.replace(" ", "")
            for i in range(max(len(s) - 1, 1)):
                h = int(hashlib.md5(s[i : i + 2].encode()).hexdigest(), 16)
                v[h % EMBEDDING_DIM] += 1.0
            n = np.linalg.norm(v)
            out.append((v / n if n else v).tolist())
        return out


def cosine(a: list[float], b: list[float]) -> float:
    va, vb = np.asarray(a), np.asarray(b)
    na, nb = np.linalg.norm(va), np.linalg.norm(vb)
    return float(va @ vb / (na * nb)) if na and nb else 0.0


def centroid(vectors: list[list[float]]) -> list[float]:
    return np.mean(np.asarray(vectors), axis=0).tolist()
