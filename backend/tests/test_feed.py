"""정보 피드 v0 (목업)."""
from sqlalchemy import select

from app.core.db import get_db
from app.models import FeedReaction


def _definition(client, auth):
    ids = [client.post("/api/ideas", json={"raw_text": t}, headers=auth).json()["id"]
           for t in ["버스가 언제 올지 몰라 추운 정류장에서 오래 기다린다"]]
    c = client.post("/api/clusters", json={"name": "버스"}, headers=auth).json()
    client.post(f"/api/clusters/{c['id']}/members", json={"card_id": ids[0]}, headers=auth)
    d = {"who": "통학생", "need": "버스가 언제 올지 알고 덜 기다리는 것",
         "insight": "버스가 언제 올지 몰라 추운 정류장에서 오래 기다린다", "hmw_text": "어떻게 하면?"}
    return client.post(f"/api/clusters/{c['id']}/definition", json=d, headers=auth).json()["id"]


def test_mock_seeded_on_startup(client, auth):
    items = client.get("/api/feed", headers=auth).json()
    assert len(items) == 30 and all(i["is_mock"] for i in items)
    edu = client.get("/api/feed", params={"tag": "교육"}, headers=auth).json()
    assert edu and all("교육" in i["tags"] for i in edu)


def test_match_and_reactions(client, auth):
    d = _definition(client, auth)
    found = client.get(f"/api/definitions/{d}/feed", headers=auth).json()
    assert len(found) == 3
    assert found[0]["item"]["title"] == "정류장 도착 알림"  # 같은 불편함 문장
    assert found[0]["similarity"] >= found[1]["similarity"] >= found[2]["similarity"]

    item = found[0]["item"]["id"]
    for a in ("open", "helpful"):
        r = client.post(f"/api/feed/{item}/reaction",
                        json={"action": a, "context_type": "definition", "context_id": d}, headers=auth)
        assert r.status_code == 204
    assert client.post("/api/feed/99999/reaction", json={"action": "open"}, headers=auth).status_code == 404

    db = next(get_db())
    acts = [r.action for r in db.scalars(select(FeedReaction).order_by(FeedReaction.id))]
    assert acts == ["shown", "shown", "shown", "open", "helpful"]
    db.close()


def test_feed_for_other_users_definition(client, auth):
    d = _definition(client, auth)
    other = client.post("/api/auth/login", json={"invite_code": "TEST", "nickname": "남", "consent_ai_transfer": True}).json()
    h = {"Authorization": f"Bearer {other['token']}"}
    assert client.get(f"/api/definitions/{d}/feed", headers=h).status_code == 404
    r = client.post("/api/feed/1/reaction", json={"action": "open", "context_type": "definition", "context_id": d}, headers=h)
    assert r.status_code == 404
