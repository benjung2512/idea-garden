import httpx
import numpy as np

from app.core.config import Settings
from app.ml import embedder as emb
from app.ml.embedder import GeminiEmbedder


def make(handler):
    return GeminiEmbedder("k", client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_batches_and_normalizes():
    seen = []

    def handler(req):
        n = len(__import__("json").loads(req.content)["requests"])
        seen.append(n)
        return httpx.Response(200, json={"embeddings": [{"values": [3.0, 4.0] + [0.0] * 382}] * n})

    out = make(handler).embed([f"t{i}" for i in range(150)])
    assert seen == [100, 50] and len(out) == 150
    assert np.isclose(np.linalg.norm(out[0]), 1.0) and np.isclose(out[0][0], 0.6)


def test_falls_back_when_api_keeps_failing(monkeypatch):
    monkeypatch.setattr(emb.time if hasattr(emb, "time") else __import__("time"), "sleep", lambda _s: None)
    out = make(lambda req: httpx.Response(503, json={})).embed(["버스"])
    assert len(out) == 1 and len(out[0]) == 384


def test_database_url_gets_psycopg_driver():
    s = Settings(database_url="postgres://u:p@h:5432/d")
    assert s.database_url == "postgresql+psycopg://u:p@h:5432/d"
    assert Settings(database_url="sqlite://").database_url == "sqlite://"
