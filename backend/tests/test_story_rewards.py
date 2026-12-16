"""리워드 적립(아이디어 기록) · AI 이야기 정리(리워드로만)."""
from app.core.db import get_db
from app.models import RewardLog
from tests.test_missions_and_tests import _definition


def test_idea_rewards_daily_cap(client, auth):
    assert client.get("/api/rewards", headers=auth).json()["balance"] == 0
    for i in range(5):
        client.post("/api/ideas", json={"raw_text": f"기록 {i}"}, headers=auth)
    r = client.get("/api/rewards", headers=auth).json()
    assert r["balance"] == r["per_idea"] * r["idea_daily_max"] == 3


def test_story_needs_reward_and_spends(client, auth):
    _, did = _definition(client, auth)  # 기록 1개 → 1 적립
    res = client.post(f"/api/definitions/{did}/story", headers=auth)
    assert res.status_code == 402 and res.json()["detail"]["code"] == "not_enough_reward"

    me = client.get("/api/auth/me", headers=auth).json()["user_id"]
    db = next(get_db())
    db.add(RewardLog(user_id=me, delta=10, reason="idea"))
    db.commit()
    db.close()
    before = client.get("/api/rewards", headers=auth).json()
    s = client.post(f"/api/definitions/{did}/story", headers=auth).json()
    assert 0 < len(s["text"]) <= 300
    assert s["balance"] == before["balance"] - before["story_cost"]
