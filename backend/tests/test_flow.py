"""첫 세로 사이클: 기록 하나를 골라 키우기 → 문제 인식 발산 → 묶음 → 5Whys 5번 → 모든 기록이 DB에 남는다."""
from sqlalchemy import select

from tests.helpers import grow

from app.core.db import get_db
from app.models import Idea, QuestionLog


def test_login_requires_invite_and_consent(client):
    r = client.post("/api/auth/login", json={"invite_code": "NOPE", "nickname": "a", "consent_ai_transfer": True})
    assert r.status_code == 403
    r = client.post("/api/auth/login", json={"invite_code": "TEST", "nickname": "a", "consent_ai_transfer": False})
    assert r.status_code == 400
    assert client.get("/api/ideas").status_code == 401


def test_discover_concrete_and_revert(client, auth):
    idea_id, (pid, sid) = grow(client, auth, ["버스가 언제 올지 몰라 추운 데서 오래 기다린다", "버스 도착 시간을 알려 주는 앱을 만들자"])
    r = client.post(f"/api/cards/{pid}/question", headers=auth)
    assert r.status_code == 200
    q = r.json()
    assert q["question_type"] == "concrete" and q["question_text"]

    sol = {"id": sid}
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
    idea_id, ids = grow(client, auth, texts)
    assert len(client.get(f"/api/ideas/{idea_id}/cards", headers=auth).json()) == 5
    idea = client.get(f"/api/ideas/{idea_id}", headers=auth).json()
    assert idea["growing_since"] and idea["card_count"] == 5

    c = client.post(f"/api/ideas/{idea_id}/clusters", json={"name": "대중교통 대기"}, headers=auth).json()
    assert c["idea_id"] == idea_id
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
    _, (cid,) = grow(client, auth, ["아침에 일어나기 힘들다"])
    card = {"id": cid}
    assert client.post(f"/api/cards/{card['id']}/question", headers=auth).status_code == 200
    assert client.post(f"/api/cards/{card['id']}/question", headers=auth).status_code == 200
    r = client.post(f"/api/cards/{card['id']}/question", headers=auth)
    assert r.status_code == 429 and r.json()["detail"]["code"] == "daily_limit"


def test_other_users_cannot_touch_cards(client, auth):
    idea_id, (cid,) = grow(client, auth, ["비밀 아이디어"])
    card = {"id": cid}
    other = client.post("/api/auth/login", json={"invite_code": "TEST", "nickname": "남", "consent_ai_transfer": True}).json()
    h = {"Authorization": f"Bearer {other['token']}"}
    assert client.post(f"/api/cards/{card['id']}/question", headers=h).status_code == 404
    assert client.get("/api/ideas", headers=h).json() == []
    assert client.get(f"/api/ideas/{idea_id}/cards", headers=h).status_code == 404
    assert client.post(f"/api/ideas/{idea_id}/clusters", json={"name": "x"}, headers=h).status_code == 404


def test_record_then_pick_one_to_grow(client, auth):
    """메인 기록은 그냥 쌓이고, 고른 하나만 더블 다이아몬드로 들어간다."""
    a = client.post("/api/ideas", json={"raw_text": "과제 마감일을 자꾸 잊는다"}, headers=auth).json()
    b = client.post("/api/ideas", json={"raw_text": "학식 메뉴를 보려면 여러 곳을 봐야 한다"}, headers=auth).json()
    assert a["growing_since"] is None and a["card_count"] == 0
    # 키우기 전에는 발산·묶기 불가
    assert client.post(f"/api/ideas/{a['id']}/cards", json={"text": "x"}, headers=auth).status_code == 400
    assert client.post(f"/api/ideas/{a['id']}/clusters", json={"name": "x"}, headers=auth).status_code == 400

    g = client.post(f"/api/ideas/{a['id']}/grow", headers=auth).json()
    assert g["growing_since"] and g["card_count"] == 1
    again = client.post(f"/api/ideas/{a['id']}/grow", headers=auth).json()
    assert again["card_count"] == 1  # 두 번 눌러도 첫 카드는 하나
    assert [i["id"] for i in client.get("/api/ideas?growing=true", headers=auth).json()] == [a["id"]]
    assert [i["id"] for i in client.get("/api/ideas?growing=false", headers=auth).json()] == [b["id"]]

    # 다른 주제의 카드는 이 주제의 묶음에 못 넣는다
    client.post(f"/api/ideas/{b['id']}/grow", headers=auth)
    b_card = client.get(f"/api/ideas/{b['id']}/cards", headers=auth).json()[0]["id"]
    c = client.post(f"/api/ideas/{a['id']}/clusters", json={"name": "마감"}, headers=auth).json()
    assert client.post(f"/api/clusters/{c['id']}/members", json={"card_id": b_card}, headers=auth).status_code == 400
    # 힌트도 같은 주제 안에서만
    client.post(f"/api/ideas/{a['id']}/cards", json={"text": "과제 공지가 여러 채널에 흩어져 있다"}, headers=auth)
    hints = client.get(f"/api/clusters/{c['id']}/hints", headers=auth).json()
    assert b_card not in [h["card"]["id"] for h in hints] and len(hints) == 2

    # 키우는 기록은 못 지우고, 그냥 기록은 지울 수 있다
    assert client.delete(f"/api/ideas/{a['id']}", headers=auth).status_code == 400
    n = client.post("/api/ideas", json={"raw_text": "지울 메모"}, headers=auth).json()
    assert client.delete(f"/api/ideas/{n['id']}", headers=auth).status_code == 204


