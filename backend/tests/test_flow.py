"""첫 세로 사이클: 아이디어 여러 개 → 묶음 하나 → 5Whys 5번 → 모든 기록이 DB에 남는다."""
from sqlalchemy import select

from app.core.db import get_db
from app.models import Idea, QuestionLog


def test_login_requires_invite_and_consent(client):
    r = client.post("/api/auth/login", json={"invite_code": "NOPE", "nickname": "a", "consent_ai_transfer": True})
    assert r.status_code == 403
    r = client.post("/api/auth/login", json={"invite_code": "TEST", "nickname": "a", "consent_ai_transfer": False})
    assert r.status_code == 400
    assert client.get("/api/cards").status_code == 401


def test_discover_concrete_and_revert(client, auth):
    r = client.post("/api/ideas", json={"raw_text": "버스가 언제 올지 몰라 추운 데서 오래 기다린다"}, headers=auth)
    assert r.status_code == 200
    problem = r.json()
    r = client.post(f"/api/cards/{problem['id']}/question", headers=auth)
    assert r.status_code == 200
    q = r.json()
    assert q["question_type"] == "concrete" and q["question_text"]

    r = client.post("/api/ideas", json={"raw_text": "버스 도착 시간을 알려 주는 앱을 만들자"}, headers=auth)
    sol = r.json()
    r = client.post(f"/api/cards/{sol['id']}/question", headers=auth)
    q = r.json()
    assert q["question_type"] == "revert"
    assert "suggestion" in q["raw_output"]

    r = client.post(f"/api/cards/{sol['id']}/revert", json={"text": "버스를 기다리는 시간이 불안하다"}, headers=auth)
    card = r.json()
    assert card["reverted_from"] == "버스 도착 시간을 알려 주는 앱을 만들자"
    assert card["is_solution_form"] is False
    # 되돌린 뒤엔 concrete 질문
    q = client.post(f"/api/cards/{sol['id']}/question", headers=auth).json()
    assert q["question_type"] == "concrete"

    r = client.post(f"/api/questions/{q['id']}/answer", json={"answer_text": "어제 아침 8시 정류장"}, headers=auth)
    assert r.json()["answer_text"] == "어제 아침 8시 정류장"
    r = client.post(f"/api/questions/{q['id']}/feedback", json={"feedback": "like"}, headers=auth)
    assert r.json()["feedback"] == "like"


def test_full_first_cycle(client, auth):
    texts = [
        "버스가 언제 올지 몰라 추운 데서 오래 기다린다",
        "지하철 환승할 때 몇 번 출구인지 매번 헷갈린다",
        "버스 정류장에 앉을 곳이 없다",
        "과제 마감일을 자꾸 잊어버린다",
        "팀플에서 누가 뭘 하는지 모르겠다",
    ]
    ids = [client.post("/api/ideas", json={"raw_text": t}, headers=auth).json()["id"] for t in texts]
    assert len(client.get("/api/cards", headers=auth).json()) == 5

    c = client.post("/api/clusters", json={"name": "대중교통 대기"}, headers=auth).json()
    # 한 문장 없이 5Whys는 막힌다
    for cid in (ids[0], ids[2]):
        client.post(f"/api/clusters/{c['id']}/members", json={"card_id": cid}, headers=auth)
    r = client.post(f"/api/clusters/{c['id']}/fivewhys/next", headers=auth)
    assert r.status_code == 400

    client.patch(f"/api/clusters/{c['id']}", json={"statement": "버스를 기다리는 시간이 춥고 불안하다"}, headers=auth)

    hints = client.get(f"/api/clusters/{c['id']}/hints", headers=auth).json()
    assert len(hints) == 3
    assert all(h["card"]["id"] not in (ids[0], ids[2]) for h in hints)
    r = client.post(f"/api/clusters/{c['id']}/members", json={"card_id": ids[1], "added_by": "hint"}, headers=auth)
    assert sorted(r.json()["card_ids"]) == sorted([ids[0], ids[1], ids[2]])

    seen = []
    for i in range(5):
        st = client.post(f"/api/clusters/{c['id']}/fivewhys/next", headers=auth).json()
        assert st["depth"] == i and not st["done"]
        q = st["question"]
        assert q["question_text"] not in seen
        seen.append(q["question_text"])
        # 답하기 전에 다시 요청하면 같은 질문
        again = client.post(f"/api/clusters/{c['id']}/fivewhys/next", headers=auth).json()
        assert again["question"]["id"] == q["id"]
        client.post(f"/api/questions/{q['id']}/answer", json={"answer_text": f"이유 {i}"}, headers=auth)
        client.post(f"/api/questions/{q['id']}/feedback", json={"feedback": "like"}, headers=auth)

    st = client.post(f"/api/clusters/{c['id']}/fivewhys/next", headers=auth).json()
    assert st["done"] and st["depth"] == 5 and st["question"] is None

    db = next(get_db())
    assert db.scalar(select(Idea).limit(1)) is not None
    logs = db.scalars(select(QuestionLog).where(QuestionLog.question_type == "5whys")).all()
    assert len(logs) == 5
    for log in logs:
        # question_logs 필드가 빠짐없이 채워지는지
        for f in ("stage", "target_type", "context_summary", "prompt_id", "prompt_version",
                  "model_provider", "model_name", "route_reason", "question_text",
                  "answer_text", "answer_length", "answer_latency_sec", "feedback"):
            assert getattr(log, f) not in (None, ""), f
    assert "이유 0" in logs[1].context_summary  # 이전 문답이 다음 질문 입력에 들어감
    db.close()


def test_daily_limit(client, auth, settings):
    settings.daily_ai_question_limit = 2
    card = client.post("/api/ideas", json={"raw_text": "아침에 일어나기 힘들다"}, headers=auth).json()
    assert client.post(f"/api/cards/{card['id']}/question", headers=auth).status_code == 200
    assert client.post(f"/api/cards/{card['id']}/question", headers=auth).status_code == 200
    r = client.post(f"/api/cards/{card['id']}/question", headers=auth)
    assert r.status_code == 429 and r.json()["detail"]["code"] == "daily_limit"


def test_other_users_cannot_touch_cards(client, auth):
    card = client.post("/api/ideas", json={"raw_text": "비밀 아이디어"}, headers=auth).json()
    other = client.post("/api/auth/login", json={"invite_code": "TEST", "nickname": "남", "consent_ai_transfer": True}).json()
    h = {"Authorization": f"Bearer {other['token']}"}
    assert client.post(f"/api/cards/{card['id']}/question", headers=h).status_code == 404
    assert client.get("/api/cards", headers=h).json() == []
