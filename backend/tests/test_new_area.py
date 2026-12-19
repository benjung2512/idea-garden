"""새로운 영역 리워드: 평소 내 카드들과 비교해 멀리 간 문제 인식에만 적립 (나 자신과 비교)."""
import numpy as np
import pytest

from app.api import discover
from app.core.db import get_db
from app.models import EMBEDDING_DIM, ProblemCard

TOPIC = "출근길 지하철이 너무 붐벼서 힘들다"
LONG = "이건 평소와 다른 쪽에서 본 꽤 긴 문제 인식 문장이에요"


def _vec(**axes: float) -> list[float]:
    v = np.zeros(EMBEDDING_DIM)
    for k, x in axes.items():
        v[int(k[1:])] = x
    return (v / np.linalg.norm(v)).tolist()


@pytest.fixture
def topic(client, auth, monkeypatch):
    """주제 하나(첫 카드 = e0)와, 그 주제를 비슷한 방향(e0 + e1~e3 조금씩)으로 적은 지난 카드 14장."""
    queue: list[list[float]] = []
    monkeypatch.setattr(discover, "safe_embed", lambda state, text: queue.pop(0) if queue else _vec(a0=1))
    idea = client.post("/api/ideas", json={"raw_text": TOPIC}, headers=auth).json()
    client.post(f"/api/ideas/{idea['id']}/grow", headers=auth)  # 첫 카드 = e0
    rng = np.random.default_rng(0)
    for i in range(14):
        a = rng.uniform(0.2, 0.5, 3)
        queue.append(_vec(a0=1, a1=a[0], a2=a[1], a3=a[2]))
        client.post(f"/api/ideas/{idea['id']}/cards", json={"text": f"{TOPIC} 지난 카드 {i}"}, headers=auth)

    def add(text: str, vec: list[float]) -> dict:
        queue.append(vec)
        return client.post(f"/api/ideas/{idea['id']}/cards", json={"text": text}, headers=auth).json()

    return add


def _rewards(client, auth):
    return client.get("/api/rewards", headers=auth).json()


def test_far_card_gets_reward(client, auth, topic):
    before = _rewards(client, auth)["balance"]
    c = topic(LONG, _vec(a0=0.8, a5=0.6))  # 주제와 이어지지만 평소 안 가던 방향
    assert c["new_area_reward"] == _rewards(client, auth)["new_area"] == 2
    assert _rewards(client, auth)["balance"] == before + 2


def test_usual_card_gets_nothing(client, auth, topic):
    c = topic(LONG, _vec(a0=1, a1=0.3, a2=0.3, a3=0.3))
    assert c["new_area_reward"] == 0


def test_short_or_unrelated_card_excluded(client, auth, topic):
    assert topic("짧은 글", _vec(a0=0.8, a5=0.6))["new_area_reward"] == 0  # 최소 글자 수
    assert topic(LONG, _vec(a9=1))["new_area_reward"] == 0  # 주제와 아예 무관


def test_daily_cap(client, auth, topic):
    got = [topic(LONG, _vec(a0=0.8, **{f"a{10 + i}": 0.6}))["new_area_reward"] for i in range(4)]
    assert got == [2, 2, 0, 0]  # 하루 2번까지


def test_needs_history(client, auth, monkeypatch):
    monkeypatch.setattr(discover, "safe_embed", lambda state, text: _vec(a0=1))
    idea = client.post("/api/ideas", json={"raw_text": TOPIC}, headers=auth).json()
    client.post(f"/api/ideas/{idea['id']}/grow", headers=auth)
    monkeypatch.setattr(discover, "safe_embed", lambda state, text: _vec(a0=0.8, a5=0.6))
    c = client.post(f"/api/ideas/{idea['id']}/cards", json={"text": LONG}, headers=auth).json()
    assert c["new_area_reward"] == 0  # 비교할 평소가 아직 없다
    db = next(get_db())
    assert db.query(ProblemCard).count() == 2
    db.close()