def test_discover_lenses_rotate_and_answers_become_cards(client, auth, settings):
    """주제 단위 Discover 질문: 다섯 갈래를 돌아가며 묻고, 답은 갈래가 붙은 카드가 된다."""
    idea_id, _ = grow(client, auth, ["통학이 너무 힘들다"])
    lenses = []
    for _ in range(5):
        q = client.post(f"/api/ideas/{idea_id}/discover", headers=auth).json()
        assert q["question_type"] == "discover" and q["question_text"]
        lenses.append(q["raw_output"]["lens"])
    assert lenses == ["assumption", "who", "context", "workaround", "verify"]

    # 갈래를 직접 고를 수도 있다
    q = client.post(f"/api/ideas/{idea_id}/discover", json={"lens": "who"}, headers=auth).json()
    assert q["raw_output"]["lens"] == "who"
    client.post(f"/api/questions/{q['id']}/answer", json={"answer_text": "버스 기사님도 배차 간격 때문에 쫓긴다"}, headers=auth)
    card = client.post(
        f"/api/ideas/{idea_id}/cards",
        json={"text": "버스 기사님도 배차 간격 때문에 쫓긴다", "question_log_id": q["id"]},
        headers=auth,
    ).json()
    assert card["lens"] == "who"
    assert len(client.get(f"/api/ideas/{idea_id}/discover", headers=auth).json()) == 6

    # 다른 주제의 질문으로는 카드를 못 만든다
    other_id, _ = grow(client, auth, ["학식 메뉴를 보기 어렵다"])
    r = client.post(f"/api/ideas/{other_id}/cards", json={"text": "x", "question_log_id": q["id"]}, headers=auth)
    assert r.status_code == 400


async def _fail(*a, **k):
    from app.llm.client import AllProvidersFailed

    raise AllProvidersFailed(["테스트: 전부 실패"])


def test_discover_falls_back_to_lens_fixed_questions(client, auth, monkeypatch):
    idea_id, _ = grow(client, auth, ["통학이 너무 힘들다"])
    monkeypatch.setattr(client.app.state.app_state.llm, "generate", _fail)
    q1 = client.post(f"/api/ideas/{idea_id}/discover", json={"lens": "workaround"}, headers=auth).json()
    q2 = client.post(f"/api/ideas/{idea_id}/discover", json={"lens": "workaround"}, headers=auth).json()
    assert q1["question_text"] == "지금은 이 불편함을 어떻게 넘기고 있나요?"
    assert q2["question_text"] == "이걸 버티느라 쓰는 시간이나 돈은 얼마나 되나요?"
    assert q1["model_provider"] == "fixed"


def test_stuck_question_becomes_an_easier_one_about_the_topic(client, auth, monkeypatch):
    from app.llm.client import AllProvidersFailed
    from app.services.questions import UNSTICK

    i = client.post("/api/ideas", json={"raw_text": "통학버스가 늦게 온다"}, headers=auth).json()["id"]
    client.post(f"/api/ideas/{i}/grow", headers=auth)
    q = client.post(f"/api/ideas/{i}/discover", json={"lens": "who"}, headers=auth).json()
    seen = []
    llm = client.app.state.app_state.llm
    real = llm.generate

    async def spy(prompt, *a, **k):
        seen.append(prompt.user)
        return await real(prompt, *a, **k)

    monkeypatch.setattr(llm, "generate", spy)
    got = [client.post(f"/api/questions/{q['id']}/unstick", headers=auth).json() for _ in range(3)]
    assert [g["raw_output"]["way"] for g in got] == ["scene", "flip", "scene"] and "통학버스" in got[0]["question_text"]
    assert q["question_text"] in seen[0] and "통학버스" in seen[0] and UNSTICK["scene"] in seen[0]
    card = client.post(f"/api/ideas/{i}/cards", json={"text": "비 오는 월요일", "question_log_id": got[0]["id"]}, headers=auth).json()
    assert card["lens"] == "who"  # 쉬운 질문에 답해도 같은 갈래로 센다
    assert client.post(f"/api/questions/{got[0]['id']}/unstick", headers=auth).status_code == 400

    c = client.post(f"/api/ideas/{i}/clusters", json={"name": "기다림"}, headers=auth).json()
    client.post(f"/api/clusters/{c['id']}/members", json={"card_id": card["id"]}, headers=auth)
    r = client.post(f"/api/clusters/{c['id']}/unstick", json={"field": "need", "who": "1교시가 있는 통학생"}, headers=auth).json()
    assert r["stage"] == "define" and "비 오는 월요일" in seen[-1] and "1교시가 있는 통학생" in seen[-1] and "그 사람은 무엇을 원하나요?" in seen[-1]

    async def fail(*a, **k):
        raise AllProvidersFailed(["429"])

    monkeypatch.setattr(llm, "generate", fail)
    for field in ("who", "need", "insight", "hmw_text"):
        r = client.post(f"/api/clusters/{c['id']}/unstick", json={"field": field}, headers=auth).json()
        assert r["model_provider"] == "fixed" and r["question_text"].endswith("?")
