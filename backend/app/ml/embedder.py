"""경량 계층: multilingual-e5-small 문장 임베딩 (CPU).

서버 시작 시 모델을 한 번만 로드한다. e5 계열은 입력 앞에 "query: " / "passage: "를 붙여야
성능이 나온다. 카드끼리 비교하는 대칭 작업이라 둘 다 "query: "를 쓴다.
테스트·키 없는 로컬 실행용으로 FakeEmbedder(EMBEDDER=fake)를 둔다.
"""
import hashlib
import logging
from typing import Protocol

import numpy as np

from app.models import EMBEDDING_DIM

log = logging.getLogger(__name__)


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


class GeminiEmbedder:
    """Gemini 임베딩 API (gemini-embedding-001, 384차원으로 줄여 받음).

    메모리가 작은 임시 서버(Render 무료 512MB)에서 e5 대신 쓴다. 운영(Oracle)은 e5 유지.
    e5와 벡터 공간이 다르므로 한 DB에서 둘을 섞어 쓰지 않는다.
    API가 계속 실패하면 서비스가 멈추지 않게 FakeEmbedder 벡터로 대신한다(로그 경고).
    """

    URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:batchEmbedContents"

    def __init__(self, api_key: str, model: str = "gemini-embedding-001", timeout: float = 20.0, client=None):
        import httpx

        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self._client = client or httpx.Client(timeout=timeout)
        self._fallback = FakeEmbedder()

    def _call(self, texts: list[str]) -> list[list[float]]:
        body = {
            "requests": [
                {
                    "model": f"models/{self.model}",
                    "content": {"parts": [{"text": t}]},
                    "taskType": "SEMANTIC_SIMILARITY",
                    "outputDimensionality": EMBEDDING_DIM,
                }
                for t in texts
            ]
        }
        r = self._client.post(
            self.URL.format(model=self.model), json=body, headers={"x-goog-api-key": self.api_key}
        )
        r.raise_for_status()
        out = []
        for e in r.json()["embeddings"]:
            v = np.asarray(e["values"], dtype=np.float32)
            n = float(np.linalg.norm(v))
            out.append((v / n if n else v).tolist())  # 3072 미만으로 줄이면 정규화가 필요하다
        return out

    def embed(self, texts: list[str]) -> list[list[float]]:
        import time

        out: list[list[float]] = []
        for i in range(0, len(texts), 100):  # 한 번에 최대 100개
            chunk = texts[i : i + 100]
            for attempt in range(3):
                try:
                    out.extend(self._call(chunk))
                    break
                except Exception as e:  # noqa: BLE001
                    if attempt == 2:
                        log.warning("Gemini 임베딩 실패, 임시 벡터로 대신함: %s", str(e)[:200])
                        out.extend(self._fallback.embed(chunk))
                    else:
                        time.sleep(1.5 * (attempt + 1))
        return out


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
